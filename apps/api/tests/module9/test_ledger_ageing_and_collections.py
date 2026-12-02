"""Part L9.9 Tests — Customer Ledger Running Balance, Ageing, Collections & Reconciliation.

Verifies:
1. Controlled Opening Balance onboarding with maker-checker SoD (`403` self-approve, `200` second approver) & ledger posting.
2. Chronological running-balance ledger statement across mixed invoices, verified payments, payment bounce reversals, and date-range brought-forward totals.
3. TZ-aware overdue ageing calculation & live tenant customization of `AgeingBucketDefinition`.
4. Dynamic `CollectionStatusMaster` validation, follow-up notes, and commitment date tracking.
5. Statement PDF, formula-safe XLSX (`=`, `+`, `-`, `@` neutralized), statement email delivery, and read-only overdue reminder (zero balance/invoice mutation).
6. Ledger-to-documents reconciliation invariant (`all_reconciled=True`, `variance=0.00`) & cross-tenant isolation.
"""

from __future__ import annotations

import io
import random
import uuid
from collections.abc import AsyncGenerator
from datetime import date, timedelta
from decimal import Decimal

import pytest
from httpx import ASGITransport, AsyncClient
from openpyxl import load_workbook
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.common.deps import get_db
from app.core.config import get_settings
from app.core.security.jwt import AUDIENCE_LAB, get_jwt_service
from app.infrastructure.db.engine import get_db_session
from app.infrastructure.db.rls import set_super_admin_context, set_tenant_context
from app.main import create_app
from app.modules.access_control.enums import PermissionAction, PermissionModule
from app.modules.access_control.models import Permission, Role, RolePermission, UserRole
from app.modules.billing.document_utils import get_tenant_local_today_and_currency
from app.modules.billing.models_ledger import CustomerLedgerEntry
from app.modules.billing.seed_service import seed_billing_starters, seed_tenant_billing_defaults
from app.modules.configuration.models import LaboratoryOperationalSettings
from app.modules.customers.crypto import CustomerCrypto
from app.modules.customers.models import Customer, CustomerCategoryMaster, CustomerTypeMaster
from app.modules.laboratories.models import Laboratory, LaboratoryType, Tenant
from app.modules.licenses.models import EmailLog
from app.modules.scheduling.models import InAppNotification
from app.modules.users.models import EmployeeProfile, User, UserTenantMembership

_RNG = random.Random(20261209)  # noqa: S311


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

    for mod, act in perm_pairs:
        perm = await session.scalar(
            select(Permission).where(Permission.module == mod, Permission.action == act)
        )
        if not perm:
            perm = Permission(
                module=mod,
                action=act,
                description=f"{mod}:{act}",
                is_system_default=True,
            )
            session.add(perm)
            await session.flush()
        session.add(RolePermission(role_id=role.id, permission_id=perm.id))

    session.add(UserRole(tenant_id=tenant_id, membership_id=membership_id, role_id=role.id))
    await session.flush()


