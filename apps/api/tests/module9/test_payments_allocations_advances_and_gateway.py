"""Part L9.8 Tests — Payments, Verification Policies, Concurrent Allocations, Advances, Receipts & Gateways."""

from __future__ import annotations

import asyncio
import json
import random
import uuid
from collections.abc import AsyncGenerator
from datetime import date, timedelta
from decimal import Decimal

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.common.deps import get_db
from app.core.config import get_settings
from app.core.exceptions import ConflictError
from app.core.security.jwt import AUDIENCE_LAB, get_jwt_service
from app.infrastructure.db.engine import get_db_session
from app.infrastructure.db.rls import set_super_admin_context, set_tenant_context
from app.main import create_app
from app.modules.access_control.enums import PermissionAction, PermissionModule
from app.modules.access_control.models import Permission, Role, RolePermission, UserRole
from app.modules.billing.models_ledger import CustomerLedgerEntry
from app.modules.billing.payment_gateway import MockPaymentGatewayAdapter
from app.modules.billing.payment_schemas import PaymentAllocationInput
from app.modules.billing.payment_service import PaymentService
from app.modules.billing.seed_service import seed_billing_starters, seed_tenant_billing_defaults
from app.modules.configuration.models import LaboratoryOperationalSettings
from app.modules.customers.models import Customer, CustomerCategoryMaster, CustomerTypeMaster
from app.modules.laboratories.models import Laboratory, LaboratoryType, Tenant
from app.modules.users.models import EmployeeProfile, User, UserTenantMembership

_RNG = random.Random(20261208)  # noqa: S311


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


async def _grant_role(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    membership_id: uuid.UUID,
    role_code: str,
    perm_pairs: list[tuple[str, str]],
) -> None:
    role = Role(
        tenant_id=tenant_id,
        name=role_code,
        code=f"{role_code}_{uuid.uuid4().hex[:6]}",
        is_system_template=False,
    )
    session.add(role)
    await session.flush()
    session.add(UserRole(tenant_id=tenant_id, membership_id=membership_id, role_id=role.id))
    for mod, act in perm_pairs:
        code = f"{mod}:{act}:all"
        perm = await session.scalar(select(Permission).where(Permission.code == code))
        if not perm:
            perm = Permission(module=mod, action=act, scope="all", code=code, name=f"{act} {mod}")
            session.add(perm)
            await session.flush()
        session.add(RolePermission(tenant_id=tenant_id, role_id=role.id, permission_id=perm.id))


