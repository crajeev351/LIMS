"""Module 9 Part L9.14 Tests — Event Notifications, Note Stripping & Clocked Celery Automations."""

from __future__ import annotations

import random
import uuid
from collections.abc import AsyncGenerator
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.common.deps import get_db
from app.core.config import get_settings
from app.core.security.jwt import AUDIENCE_LAB, get_jwt_service
from app.infrastructure.db.engine import get_db_session
from app.infrastructure.db.rls import set_super_admin_context, set_tenant_context
from app.main import create_app
from app.modules.access_control.models import Permission, Role, RolePermission, UserRole
from app.modules.billing.automation_tasks import (
    run_check_quotation_expiries,
    run_monthly_closing_summaries,
    run_overdue_reminders_task,
    run_reconcile_gateway_webhooks,
)
from app.modules.billing.invoice_schemas import InvoiceCreateDraftRequest, InvoiceLineInput
from app.modules.billing.invoice_service import InvoiceService
from app.modules.billing.models_config import PaymentVerificationPolicy
from app.modules.billing.models_ledger import (
    CustomerLedgerEntry,
    PaymentWebhookEvent,
    Quotation,
)
from app.modules.billing.payment_schemas import PaymentCreateRequest
from app.modules.billing.payment_service import PaymentService
from app.modules.billing.seed_service import (
    ensure_billing_notification_templates,
    load_policies_and_labels_catalogue,
    seed_tenant_billing_defaults,
)
from app.modules.configuration.models import (
    ConfigurationAuditLog,
    LaboratoryOperationalSettings,
)
from app.modules.customers.crypto import CustomerCrypto
from app.modules.customers.models import Customer, CustomerCategoryMaster, CustomerTypeMaster
from app.modules.laboratories.models import Laboratory, LaboratoryType, Tenant
from app.modules.licenses.models import EmailLog
from app.modules.scheduling.models import InAppNotification, NotificationTemplate
from app.modules.users.models import EmployeeProfile, User, UserTenantMembership

_RNG = random.Random(20261214)  # noqa: S311


def _dyn_digits(n: int) -> str:
    return "".join(str(_RNG.randint(0, 9)) for _ in range(n))


@pytest.fixture
async def db_session() -> AsyncGenerator[AsyncSession, None]:
    settings = get_settings()
    engine = create_async_engine(settings.database_url.get_secret_value(), poolclass=NullPool)
    factory = async_sessionmaker(
        bind=engine, class_=AsyncSession, autoflush=False, expire_on_commit=False
    )
    async with factory() as session:
        yield session
    await engine.dispose()


@pytest.fixture
async def client(db_session: AsyncSession) -> AsyncGenerator[AsyncClient, None]:
    app = create_app()
    app.dependency_overrides[get_db_session] = lambda: db_session
    app.dependency_overrides[get_db] = lambda: db_session
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac


class _FakeRedisIdempotencyClient:
    """Deterministic in-memory stand-in for Redis SET NX / GET in idempotency replay tests."""

    def __init__(self) -> None:
        self._store: dict[str, str] = {}

    def set(self, key: str, value: str, *, nx: bool = False, ex: int | None = None) -> bool:
        del ex
        if nx and key in self._store:
            return False
        self._store[key] = value
        return True

    def get(self, key: str) -> str | None:
        return self._store.get(key)