async def _make_tenant_actor(
    session: AsyncSession,
    *,
    state_code: str,
    currency_code: str,
    timezone_name: str,
) -> dict[str, object]:
    await set_super_admin_context(session)
    suffix = uuid.uuid4().hex[:6]
    lab_type = await session.scalar(select(LaboratoryType).limit(1))
    if not lab_type:
        lab_type = LaboratoryType(name=f"Type-{suffix}", code=f"TYP{suffix.upper()}")
        session.add(lab_type)
        await session.flush()

    lab = Laboratory(
        lab_type_id=lab_type.id,
        name=f"Ledger Lab {suffix}",
        legal_name=f"Ledger Lab Legal {suffix}",
        contact_number=f"+91{_dyn_digits(10)}",
        official_email=f"lab-{suffix}@test.local",
        address_line1=f"Plot {_dyn_digits(3)}",
        city="City",
        state="State",
        pincode=_dyn_digits(6),
        state_code=state_code,
    )
    session.add(lab)
    await session.flush()

    tenant = Tenant(
        laboratory_id=lab.id,
        slug=f"slug-{suffix}",
        is_active=True,
    )
    session.add(tenant)
    await session.flush()

    await set_tenant_context(session, tenant.id)
    session.add(
        LaboratoryOperationalSettings(
            tenant_id=tenant.id,
            laboratory_id=lab.id,
            currency_code=currency_code,
            timezone=timezone_name,
            financial_year_start_month=4,
            date_format="DD/MM/YYYY",
        )
    )
    await session.flush()

    await seed_billing_starters(session)
    await seed_tenant_billing_defaults(session, tenant.id)

    billing_perms = [
        (PermissionModule.BILLING.value, PermissionAction.VIEW.value),
        (PermissionModule.BILLING.value, PermissionAction.CREATE.value),
        (PermissionModule.BILLING.value, PermissionAction.EDIT.value),
        (PermissionModule.BILLING.value, PermissionAction.APPROVE.value),
        (PermissionModule.BILLING.value, PermissionAction.CONFIGURE.value),
    ]

    users: dict[str, tuple[User, str]] = {}
    jwt_svc = get_jwt_service()
    for role_code in ("ACCOUNTANT", "ACCOUNTS_MGR"):
        uid_hex = uuid.uuid4().hex[:6]
        u_email = f"{role_code.lower()}-{uid_hex}@test.local"
        user = User(
            email=u_email,
            normalized_email=u_email,
            password_hash="x",
            is_active=True,
        )
        session.add(user)
        await session.flush()
        mem = UserTenantMembership(
            user_id=user.id,
            tenant_id=tenant.id,
            laboratory_id=lab.id,
            status="ACTIVE",
            is_initial_admin=role_code == "ACCOUNTS_MGR",
            permission_version=1,
        )
        session.add(mem)
        await session.flush()
        session.add(
            EmployeeProfile(
                tenant_id=tenant.id,
                membership_id=mem.id,
                employee_id=f"EMP-{uid_hex}",
                full_name=f"{role_code} {uid_hex}",
                official_email=u_email,
                mobile_number=f"+91{_dyn_digits(10)}",
            )
        )
        await _grant_role(
            session,
            tenant_id=tenant.id,
            membership_id=mem.id,
            role_code=role_code,
            perm_pairs=billing_perms,
        )
        token = jwt_svc.create_access_token(
            subject=str(user.id),
            audience=AUDIENCE_LAB,
            tenant_id=tenant.id,
            membership_id=mem.id,
            permission_version=1,
        )
        users[role_code] = (user, token)

    ctype = CustomerTypeMaster(tenant_id=tenant.id, code=f"CT_{suffix}", display_name="Company")
    ccat = CustomerCategoryMaster(tenant_id=tenant.id, code=f"CC_{suffix}", display_name="Standard")
    session.add_all([ctype, ccat])
    await session.flush()

    cust = Customer(
        tenant_id=tenant.id,
        customer_code=f"CUST-{_dyn_digits(5)}",
        customer_type_id=ctype.id,
        category_id=ccat.id,
        category=ccat.code,
        # Leading formula payload verifies XLSX CWE-1236 neutralization in exports
        name=f"=SUM(1,2) Client {suffix}",
        billing_name=f"=SUM(1,2) Client Legal {suffix}",
        state_code=state_code,
        currency=currency_code,
        billing_address=f"Suite {_dyn_digits(2)}",
        encrypted_email=CustomerCrypto.encrypt_field(f"billing-{suffix}@test.local"),
        credit_limit=Decimal("500000.00"),
    )
    session.add(cust)
    await session.commit()

    return {
        "tenant_id": tenant.id,
        "customer": cust,
        "accountant_user": users["ACCOUNTANT"][0],
        "accountant_token": users["ACCOUNTANT"][1],
        "mgr_user": users["ACCOUNTS_MGR"][0],
        "mgr_token": users["ACCOUNTS_MGR"][1],
    }