async def _provision_payment_lab(session: AsyncSession) -> dict[str, object]:
    await set_super_admin_context(session, True)
    await seed_billing_starters(session)
    tag = uuid.uuid4().hex[:8]

    lab_type = await session.scalar(select(LaboratoryType))
    if not lab_type:
        lab_type = LaboratoryType(name=f"Type {tag}", code=f"TYPE_{tag}")
        session.add(lab_type)
        await session.flush()

    lab = Laboratory(
        lab_type_id=lab_type.id,
        name=f"Pay Lab {tag}",
        legal_name=f"Pay Lab {tag} LLP",
        contact_number=f"+91{_dyn_digits(10)}",
        official_email=f"pay_{tag}@example.local",
        address_line1=f"{_RNG.randint(1, 500)} Finance Row",
        city="Pune",
        state="Maharashtra",
        pincode=_dyn_digits(6),
        state_code="27",
    )
    session.add(lab)
    await session.flush()

    tenant = Tenant(laboratory_id=lab.id, slug=f"pay-{tag}", is_active=True)
    session.add(tenant)
    await session.flush()

    session.add(
        LaboratoryOperationalSettings(
            tenant_id=tenant.id,
            laboratory_id=lab.id,
            timezone="UTC",
            date_format="YYYY-MM-DD",
            currency_code="INR",
            financial_year_start_month=4,
        )
    )
    await seed_tenant_billing_defaults(session, tenant.id, include_inactive_tax_samples=False)

    # Recorder (BILLING_EXEC) and Verifier (ACCOUNTS_MGR)
    rec_email = f"rec_{tag}@example.local"
    rec = User(email=rec_email, normalized_email=rec_email, password_hash="hash", is_active=True)
    session.add(rec)
    await session.flush()
    rec_mem = UserTenantMembership(
        user_id=rec.id,
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        status="ACTIVE",
        is_initial_admin=False,
        permission_version=1,
    )
    session.add(rec_mem)
    await session.flush()
    session.add(
        EmployeeProfile(
            tenant_id=tenant.id,
            membership_id=rec_mem.id,
            employee_id=f"EMP-REC-{tag}",
            full_name=f"Recorder {tag}",
            official_email=rec_email,
            mobile_number=f"+91{_dyn_digits(10)}",
        )
    )
    await _grant_role(
        session,
        tenant_id=tenant.id,
        membership_id=rec_mem.id,
        role_code="BILLING_EXEC",
        perm_pairs=[
            (PermissionModule.BILLING.value, PermissionAction.VIEW.value),
            (PermissionModule.BILLING.value, PermissionAction.CREATE.value),
            (PermissionModule.BILLING.value, PermissionAction.EDIT.value),
            (PermissionModule.BILLING.value, PermissionAction.APPROVE.value),
            (PermissionModule.CUSTOMERS.value, PermissionAction.VIEW.value),
        ],
    )

    mgr_email = f"ver_{tag}@example.local"
    mgr = User(email=mgr_email, normalized_email=mgr_email, password_hash="hash", is_active=True)
    session.add(mgr)
    await session.flush()
    mgr_mem = UserTenantMembership(
        user_id=mgr.id,
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        status="ACTIVE",
        is_initial_admin=True,
        permission_version=1,
    )
    session.add(mgr_mem)
    await session.flush()
    session.add(
        EmployeeProfile(
            tenant_id=tenant.id,
            membership_id=mgr_mem.id,
            employee_id=f"EMP-VER-{tag}",
            full_name=f"Verifier {tag}",
            official_email=mgr_email,
            mobile_number=f"+91{_dyn_digits(10)}",
        )
    )
    await _grant_role(
        session,
        tenant_id=tenant.id,
        membership_id=mgr_mem.id,
        role_code="ACCOUNTS_MGR",
        perm_pairs=[
            (PermissionModule.BILLING.value, PermissionAction.VIEW.value),
            (PermissionModule.BILLING.value, PermissionAction.CREATE.value),
            (PermissionModule.BILLING.value, PermissionAction.EDIT.value),
            (PermissionModule.BILLING.value, PermissionAction.CONFIGURE.value),
            (PermissionModule.BILLING.value, PermissionAction.APPROVE.value),
            (PermissionModule.CUSTOMERS.value, PermissionAction.VIEW.value),
        ],
    )

    cust_type = await session.scalar(select(CustomerTypeMaster))
    if not cust_type:
        cust_type = CustomerTypeMaster(code=f"CT_{tag}", display_name=f"Entity {tag}")
        session.add(cust_type)
        await session.flush()
    cust_cat = await session.scalar(select(CustomerCategoryMaster))
    if not cust_cat:
        cust_cat = CustomerCategoryMaster(code=f"CC_{tag}", display_name=f"Group {tag}")
        session.add(cust_cat)
        await session.flush()

    customer = Customer(
        tenant_id=tenant.id,
        customer_code=f"PC-{tag}",
        name=f"Pay Party {tag}",
        billing_name=f"Pay Party Billing {tag}",
        customer_type_id=cust_type.id,
        category_id=cust_cat.id,
        category=cust_cat.code,
        state_code="27",
        credit_limit=Decimal("200000.00"),
    )
    session.add(customer)
    await session.flush()

    jwt_svc = get_jwt_service()
    rec_tok = jwt_svc.create_access_token(
        subject=str(rec.id),
        audience=AUDIENCE_LAB,
        tenant_id=tenant.id,
        membership_id=rec_mem.id,
        permission_version=1,
    )
    mgr_tok = jwt_svc.create_access_token(
        subject=str(mgr.id),
        audience=AUDIENCE_LAB,
        tenant_id=tenant.id,
        membership_id=mgr_mem.id,
        permission_version=1,
    )
    await session.commit()

    return {
        "tag": tag,
        "tenant_id": tenant.id,
        "customer_id": customer.id,
        "rec_user_id": rec.id,
        "mgr_user_id": mgr.id,
        "rec_headers": {"Authorization": f"Bearer {rec_tok}"},
        "mgr_headers": {"Authorization": f"Bearer {mgr_tok}"},
    }