async def _make_tenant_fixture(
    db: AsyncSession, *, suffix: str
) -> tuple[uuid.UUID, uuid.UUID, uuid.UUID, str]:
    await set_super_admin_context(db)
    tag = f"{suffix}_{uuid.uuid4().hex[:6]}"
    lab_type = LaboratoryType(
        code=f"LT_{tag}".upper(),
        name=f"Auto Lab Type {tag}",
        is_active=True,
    )
    db.add(lab_type)
    await db.flush()

    lab = Laboratory(
        lab_type_id=lab_type.id,
        name=f"Automation Lab {tag}",
        legal_name=f"Automation Lab Legal {tag}",
        contact_number=f"+91{_dyn_digits(10)}",
        official_email=f"autolab.{tag}@imperium.local",
        address_line1=f"Block {_dyn_digits(2)}",
        city="Pune",
        state="Maharashtra",
        pincode=_dyn_digits(6),
        state_code="27",
    )
    db.add(lab)
    await db.flush()

    tenant = Tenant(
        laboratory_id=lab.id,
        slug=f"autolab-{tag}".lower(),
        is_active=True,
    )
    db.add(tenant)
    await db.flush()

    await set_tenant_context(db, tenant.id)
    db.add(
        LaboratoryOperationalSettings(
            tenant_id=tenant.id,
            laboratory_id=lab.id,
            currency_code="INR",
            timezone="Asia/Kolkata",
            financial_year_start_month=4,
            date_format="DD/MM/YYYY",
            custom_settings={},
        )
    )
    await db.flush()
    await seed_tenant_billing_defaults(db, tenant.id)

    u_email = f"mgr.{tag}@imperium.local"
    mgr = User(
        email=u_email,
        normalized_email=u_email.lower(),
        password_hash="hashed",
        is_active=True,
    )
    db.add(mgr)
    await db.flush()

    mem = UserTenantMembership(
        tenant_id=tenant.id,
        user_id=mgr.id,
        laboratory_id=lab.id,
        status="ACTIVE",
        is_initial_admin=True,
        permission_version=1,
    )
    db.add(mem)
    await db.flush()

    db.add(
        EmployeeProfile(
            tenant_id=tenant.id,
            membership_id=mem.id,
            employee_id=f"EMP-{uuid.uuid4().hex[:6]}",
            full_name=f"Manager {tag}",
            official_email=u_email,
            mobile_number=f"+91{_dyn_digits(10)}",
        )
    )

    role = Role(
        tenant_id=tenant.id,
        name="Accounts Manager",
        code="ACCOUNTS_MGR",
        description="M9 automation test manager role",
        is_system_template=False,
        is_active=True,
        can_approve_work=True,
        can_access_sensitive=True,
    )
    db.add(role)
    await db.flush()

    perms = list(
        (
            await db.scalars(
                select(Permission).where(
                    Permission.code.in_(
                        [
                            "Billing:view:all",
                            "Billing:create:all",
                            "Billing:edit:all",
                            "Billing:approve:all",
                            "Billing:configure:all",
                            "Payments:view:all",
                            "Payments:create:all",
                            "Payments:approve:all",
                        ]
                    )
                )
            )
        ).all()
    )
    for perm in perms:
        db.add(RolePermission(tenant_id=tenant.id, role_id=role.id, permission_id=perm.id))
    db.add(UserRole(tenant_id=tenant.id, membership_id=mem.id, role_id=role.id))
    await db.flush()

    ctype = CustomerTypeMaster(tenant_id=tenant.id, code=f"CT_{tag}", display_name="Corporate")
    ccat = CustomerCategoryMaster(tenant_id=tenant.id, code=f"CC_{tag}", display_name="Standard")
    db.add_all([ctype, ccat])
    await db.flush()

    cust = Customer(
        tenant_id=tenant.id,
        customer_code=f"CUST-{_dyn_digits(5)}",
        customer_type_id=ctype.id,
        category_id=ccat.id,
        category=ccat.code,
        name=f"Automation Client {tag}",
        billing_name=f"Automation Client Legal {tag}",
        state_code="27",
        currency="INR",
        credit_limit=Decimal("50000.00"),
        credit_hold_status="NONE",
        encrypted_email=CustomerCrypto.encrypt_field(f"client.{tag}@example.com"),
        encrypted_mobile=CustomerCrypto.encrypt_field(f"98{_dyn_digits(8)}"),
        is_active=True,
    )
    db.add(cust)
    await db.flush()

    token = get_jwt_service().create_access_token(
        subject=str(mgr.id),
        audience=AUDIENCE_LAB,
        tenant_id=tenant.id,
        membership_id=mem.id,
        permission_version=1,
    )
    return tenant.id, mgr.id, cust.id, token