async def _create_and_issue_invoice(
    client: AsyncClient,
    *,
    headers: dict[str, str],
    customer_id: uuid.UUID,
    invoice_date: date,
    due_date: date,
    unit_rate: Decimal,
    tax_configuration_id: str,
) -> dict[str, object]:
    create_resp = await client.post(
        "/api/v1/lab/billing/invoices",
        headers=headers,
        json={
            "customer_id": str(customer_id),
            "invoice_date": invoice_date.isoformat(),
            "due_date": due_date.isoformat(),
            "override_supply_category": "EXEMPT",
            "lines": [
                {
                    "description": f"Lab Analysis Batch {_dyn_digits(4)}",
                    "quantity": "1.000",
                    "unit_rate": str(unit_rate),
                    "tax_configuration_id": tax_configuration_id,
                }
            ],
        },
    )
    assert create_resp.status_code == 201, create_resp.text
    inv = create_resp.json()
    issue_resp = await client.post(
        f"/api/v1/lab/billing/invoices/{inv['id']}/issue",
        headers=headers,
        json={
            "invoice_date": invoice_date.isoformat(),
            "generate_e_invoice": False,
            "idempotency_key": str(uuid.uuid4()),
        },
    )
    assert issue_resp.status_code == 200, issue_resp.text
    return issue_resp.json()