async def _create_and_issue_invoice(
    client: AsyncClient,
    headers: dict[str, str],
    customer_id: uuid.UUID,
    tax_cfg_id: str,
    amount: str,
    inv_date: date,
    idem_key: str,
) -> str:
    d_res = await client.post(
        "/api/v1/lab/billing/invoices",
        headers=headers,
        json={
            "customer_id": str(customer_id),
            "invoice_date": inv_date.isoformat(),
            "due_date": (inv_date + timedelta(days=15)).isoformat(),
            "lines": [
                {
                    "description": "Metrology Certification Fee",
                    "quantity": "1.000",
                    "unit_rate": amount,
                    "tax_configuration_id": tax_cfg_id,
                }
            ],
        },
    )
    assert d_res.status_code == 201, d_res.text
    inv_id = d_res.json()["id"]
    iss_res = await client.post(
        f"/api/v1/lab/billing/invoices/{inv_id}/issue",
        headers=headers,
        json={"idempotency_key": idem_key},
    )
    assert iss_res.status_code == 200, iss_res.text
    return str(inv_id)


@pytest.mark.asyncio
async def test_payments_verification_fifo_bounce_advances_and_webhook(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    ctx = await _provision_payment_lab(db_session)
    tenant_id: uuid.UUID = ctx["tenant_id"]  # type: ignore[assignment]
    customer_id: uuid.UUID = ctx["customer_id"]  # type: ignore[assignment]
    mgr_user_id: uuid.UUID = ctx["mgr_user_id"]  # type: ignore[assignment]
    rec_headers: dict[str, str] = ctx["rec_headers"]  # type: ignore[assignment]
    mgr_headers: dict[str, str] = ctx["mgr_headers"]  # type: ignore[assignment]
    tag = str(ctx["tag"])

    eff_from = (date.today() - timedelta(days=30)).isoformat()
    tax_cfg = await client.post(
        "/api/v1/lab/billing/tax/configurations",
        headers=mgr_headers,
        json={
            "code": f"PAY_GST_{tag}",
            "name": "Zero Rated Tax For Payment Math",
            "effective_from": eff_from,
            "rules": [
                {
                    "supply_category": "INTRA_STATE",
                    "effective_from": eff_from,
                    "component_rates": [],
                }
            ],
        },
    )
    assert tax_cfg.status_code == 201
    tax_cfg_id = tax_cfg.json()["id"]
    await client.post(
        f"/api/v1/lab/billing/tax/configurations/{tax_cfg_id}/activate",
        headers=mgr_headers,
        json={"validated_by_professional_name": "CA Auditor", "activate_rules": True},
    )

    # Issue 2 invoices: inv1 (800.00 older) & inv2 (700.00 newer)
    inv1_id = await _create_and_issue_invoice(
        client,
        mgr_headers,
        customer_id,
        tax_cfg_id,
        "800.00",
        date.today() - timedelta(days=5),
        f"i1-{tag}",
    )
    inv2_id = await _create_and_issue_invoice(
        client,
        mgr_headers,
        customer_id,
        tax_cfg_id,
        "700.00",
        date.today() - timedelta(days=1),
        f"i2-{tag}",
    )

    # Configure verification policies:
    # UPI auto-verifies up to 500.00; CHEQUE always requires second-person verification by ACCOUNTS_MGR
    await client.put(
        "/api/v1/lab/billing/payments/verification-policy",
        headers=mgr_headers,
        json={
            "payment_method_code": "UPI",
            "auto_verify_up_to_amount": "500.00",
            "require_second_person_verification": True,
        },
    )
    await client.put(
        "/api/v1/lab/billing/payments/verification-policy",
        headers=mgr_headers,
        json={
            "payment_method_code": "CHEQUE",
            "auto_verify_up_to_amount": "0.00",
            "require_second_person_verification": True,
            "allowed_verifier_roles_json": ["ACCOUNTS_MGR", "LAB_ADMIN"],
        },
    )

    # 1. Auto-verified small UPI payment (300.00 <= 500.00) -> receipt issued immediately
    upi_res = await client.post(
        "/api/v1/lab/billing/payments",
        headers=rec_headers,
        json={
            "customer_id": str(customer_id),
            "amount": "300.00",
            "payment_method_code": "UPI",
            "payment_reference": f"UPI-{tag}-01",
            "auto_allocate_fifo": True,
        },
    )
    assert upi_res.status_code == 201, upi_res.text
    assert upi_res.json()["status"] == "VERIFIED"
    assert upi_res.json()["receipt"] is not None
    assert Decimal(upi_res.json()["allocated_amount"]) == Decimal("300.00")

    # Remaining on inv1 = 500.00
    inv1_after_upi = (
        await client.get(f"/api/v1/lab/billing/invoices/{inv1_id}", headers=mgr_headers)
    ).json()
    assert Decimal(inv1_after_upi["outstanding_amount"]) == Decimal("500.00")

    # 2. Cheque payment (900.00) -> stays PENDING (0 ledger rows for payment, cannot auto-allocate yet)
    chq_res = await client.post(
        "/api/v1/lab/billing/payments",
        headers=rec_headers,
        json={
            "customer_id": str(customer_id),
            "amount": "900.00",
            "payment_method_code": "CHEQUE",
            "payment_reference": f"CHQ-{tag}-01",
            "cheque_number": _dyn_digits(6),
            "cheque_date": date.today().isoformat(),
            "bank_details_json": {"bank": "State Bank"},
            "idempotency_key": f"chq-idem-{tag}",
        },
    )
    assert chq_res.status_code == 201, chq_res.text
    chq_id = chq_res.json()["id"]
    assert chq_res.json()["status"] == "PENDING"
    assert chq_res.json()["receipt"] is None

    # Duplicate reference on same method -> 409 Conflict
    dup_ref = await client.post(
        "/api/v1/lab/billing/payments",
        headers=rec_headers,
        json={
            "customer_id": str(customer_id),
            "amount": "900.00",
            "payment_method_code": "CHEQUE",
            "payment_reference": f"CHQ-{tag}-01",
            "cheque_number": _dyn_digits(6),
            "cheque_date": date.today().isoformat(),
            "bank_details_json": {"bank": "State Bank"},
        },
    )
    assert dup_ref.status_code == 409

    # Self-verification by recorder -> 403 Forbidden
    self_ver = await client.post(
        f"/api/v1/lab/billing/payments/{chq_id}/verify",
        headers=rec_headers,
        json={"decision": "VERIFIED", "auto_allocate_fifo": True},
    )
    assert self_ver.status_code == 403

    # Distinct ACCOUNTS_MGR verifies cheque + FIFO allocates (500 to inv1 -> PAID, 400 to inv2 -> PARTIALLY_PAID)
    ver_res = await client.post(
        f"/api/v1/lab/billing/payments/{chq_id}/verify",
        headers=mgr_headers,
        json={"decision": "VERIFIED", "auto_allocate_fifo": True},
    )
    assert ver_res.status_code == 200, ver_res.text
    ver_body = ver_res.json()
    assert ver_body["status"] == "VERIFIED"
    assert ver_body["receipt"]["is_locked"] is True

    # Commit so DB trigger & concurrent tests operate cleanly
    await db_session.commit()
    await set_tenant_context(db_session, tenant_id)

    # DB trigger forbids mutating locked PaymentReceipt
    with pytest.raises(DBAPIError, match="immutable"):
        await db_session.execute(
            text("UPDATE payment_receipts SET receipt_number = 'TAMPER' WHERE payment_id = :pid"),
            {"pid": uuid.UUID(chq_id)},
        )
    await db_session.rollback()
    await set_tenant_context(db_session, tenant_id)

    assert (
        await client.get(f"/api/v1/lab/billing/invoices/{inv1_id}", headers=mgr_headers)
    ).json()["derived_payment_status"] == "PAID"
    inv2_mid = (
        await client.get(f"/api/v1/lab/billing/invoices/{inv2_id}", headers=mgr_headers)
    ).json()
    assert inv2_mid["derived_payment_status"] == "PARTIALLY_PAID"
    assert Decimal(inv2_mid["outstanding_amount"]) == Decimal("300.00")

    # 3. Cheque bounce -> reverses allocations, restores inv1 (500.00) & inv2 (700.00), posts PAYMENT_REVERSAL DEBIT
    bounce_res = await client.post(
        f"/api/v1/lab/billing/payments/{chq_id}/bounce",
        headers=mgr_headers,
        json={"reason": "Insufficient funds returned by clearing house"},
    )
    assert bounce_res.status_code == 200, bounce_res.text
    assert bounce_res.json()["status"] == "BOUNCED"
    assert all(a["is_reversed"] for a in bounce_res.json()["allocations"])

    inv1_post_bounce = (
        await client.get(f"/api/v1/lab/billing/invoices/{inv1_id}", headers=mgr_headers)
    ).json()
    assert Decimal(inv1_post_bounce["outstanding_amount"]) == Decimal("500.00")
    rev_entry = await db_session.scalar(
        select(CustomerLedgerEntry).where(
            CustomerLedgerEntry.tenant_id == tenant_id,
            CustomerLedgerEntry.source_entity_id == uuid.UUID(chq_id),
            CustomerLedgerEntry.entry_type == "PAYMENT_REVERSAL",
        )
    )
    assert rev_entry is not None
    assert rev_entry.debit_amount == Decimal("900.00")

    # 4. Advance receipt & reuse + concurrent allocation lock safety
    await client.put(
        "/api/v1/lab/billing/payments/verification-policy",
        headers=mgr_headers,
        json={
            "payment_method_code": "CASH",
            "auto_verify_up_to_amount": "5000.00",
            "require_second_person_verification": False,
        },
    )
    adv_res = await client.post(
        "/api/v1/lab/billing/payments",
        headers=mgr_headers,
        json={
            "customer_id": str(customer_id),
            "amount": "1000.00",
            "payment_method_code": "CASH",
            "is_advance": True,
        },
    )
    assert adv_res.status_code == 201, adv_res.text
    adv_id = adv_res.json()["id"]
    assert Decimal(adv_res.json()["unallocated_amount"]) == Decimal("1000.00")
    await db_session.commit()

    # Fire 4 concurrent allocations of 600.00 from the same 1000.00 advance against inv2 (700.00 open)
    settings = get_settings()
    pool_engine = create_async_engine(
        settings.database_url.get_secret_value(), pool_size=10, max_overflow=10
    )
    pool_factory = async_sessionmaker(
        bind=pool_engine, class_=AsyncSession, autoflush=False, expire_on_commit=False
    )
    try:

        async def _race_alloc() -> str:
            async with pool_factory() as sess:
                await set_tenant_context(sess, tenant_id)
                try:
                    await PaymentService.allocate_payment(
                        sess,
                        tenant_id,
                        uuid.UUID(adv_id),
                        mgr_user_id,
                        allocations=[
                            PaymentAllocationInput(
                                invoice_id=uuid.UUID(inv2_id), allocated_amount=Decimal("600.00")
                            )
                        ],
                    )
                    await sess.commit()
                    return "OK"
                except ConflictError:
                    await sess.rollback()
                    return "CONFLICT"

        outcomes = await asyncio.gather(*[_race_alloc() for _ in range(4)])
        assert outcomes.count("OK") == 1
        assert outcomes.count("CONFLICT") == 3
    finally:
        await pool_engine.dispose()

    # Remaining 400.00 of the advance stays reusable & can settle inv1 FIFO cleanly
    reuse_res = await client.post(
        f"/api/v1/lab/billing/payments/{adv_id}/allocate",
        headers=mgr_headers,
        json={"allocations": [{"invoice_id": inv1_id, "allocated_amount": "400.00"}]},
    )
    assert reuse_res.status_code == 200
    assert Decimal(reuse_res.json()["unallocated_amount"]) == Decimal("0.00")

    # 5. Gateway HMAC webhook verification & replay safety
    secret = f"whsec_{uuid.uuid4().hex}"
    gw_cfg = await client.put(
        "/api/v1/lab/billing/payments/gateway-config",
        headers=mgr_headers,
        json={
            "provider_code": "MOCKPAY",
            "api_key": f"pk_{uuid.uuid4().hex[:12]}",
            "webhook_secret": secret,
            "is_active": True,
        },
    )
    assert gw_cfg.status_code == 200
    await db_session.commit()

    wh_body = json.dumps(
        {
            "provider_event_id": f"evt_{tag}",
            "customer_id": str(customer_id),
            "invoice_id": inv1_id,
            "payment_method_code": "PAYMENT_GATEWAY",
            "payment_reference": f"PGW-{tag}",
            "amount": "100.00",
            "event_status": "CAPTURED",
        }
    ).encode("utf-8")

    # Bad signature -> 403
    bad_wh = await client.post(
        f"/api/v1/lab/billing/payments/webhooks/MOCKPAY?tenant_id={tenant_id}",
        content=wh_body,
        headers={"Content-Type": "application/json", "X-Webhook-Signature": "deadbeef"},
    )
    assert bad_wh.status_code == 403

    # Valid HMAC signature -> PROCESSED + inv1 fully PAID!
    good_sig = MockPaymentGatewayAdapter.sign_payload(wh_body, secret)
    ok_wh = await client.post(
        f"/api/v1/lab/billing/payments/webhooks/MOCKPAY?tenant_id={tenant_id}",
        content=wh_body,
        headers={"Content-Type": "application/json", "X-Webhook-Signature": good_sig},
    )
    assert ok_wh.status_code == 200, ok_wh.text
    assert ok_wh.json()["status"] == "PROCESSED"
    assert ok_wh.json()["receipt_number"] is not None

    # Replay same event -> REPLAY_IGNORED
    replay_wh = await client.post(
        f"/api/v1/lab/billing/payments/webhooks/MOCKPAY?tenant_id={tenant_id}",
        content=wh_body,
        headers={"Content-Type": "application/json", "X-Webhook-Signature": good_sig},
    )
    assert replay_wh.status_code == 200
    assert replay_wh.json()["status"] == "REPLAY_IGNORED"

    inv1_final = (
        await client.get(f"/api/v1/lab/billing/invoices/{inv1_id}", headers=mgr_headers)
    ).json()
    assert inv1_final["derived_payment_status"] == "PAID"


@pytest.mark.asyncio
async def test_lab_admin_can_record_and_verify_payment_solo(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    """Lab Admin (is_initial_admin) can record and self-verify a Cheque payment while non-admins remain blocked."""
    ctx = await _provision_payment_lab(db_session)
    customer_id: uuid.UUID = ctx["customer_id"]  # type: ignore[assignment]
    rec_headers: dict[str, str] = ctx["rec_headers"]  # type: ignore[assignment]
    mgr_headers: dict[str, str] = ctx["mgr_headers"]  # type: ignore[assignment]
    tag = str(ctx["tag"])

    eff_from = (date.today() - timedelta(days=30)).isoformat()
    tax_cfg = await client.post(
        "/api/v1/lab/billing/tax/configurations",
        headers=mgr_headers,
        json={
            "code": f"SOLO_GST_{tag}",
            "name": "Zero Rated Tax Solo",
            "effective_from": eff_from,
            "rules": [
                {
                    "supply_category": "INTRA_STATE",
                    "effective_from": eff_from,
                    "component_rates": [],
                }
            ],
        },
    )
    assert tax_cfg.status_code == 201
    tax_cfg_id = tax_cfg.json()["id"]
    await client.post(
        f"/api/v1/lab/billing/tax/configurations/{tax_cfg_id}/activate",
        headers=mgr_headers,
        json={"validated_by_professional_name": "CA Auditor", "activate_rules": True},
    )

    inv_id = await _create_and_issue_invoice(
        client,
        mgr_headers,
        customer_id,
        tax_cfg_id,
        "450.00",
        date.today(),
        f"solo-inv-{tag}",
    )

    # Non-admin records cheque & cannot self-verify (403)
    rec_chq = await client.post(
        "/api/v1/lab/billing/payments",
        headers=rec_headers,
        json={
            "customer_id": str(customer_id),
            "invoice_id": inv_id,
            "amount": "200.00",
            "payment_method_code": "CHEQUE",
            "payment_reference": f"SOLO-NONADMIN-{tag}",
            "cheque_number": _dyn_digits(6),
            "cheque_date": date.today().isoformat(),
            "bank_details_json": {"bank": "HDFC"},
            "idempotency_key": f"solo-nonadmin-{tag}",
        },
    )
    assert rec_chq.status_code == 201, rec_chq.text
    nonadmin_self = await client.post(
        f"/api/v1/lab/billing/payments/{rec_chq.json()['id']}/verify",
        headers=rec_headers,
        json={"decision": "VERIFIED", "auto_allocate_fifo": True},
    )
    assert nonadmin_self.status_code == 403

    # Lab Admin (mgr_headers has is_initial_admin=True) records cheque AND verifies it solo (200)
    admin_chq = await client.post(
        "/api/v1/lab/billing/payments",
        headers=mgr_headers,
        json={
            "customer_id": str(customer_id),
            "invoice_id": inv_id,
            "amount": "250.00",
            "payment_method_code": "CHEQUE",
            "payment_reference": f"SOLO-ADMIN-{tag}",
            "cheque_number": _dyn_digits(6),
            "cheque_date": date.today().isoformat(),
            "bank_details_json": {"bank": "ICICI"},
            "idempotency_key": f"solo-admin-{tag}",
        },
    )
    assert admin_chq.status_code == 201, admin_chq.text
    admin_pay_id = admin_chq.json()["id"]
    assert admin_chq.json()["status"] == "PENDING"

    admin_self_ver = await client.post(
        f"/api/v1/lab/billing/payments/{admin_pay_id}/verify",
        headers=mgr_headers,
        json={"decision": "VERIFIED", "auto_allocate_fifo": True},
    )
    assert admin_self_ver.status_code == 200, admin_self_ver.text
    assert admin_self_ver.json()["status"] == "VERIFIED"
    assert admin_self_ver.json()["receipt"]["is_locked"] is True