@pytest.mark.asyncio
async def test_module9_notifications_and_automations_end_to_end(
    client: AsyncClient,
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify all Spec Sec. 19 events, internal note stripping, clocked Celery sweeps & idempotency."""
    tenant_a, mgr_a, cust_a, tok_a = await _make_tenant_fixture(db_session, suffix="A")
    tenant_b, _mgr_b, cust_b, _tok_b = await _make_tenant_fixture(db_session, suffix="B")
    headers_a = {"Authorization": f"Bearer {tok_a}", "X-Tenant-ID": str(tenant_a)}

    await set_tenant_context(db_session, tenant_a)

    # 1. Verify seeded notification templates exist across IN_APP / EMAIL / WHATSAPP
    added_again = await ensure_billing_notification_templates(db_session)
    assert added_again == 0  # idempotent
    catalogue = await load_policies_and_labels_catalogue()
    expected_codes = {str(e["event_code"]).upper() for e in catalogue["notification_events"]}
    assert len(expected_codes) >= 13

    tpl_rows = list(
        (
            await db_session.scalars(
                select(NotificationTemplate.event_code).where(
                    NotificationTemplate.tenant_id.is_(None),
                    NotificationTemplate.event_code.in_(list(expected_codes)),
                )
            )
        ).all()
    )
    assert set(tpl_rows) == expected_codes

    # 2. Automation Policy GET & PUT update
    pol_get = await client.get("/api/v1/lab/billing/automations/policy", headers=headers_a)
    assert pol_get.status_code == 200, pol_get.text
    assert pol_get.json()["overdue_reminder_intervals_days"] == [7, 15, 30, 60]

    pol_put = await client.put(
        "/api/v1/lab/billing/automations/policy",
        headers=headers_a,
        json={
            "quotation_expiry_warning_days": [5, 2],
            "overdue_reminder_intervals_days": [15, 30],
            "overdue_escalate_day_threshold": 30,
            "gateway_pending_lookback_hours": 48,
            "gateway_reconciliation_batch_limit": 50,
            "monthly_summary_auto_send": True,
            "customer_whatsapp_enabled": True,
            "internal_note_strip_fields": [
                "remarks",
                "internal_notes",
                "note_text",
                "rejection_reason",
                "override_reason",
            ],
            "change_reason": "Configure custom warning & reminder cadence",
        },
    )
    assert pol_put.status_code == 200, pol_put.text
    assert pol_put.json()["quotation_expiry_warning_days"] == [5, 2]

    # 3. Trigger every Spec Sec. 19 event & verify strict customer-facing internal-note stripping
    internal_note_marker = "INTERNAL-STAFF-COLLECTION-DISPUTE-991"
    wa_responses = 0
    for evt_code in expected_codes:
        resp = await client.post(
            "/api/v1/lab/billing/automations/dispatch-event",
            headers=headers_a,
            json={
                "event_code": evt_code,
                "entity_type": "BILLING_TEST_ENTITY",
                "entity_id": str(uuid.uuid4()),
                "customer_id": str(cust_a),
                "context_data": {
                    "document_number": f"DOC-{evt_code[:8]}",
                    "document_date": "2026-10-01",
                    "validity_date": "2026-10-31",
                    "due_date": "2026-10-15",
                    "days_remaining": 5,
                    "days_overdue": 15,
                    "currency_code": "INR",
                    "amount": "1500.00",
                    "total_amount": "1500.00",
                    "outstanding_amount": "1500.00",
                    "receipt_number": "RCP-001",
                    "invoice_number": "INV-001",
                    "document_type": "Credit Note",
                    "category_name": "Calibration Consumables",
                    "period_label": "2026-10",
                    "total_billed": "10000.00",
                    "total_collected": "8000.00",
                    "total_outstanding": "2000.00",
                    "total_expenses": "1200.00",
                    "policy_action": "WARN",
                    "exposure_amount": "55000.00",
                    "credit_limit": "50000.00",
                    "status": "ISSUED",
                    # Forbidden internal fields that MUST NEVER leak to customer templates:
                    "remarks": internal_note_marker,
                    "internal_notes": internal_note_marker,
                    "note_text": internal_note_marker,
                    "rejection_reason": internal_note_marker,
                    "internal_comment": internal_note_marker,
                    "override_reason": internal_note_marker,
                },
            },
        )
        assert resp.status_code == 200, f"{evt_code}: {resp.text}"
        body = resp.json()
        assert body["staff_notifications_created"] >= 1
        if body["whatsapp_dispatched"]:
            wa_responses += 1
        if body["customer_email_subject"]:
            assert internal_note_marker not in body["customer_email_subject"]
        if body["customer_email_body"]:
            assert internal_note_marker not in body["customer_email_body"]
        if body["customer_whatsapp_body"]:
            assert internal_note_marker not in body["customer_whatsapp_body"]

    assert wa_responses >= 1
    await set_tenant_context(db_session, tenant_a)
    wa_audits = list(
        (
            await db_session.scalars(
                select(ConfigurationAuditLog).where(
                    ConfigurationAuditLog.tenant_id == tenant_a,
                    ConfigurationAuditLog.entity_type == "WHATSAPP_DISPATCH",
                )
            )
        ).all()
    )
    assert len(wa_audits) >= 1
    for wa in wa_audits:
        assert internal_note_marker not in str(wa.after_state or "")

    # 4. Quotation expiry warning & automatic expiration with injected clock
    sim_base = date(2026, 11, 1)
    q_warn = Quotation(
        tenant_id=tenant_a,
        quotation_number="QT-AUTO-WARN-01",
        quotation_date=sim_base,
        validity_date=sim_base + timedelta(days=5),  # matches custom warning day = 5
        customer_id=cust_a,
        currency_code="INR",
        subtotal_amount=Decimal("2000.00"),
        discount_amount=Decimal("0.00"),
        taxable_amount=Decimal("2000.00"),
        tax_amount=Decimal("0.00"),
        tax_breakup_json={},
        total_payable_amount=Decimal("2000.00"),
        status="SENT",
        is_locked=True,
    )
    q_expire = Quotation(
        tenant_id=tenant_a,
        quotation_number="QT-AUTO-EXP-02",
        quotation_date=sim_base - timedelta(days=20),
        validity_date=sim_base - timedelta(days=2),  # already expired relative to sim_base
        customer_id=cust_a,
        currency_code="INR",
        subtotal_amount=Decimal("3000.00"),
        discount_amount=Decimal("0.00"),
        taxable_amount=Decimal("3000.00"),
        tax_amount=Decimal("0.00"),
        tax_breakup_json={},
        total_payable_amount=Decimal("3000.00"),
        status="SENT",
        is_locked=True,
    )
    db_session.add_all([q_warn, q_expire])
    await db_session.flush()

    await set_tenant_context(db_session, tenant_b)
    q_tenant_b = Quotation(
        tenant_id=tenant_b,
        quotation_number="QT-B-ISOLATED-01",
        quotation_date=sim_base - timedelta(days=20),
        validity_date=sim_base - timedelta(days=2),
        customer_id=cust_b,
        currency_code="INR",
        subtotal_amount=Decimal("4000.00"),
        discount_amount=Decimal("0.00"),
        taxable_amount=Decimal("4000.00"),
        tax_amount=Decimal("0.00"),
        tax_breakup_json={},
        total_payable_amount=Decimal("4000.00"),
        status="SENT",
        is_locked=True,
    )
    db_session.add(q_tenant_b)
    await db_session.flush()
    await set_tenant_context(db_session, tenant_a)
    q_warn_id, q_expire_id, q_b_id = q_warn.id, q_expire.id, q_tenant_b.id

    fake_redis = _FakeRedisIdempotencyClient()
    monkeypatch.setattr(
        "app.infrastructure.celery.idempotency.get_sync_redis_client",
        lambda db=4: fake_redis,
    )

    sim_clock = datetime(2026, 11, 1, 9, 0, tzinfo=UTC)
    q_sweep_res = await run_check_quotation_expiries(
        tenant_id=tenant_a,
        session=db_session,
        clock=sim_clock,
        idempotency_key="test:quote-sweep:run1",
    )
    assert q_sweep_res["status"] == "EXECUTED"
    assert q_sweep_res["warnings_sent"] == 1
    assert q_sweep_res["expired_count"] == 1

    # Replay with exact same idempotency_key -> skipped without executing again
    q_sweep_replay = await run_check_quotation_expiries(
        tenant_id=tenant_a,
        session=db_session,
        clock=sim_clock,
        idempotency_key="test:quote-sweep:run1",
    )
    assert q_sweep_replay["status"] == "SKIPPED_DUPLICATE"

    await db_session.refresh(q_expire)
    await db_session.refresh(q_warn)
    await set_tenant_context(db_session, tenant_b)
    await db_session.refresh(q_tenant_b)
    assert q_expire.status == "EXPIRED"
    assert q_warn.status == "SENT"
    assert q_tenant_b.status == "SENT"  # tenant isolation intact!
    assert q_warn_id != q_b_id and q_expire_id != q_b_id
    await set_tenant_context(db_session, tenant_a)

    # 5. Live Invoice issuance & Payment lifecycle triggers + Read-only overdue reminder sweep
    inv_draft = await InvoiceService.create_draft_invoice(
        db_session,
        tenant_a,
        mgr_a,
        InvoiceCreateDraftRequest(
            customer_id=cust_a,
            invoice_date=date(2026, 10, 1),
            due_date=date(2026, 10, 17),  # 15 days overdue on 2026-11-01!
            lines=[
                InvoiceLineInput(
                    description="Cube Compressive Strength Test",
                    quantity=Decimal("2"),
                    unit_rate=Decimal("1250.00"),
                )
            ],
        ),
    )
    issued_inv = await InvoiceService.issue_invoice(
        db_session,
        tenant_a,
        inv_draft.id,
        mgr_a,
        invoice_date=date(2026, 10, 1),
        idempotency_key=f"inv:{uuid.uuid4().hex}",
    )
    assert issued_inv.invoice_number is not None

    issued_evt = await db_session.scalar(
        select(InAppNotification).where(
            InAppNotification.tenant_id == tenant_a,
            InAppNotification.entity_id == issued_inv.id,
            InAppNotification.event_code == "INVOICE_ISSUED",
        )
    )
    assert issued_evt is not None

    ledger_count_before = await db_session.scalar(
        select(func.count(CustomerLedgerEntry.id)).where(
            CustomerLedgerEntry.tenant_id == tenant_a,
            CustomerLedgerEntry.customer_id == cust_a,
        )
    )
    inv_before = await InvoiceService.get_invoice(db_session, tenant_a, issued_inv.id)

    overdue_res = await run_overdue_reminders_task(
        tenant_id=tenant_a,
        session=db_session,
        clock=sim_clock,
        idempotency_key="test:overdue:run1",
    )
    assert overdue_res["status"] == "EXECUTED"
    assert overdue_res["reminders_sent"] >= 1
    assert overdue_res["balance_mutated"] is False

    ledger_count_after = await db_session.scalar(
        select(func.count(CustomerLedgerEntry.id)).where(
            CustomerLedgerEntry.tenant_id == tenant_a,
            CustomerLedgerEntry.customer_id == cust_a,
        )
    )
    inv_after = await InvoiceService.get_invoice(db_session, tenant_a, issued_inv.id)
    assert ledger_count_after == ledger_count_before
    assert inv_after.outstanding_amount == inv_before.outstanding_amount

    # 6. Payment recorded -> verified + monthly closing summary + gateway reconciliation
    db_session.add(
        PaymentVerificationPolicy(
            tenant_id=tenant_a,
            payment_method_code="NEFT",
            auto_verify_up_to_amount=Decimal("50000.00"),
            require_second_person_verification=False,
            is_active=True,
        )
    )
    await db_session.flush()
    pay_res = await PaymentService.record_payment(
        db_session,
        tenant_a,
        mgr_a,
        PaymentCreateRequest(
            customer_id=cust_a,
            primary_invoice_id=issued_inv.id,
            payment_date=date(2026, 11, 1),
            amount=Decimal("1000.00"),
            payment_method_code="NEFT",
            payment_reference=f"NEFT-{uuid.uuid4().hex[:8]}",
            bank_details_json={"bank_name": "Test Settlement Bank", "account_tail": "4412"},
            remarks=internal_note_marker,
            idempotency_key=f"pay:{uuid.uuid4().hex}",
        ),
    )
    assert pay_res.status == "VERIFIED"

    unmatched_evt = PaymentWebhookEvent(
        tenant_id=tenant_a,
        provider_code="MOCK_PG",
        provider_event_id=f"EVT-{uuid.uuid4().hex[:8]}",
        signature_verified=False,
        payload_hash_sha256="0" * 64,
        processing_status="PENDING",
    )
    db_session.add(unmatched_evt)
    await db_session.flush()

    gw_res = await run_reconcile_gateway_webhooks(
        tenant_id=tenant_a,
        session=db_session,
        clock=sim_clock,
        idempotency_key="test:gw-recon:run1",
    )
    assert gw_res["status"] == "EXECUTED"
    assert gw_res["flagged_unmatched"] >= 1
    await db_session.refresh(unmatched_evt)
    assert unmatched_evt.processing_status == "REQUIRES_REVIEW"

    month_res = await run_monthly_closing_summaries(
        tenant_id=tenant_a,
        session=db_session,
        clock=datetime(2026, 11, 1, 6, 0, tzinfo=UTC),
        idempotency_key="test:monthly:2026-11",
    )
    assert month_res["status"] == "EXECUTED"
    assert month_res["notifications_created"] >= 1

    email_total = await db_session.scalar(
        select(func.count(EmailLog.id)).where(EmailLog.tenant_id == tenant_a)
    )
    assert (email_total or 0) >= 5

    from app.infrastructure.celery.app import celery_app

    beat_tasks = {v["task"] for v in celery_app.conf.beat_schedule.values()}
    assert {
        "billing.check_quotation_expiries",
        "billing.send_overdue_reminders",
        "billing.reconcile_gateway_webhooks",
        "billing.send_monthly_closing_summary",
    }.issubset(beat_tasks)