@pytest.mark.asyncio
async def test_l9_9_ledger_statement_opening_balance_ageing_collections_and_reconciliation(
    db_session: AsyncSession,
    client: AsyncClient,
) -> None:
    setup = await _make_tenant_actor(
        db_session,
        state_code="27",
        currency_code="INR",
        timezone_name="Asia/Kolkata",
    )
    tenant_id = setup["tenant_id"]
    cust = setup["customer"]
    acct_headers = {"Authorization": f"Bearer {setup['accountant_token']}"}
    mgr_headers = {"Authorization": f"Bearer {setup['mgr_token']}"}
    assert isinstance(tenant_id, uuid.UUID)
    assert isinstance(cust, Customer)

    await set_tenant_context(db_session, tenant_id)
    local_today, _ = await get_tenant_local_today_and_currency(db_session, tenant_id)
    ob_date = local_today - timedelta(days=90)

    # 1. Opening balance maker-checker onboarding
    ob_create = await client.post(
        "/api/v1/lab/billing/ledger/opening-balances",
        headers=acct_headers,
        json={
            "customer_id": str(cust.id),
            "as_of_date": ob_date.isoformat(),
            "balance_side": "DEBIT",
            "amount": "1500.00",
            "remarks": "Carry-over legacy receivable",
        },
    )
    assert ob_create.status_code == 200, ob_create.text
    ob_data = ob_create.json()
    assert ob_data["status"] == "PENDING"

    # Maker cannot self-approve opening balance
    self_approve = await client.post(
        f"/api/v1/lab/billing/ledger/opening-balances/{ob_data['id']}/decide",
        headers=acct_headers,
        json={"decision": "APPROVE", "reason": "Self check"},
    )
    assert self_approve.status_code == 403

    # Accounts Manager approves -> posts OPENING_BALANCE entry to ledger
    mgr_approve = await client.post(
        f"/api/v1/lab/billing/ledger/opening-balances/{ob_data['id']}/decide",
        headers=mgr_headers,
        json={"decision": "APPROVE", "reason": "Verified against legacy balance"},
    )
    assert mgr_approve.status_code == 200, mgr_approve.text
    ob_approved = mgr_approve.json()
    assert ob_approved["status"] == "APPROVED"
    assert ob_approved["posted_ledger_entry_id"] is not None

    # Double decision blocked
    double_decide = await client.post(
        f"/api/v1/lab/billing/ledger/opening-balances/{ob_data['id']}/decide",
        headers=mgr_headers,
        json={"decision": "APPROVE", "reason": "Duplicate"},
    )
    assert double_decide.status_code == 409

    # Configure active 0% exempt TaxConfiguration & strict manual verification policy
    eff_from = (local_today - timedelta(days=120)).isoformat()
    tax_cfg = await client.post(
        "/api/v1/lab/billing/tax/configurations",
        headers=mgr_headers,
        json={
            "code": f"LDG_EXEMPT_{uuid.uuid4().hex[:6]}",
            "name": "Zero Tax Ledger Test",
            "effective_from": eff_from,
            "rules": [
                {
                    "supply_category": "EXEMPT",
                    "effective_from": eff_from,
                    "component_rates": [],
                }
            ],
        },
    )
    assert tax_cfg.status_code == 201, tax_cfg.text
    tax_cfg_id = tax_cfg.json()["id"]
    assert (
        await client.post(
            f"/api/v1/lab/billing/tax/configurations/{tax_cfg_id}/activate",
            headers=mgr_headers,
            json={"validated_by_professional_name": "CA Verify", "activate_rules": True},
        )
    ).status_code == 200

    for pm_code in ("NEFT", "CHEQUE"):
        assert (
            await client.put(
                "/api/v1/lab/billing/payments/verification-policy",
                headers=mgr_headers,
                json={
                    "payment_method_code": pm_code,
                    "auto_verify_up_to_amount": "0.00",
                    "require_second_person_verification": True,
                    "require_gateway_webhook": False,
                    "is_active": True,
                },
            )
        ).status_code == 200

    # 2. Issue 3 invoices across different due dates for ageing bucket coverage
    inv_old = await _create_and_issue_invoice(
        client,
        headers=mgr_headers,
        customer_id=cust.id,
        invoice_date=local_today - timedelta(days=60),
        due_date=local_today - timedelta(days=45),  # 45 days overdue -> BUCKET_31_60
        unit_rate=Decimal("2000.00"),
        tax_configuration_id=tax_cfg_id,
    )
    inv_recent = await _create_and_issue_invoice(
        client,
        headers=mgr_headers,
        customer_id=cust.id,
        invoice_date=local_today - timedelta(days=20),
        due_date=local_today - timedelta(days=10),  # 10 days overdue -> BUCKET_0_30
        unit_rate=Decimal("1000.00"),
        tax_configuration_id=tax_cfg_id,
    )
    await _create_and_issue_invoice(
        client,
        headers=mgr_headers,
        customer_id=cust.id,
        invoice_date=local_today - timedelta(days=1),
        due_date=local_today + timedelta(days=15),  # Not overdue yet
        unit_rate=Decimal("800.00"),
        tax_configuration_id=tax_cfg_id,
    )

    # 3. Record verified partial payment (500 allocated to inv_old) + a bounced cheque payment (300)
    pay_resp = await client.post(
        "/api/v1/lab/billing/payments",
        headers=acct_headers,
        json={
            "customer_id": str(cust.id),
            "payment_date": (local_today - timedelta(days=5)).isoformat(),
            "amount": "500.00",
            "payment_method_code": "NEFT",
            "payment_reference": f"NEFT-{_dyn_digits(8)}",
            "bank_details_json": {"bank_name": f"Settlement Bank {_dyn_digits(3)}"},
            "idempotency_key": str(uuid.uuid4()),
        },
    )
    assert pay_resp.status_code == 201, pay_resp.text
    pay_id = pay_resp.json()["id"]

    ver_resp = await client.post(
        f"/api/v1/lab/billing/payments/{pay_id}/verify",
        headers=mgr_headers,
        json={
            "decision": "VERIFIED",
            "allocations": [{"invoice_id": inv_old["id"], "allocated_amount": "500.00"}],
        },
    )
    assert ver_resp.status_code == 200, ver_resp.text

    # Record and bounce a cheque payment to verify reversal ledger net zero
    chq_resp = await client.post(
        "/api/v1/lab/billing/payments",
        headers=acct_headers,
        json={
            "customer_id": str(cust.id),
            "payment_date": (local_today - timedelta(days=3)).isoformat(),
            "amount": "300.00",
            "payment_method_code": "CHEQUE",
            "payment_reference": f"CHQ-{_dyn_digits(6)}",
            "cheque_number": _dyn_digits(6),
            "cheque_date": (local_today - timedelta(days=3)).isoformat(),
            "bank_details_json": {"bank_name": f"Clearing Bank {_dyn_digits(3)}"},
            "idempotency_key": str(uuid.uuid4()),
        },
    )
    assert chq_resp.status_code == 201, chq_resp.text
    chq_id = chq_resp.json()["id"]
    assert (
        await client.post(
            f"/api/v1/lab/billing/payments/{chq_id}/verify",
            headers=mgr_headers,
            json={
                "decision": "VERIFIED",
                "allocations": [{"invoice_id": inv_recent["id"], "allocated_amount": "300.00"}],
            },
        )
    ).status_code == 200
    assert (
        await client.post(
            f"/api/v1/lab/billing/payments/{chq_id}/bounce",
            headers=mgr_headers,
            json={"reason": "Cheque returned unpaid"},
        )
    ).status_code == 200

    # 4. Full Ledger Statement running balance check
    # Expected closing balance:
    # + 1500.00 (Opening Balance)
    # + 2000.00 (inv_old)
    # + 1000.00 (inv_recent)
    # +  800.00 (inv_not_due)
    # -  500.00 (NEFT payment)
    # -  300.00 (Cheque verified)
    # +  300.00 (Cheque bounced reversal)
    # = 4800.00
    stmt_full = await client.get(
        f"/api/v1/lab/billing/ledger/customers/{cust.id}/statement",
        headers=mgr_headers,
    )
    assert stmt_full.status_code == 200, stmt_full.text
    full_data = stmt_full.json()
    assert Decimal(full_data["opening_balance_brought_forward"]) == Decimal("0.00")
    assert Decimal(full_data["closing_balance"]) == Decimal("4800.00")
    assert len(full_data["entries"]) == 7

    # Check step-by-step monotonic correctness of running_balance
    prev_bal = Decimal("0.00")
    for row in full_data["entries"]:
        expected = prev_bal + Decimal(row["debit_amount"]) - Decimal(row["credit_amount"])
        assert Decimal(row["running_balance"]) == expected
        prev_bal = expected

    # Date-filtered statement brings forward entries before date_from
    filter_from = local_today - timedelta(days=30)
    stmt_filtered = await client.get(
        f"/api/v1/lab/billing/ledger/customers/{cust.id}/statement",
        headers=mgr_headers,
        params={"date_from": filter_from.isoformat()},
    )
    assert stmt_filtered.status_code == 200, stmt_filtered.text
    filt_data = stmt_filtered.json()
    # Prior to today-30d: Opening Balance (1500) + inv_old (2000) = 3500.00
    assert Decimal(filt_data["opening_balance_brought_forward"]) == Decimal("3500.00")
    assert Decimal(filt_data["closing_balance"]) == Decimal("4800.00")

    # 5. Dynamic Overdue Ageing Breakdown + Custom Tenant Bucket Update
    ageing_resp = await client.get(
        f"/api/v1/lab/billing/ledger/customers/{cust.id}/ageing",
        headers=mgr_headers,
    )
    assert ageing_resp.status_code == 200, ageing_resp.text
    ageing = ageing_resp.json()
    assert Decimal(ageing["total_outstanding_invoices"]) == Decimal("3300.00")
    assert Decimal(ageing["total_overdue"]) == Decimal("2500.00")  # (2000-500) + 1000
    assert Decimal(ageing["total_not_due"]) == Decimal("800.00")  # inv_not_due

    bucket_map = {b["bucket_code"]: b for b in ageing["buckets"]}
    assert Decimal(bucket_map["BUCKET_0_30"]["amount"]) == Decimal("1000.00")
    assert bucket_map["BUCKET_0_30"]["invoice_count"] == 1
    assert Decimal(bucket_map["BUCKET_31_60"]["amount"]) == Decimal("1500.00")
    assert bucket_map["BUCKET_31_60"]["invoice_count"] == 1

    # Customize tenant ageing bucket window dynamically (expand BUCKET_0_30 -> 0..50 days)
    upsert_bkt = await client.put(
        "/api/v1/lab/billing/ledger/ageing-buckets",
        headers=mgr_headers,
        json={
            "code": "BUCKET_0_30",
            "label": "0-50 Days (Custom Window)",
            "min_days_overdue": 0,
            "max_days_overdue": 50,
            "sort_order": 1,
            "color_code": "blue",
            "is_active": True,
        },
    )
    assert upsert_bkt.status_code == 200, upsert_bkt.text
    # Ensure BUCKET_31_60 starts at 51 so buckets remain non-overlapping
    assert (
        await client.put(
            "/api/v1/lab/billing/ledger/ageing-buckets",
            headers=mgr_headers,
            json={
                "code": "BUCKET_31_60",
                "label": "51-60 Days",
                "min_days_overdue": 51,
                "max_days_overdue": 60,
                "sort_order": 2,
                "color_code": "amber",
                "is_active": True,
            },
        )
    ).status_code == 200

    custom_ageing = (
        await client.get(
            f"/api/v1/lab/billing/ledger/customers/{cust.id}/ageing",
            headers=mgr_headers,
        )
    ).json()
    custom_map = {b["bucket_code"]: b for b in custom_ageing["buckets"]}
    assert Decimal(custom_map["BUCKET_0_30"]["amount"]) == Decimal("2500.00")
    assert custom_map["BUCKET_0_30"]["invoice_count"] == 2

    # 6. Collection Follow-Up Notes & Dynamic Status Validation
    bad_note = await client.post(
        "/api/v1/lab/billing/ledger/collection-notes",
        headers=mgr_headers,
        json={
            "customer_id": str(cust.id),
            "collection_status_code": "UNCONFIGURED_STATUS_XYZ",
            "note_text": "Attempted call",
        },
    )
    assert bad_note.status_code == 422

    statuses = (
        await client.get(
            "/api/v1/lab/billing/ledger/collection-statuses",
            headers=mgr_headers,
            params={"active_only": True},
        )
    ).json()
    target_status = statuses[0]["code"]
    commit_date = local_today + timedelta(days=5)
    note_ok = await client.post(
        "/api/v1/lab/billing/ledger/collection-notes",
        headers=mgr_headers,
        json={
            "customer_id": str(cust.id),
            "invoice_id": inv_old["id"],
            "collection_status_code": target_status,
            "commitment_date": commit_date.isoformat(),
            "note_text": "Spoke with AP team; NEFT promised within 5 days.",
        },
    )
    assert note_ok.status_code == 200, note_ok.text

    ageing_after_note = (
        await client.get(
            f"/api/v1/lab/billing/ledger/customers/{cust.id}/ageing",
            headers=mgr_headers,
        )
    ).json()
    assert ageing_after_note["latest_collection_status_code"] == target_status
    assert ageing_after_note["latest_commitment_date"] == commit_date.isoformat()

    # 7. Formula-Safe XLSX Export, PDF Export, Statement Email & Read-Only Overdue Reminder
    xlsx_resp = await client.get(
        f"/api/v1/lab/billing/ledger/customers/{cust.id}/statement/xlsx",
        headers=mgr_headers,
    )
    assert xlsx_resp.status_code == 200, xlsx_resp.text
    wb = load_workbook(io.BytesIO(xlsx_resp.content))
    ws = wb.active
    assert ws is not None
    # Customer display_name started with '=SUM(1,2)' -> MUST be prefixed with leading quote
    cell_cust_name = str(ws.cell(row=2, column=2).value)
    assert cell_cust_name.startswith("'="), f"Formula injection not neutralized: {cell_cust_name}"

    pdf_resp = await client.get(
        f"/api/v1/lab/billing/ledger/customers/{cust.id}/statement/pdf",
        headers=mgr_headers,
    )
    assert pdf_resp.status_code == 200
    assert pdf_resp.content.startswith(b"%PDF")

    stmt_email_resp = await client.post(
        f"/api/v1/lab/billing/ledger/customers/{cust.id}/statement/send",
        headers=mgr_headers,
        json={"message": "Monthly ledger statement attached."},
    )
    assert stmt_email_resp.status_code == 200, stmt_email_resp.text

    reminder_resp = await client.post(
        f"/api/v1/lab/billing/ledger/customers/{cust.id}/send-reminder",
        headers=mgr_headers,
        json={"invoice_ids": [inv_old["id"]]},
    )
    assert reminder_resp.status_code == 200, reminder_resp.text
    rem_data = reminder_resp.json()
    assert rem_data["mutated_financial_balances"] is False
    assert rem_data["overdue_invoice_count"] == 1
    assert Decimal(rem_data["total_overdue_amount"]) == Decimal("1500.00")

    # Confirm reminder did NOT alter CustomerLedgerEntry count or closing balance
    stmt_after_rem = (
        await client.get(
            f"/api/v1/lab/billing/ledger/customers/{cust.id}/statement",
            headers=mgr_headers,
        )
    ).json()
    assert Decimal(stmt_after_rem["closing_balance"]) == Decimal("4800.00")
    assert len(stmt_after_rem["entries"]) == 7

    email_count = await db_session.scalar(
        select(func.count(EmailLog.id)).where(EmailLog.tenant_id == tenant_id)
    )
    notif_count = await db_session.scalar(
        select(func.count(InAppNotification.id)).where(InAppNotification.tenant_id == tenant_id)
    )
    assert (email_count or 0) >= 2
    assert (notif_count or 0) >= 2

    # 8. Reconciliation Invariant Verification
    rec_resp = await client.get(
        "/api/v1/lab/billing/ledger/reconciliation",
        headers=mgr_headers,
    )
    assert rec_resp.status_code == 200, rec_resp.text
    rec_data = rec_resp.json()
    assert rec_data["all_reconciled"] is True
    assert rec_data["mismatched_customers"] == []
    assert len(rec_data["customers"]) == 1
    assert Decimal(rec_data["customers"][0]["ledger_net_balance"]) == Decimal("4800.00")
    assert Decimal(rec_data["customers"][0]["derived_documents_net_balance"]) == Decimal("4800.00")
    assert Decimal(rec_data["customers"][0]["variance"]) == Decimal("0.00")

    # 9. Cross-Tenant Isolation (DB RLS + API)
    other_setup = await _make_tenant_actor(
        db_session,
        state_code="29",
        currency_code="INR",
        timezone_name="Asia/Kolkata",
    )
    other_headers = {"Authorization": f"Bearer {other_setup['mgr_token']}"}
    cross_stmt = await client.get(
        f"/api/v1/lab/billing/ledger/customers/{cust.id}/statement",
        headers=other_headers,
    )
    assert cross_stmt.status_code in (403, 404)

    cust_id = cust.id
    await db_session.commit()
    db_session.expire_all()
    has_app_role = await db_session.scalar(
        text("SELECT 1 FROM pg_roles WHERE rolname = 'lims_app'")
    )
    if has_app_role:
        await db_session.execute(text("SET LOCAL ROLE lims_app"))
    await set_super_admin_context(db_session, False)
    await set_tenant_context(db_session, other_setup["tenant_id"])  # type: ignore[arg-type]
    rls_entries = list(
        (
            await db_session.scalars(
                select(CustomerLedgerEntry)
                .where(CustomerLedgerEntry.customer_id == cust_id)
                .execution_options(populate_existing=True)
            )
        ).all()
    )
    assert rls_entries == []
    await db_session.rollback()
