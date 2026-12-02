"""Part L9.11 Tests — Operational Expenses, Vendors, Approval Thresholds & Scope Boundary.

Verifies:
1. Dynamic `ExpenseCategory` copy-on-write customization & `ExpenseApprovalPolicy` threshold rules.
2. Vendor CRUD with live GSTIN regex/checksum validation (`422` invalid, `409` duplicate name).
3. `Expense` attachment policy enforcement, auto-approve within threshold (`APPROVED`), and maker-checker + role approval above threshold (`PENDING_APPROVAL` -> `APPROVED`, blocking `ACCOUNTANT` `403`).
4. Optional linkage to M4/M7 `Instrument` register & `NumberingService` `EXPENSE` number sequence.
5. Basic `ExpenseSummary` aggregation (with explicit scope boundary note and zero impact on `CustomerLedgerEntry`), permission gating, and cross-tenant RLS isolation.
"""

from __future__ import annotations

import random
import uuid
from collections.abc import AsyncGenerator
from decimal import Decimal

import pytest
from httpx import ASGITransport, AsyncClient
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
from app.modules.billing.models_ledger import CustomerLedgerEntry, Expense
from app.modules.billing.seed_service import seed_billing_starters, seed_tenant_billing_defaults
from app.modules.configuration.models import LaboratoryOperationalSettings
from app.modules.equipment.models import Instrument
from app.modules.laboratories.models import Laboratory, LaboratoryType, Tenant
from app.modules.users.models import EmployeeProfile, User, UserTenantMembership

_RNG = random.Random(20261211)  # noqa: S311
_GST_CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"


def _dyn_digits(n: int) -> str:
    return "".join(str(_RNG.randint(0, 9)) for _ in range(n))


def _build_dynamic_valid_gstin(state_code: str) -> str:
    """Construct a checksum-valid GSTIN dynamically from random PAN letters/digits."""
    letters = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    pan = "".join(_RNG.choice(letters) for _ in range(5)) + _dyn_digits(4) + _RNG.choice(letters)
    prefix14 = f"{state_code}{pan}1Z"
    factor = 1
    total = 0
    for ch in prefix14:
        code_point = _GST_CHARS.index(ch)
        prod = code_point * factor
        factor = 2 if factor == 1 else 1
        total += (prod // 36) + (prod % 36)
    check_char = _GST_CHARS[(36 - (total % 36)) % 36]
    return prefix14 + check_char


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


async def _provision_expense_lab(session: AsyncSession) -> dict[str, object]:
    await set_super_admin_context(session)
    tag = uuid.uuid4().hex[:6]

    lab_type = await session.scalar(select(LaboratoryType).limit(1))
    if not lab_type:
        lab_type = LaboratoryType(name=f"Type-{tag}", code=f"TYP{tag.upper()}")
        session.add(lab_type)
        await session.flush()

    lab = Laboratory(
        lab_type_id=lab_type.id,
        name=f"Expense Lab {tag}",
        legal_name=f"Expense Lab Legal {tag}",
        contact_number=f"+91{_dyn_digits(10)}",
        official_email=f"explab-{tag}@test.local",
        address_line1=f"Plot {_dyn_digits(3)}",
        city="Pune",
        state="Maharashtra",
        pincode=_dyn_digits(6),
        state_code="27",
    )
    session.add(lab)
    await session.flush()

    tenant = Tenant(laboratory_id=lab.id, slug=f"exp-{tag}", is_active=True)
    session.add(tenant)
    await session.flush()

    await set_tenant_context(session, tenant.id)
    session.add(
        LaboratoryOperationalSettings(
            tenant_id=tenant.id,
            laboratory_id=lab.id,
            currency_code="INR",
            timezone="Asia/Kolkata",
            financial_year_start_month=4,
            date_format="YYYY-MM-DD",
        )
    )
    await session.flush()

    await seed_billing_starters(session)
    await seed_tenant_billing_defaults(session, tenant.id)

    full_perms = [
        (PermissionModule.BILLING.value, PermissionAction.VIEW.value),
        (PermissionModule.BILLING.value, PermissionAction.CREATE.value),
        (PermissionModule.BILLING.value, PermissionAction.EDIT.value),
        (PermissionModule.BILLING.value, PermissionAction.APPROVE.value),
        (PermissionModule.BILLING.value, PermissionAction.CONFIGURE.value),
    ]
    view_only = [(PermissionModule.BILLING.value, PermissionAction.VIEW.value)]

    users: dict[str, str] = {}
    jwt_svc = get_jwt_service()
    for role_code, perms in (
        ("ACCOUNTANT", full_perms),
        ("ACCOUNTS_MGR", full_perms),
        ("VIEWER_AUDITOR", view_only),
    ):
        uid_hex = uuid.uuid4().hex[:6]
        u_email = f"{role_code.lower()}-{uid_hex}@test.local"
        u = User(email=u_email, normalized_email=u_email, password_hash="x", is_active=True)
        session.add(u)
        await session.flush()
        mem = UserTenantMembership(
            user_id=u.id,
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
            perm_pairs=perms,
        )
        users[role_code] = jwt_svc.create_access_token(
            subject=str(u.id),
            audience=AUDIENCE_LAB,
            tenant_id=tenant.id,
            membership_id=mem.id,
            permission_version=1,
        )

    inst = Instrument(
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        instrument_id=f"EQ-CTM-{tag.upper()}",
        name=f"Digital Compression Machine {tag}",
    )
    session.add(inst)
    await session.commit()

    return {
        "tenant_id": tenant.id,
        "instrument": inst,
        "acct_headers": {"Authorization": f"Bearer {users['ACCOUNTANT']}"},
        "mgr_headers": {"Authorization": f"Bearer {users['ACCOUNTS_MGR']}"},
        "viewer_headers": {"Authorization": f"Bearer {users['VIEWER_AUDITOR']}"},
    }


@pytest.mark.asyncio
async def test_l9_11_expenses_vendors_thresholds_equipment_link_and_rls(
    db_session: AsyncSession,
    client: AsyncClient,
) -> None:
    ctx = await _provision_expense_lab(db_session)
    tenant_id = ctx["tenant_id"]
    inst = ctx["instrument"]
    acct_headers = ctx["acct_headers"]
    mgr_headers = ctx["mgr_headers"]
    viewer_headers = ctx["viewer_headers"]
    assert isinstance(tenant_id, uuid.UUID)
    assert isinstance(inst, Instrument)
    inst_id = inst.id
    inst_code = inst.instrument_id
    assert isinstance(acct_headers, dict)
    assert isinstance(mgr_headers, dict)
    assert isinstance(viewer_headers, dict)

    # 1. Dynamic categories + copy-on-write customization
    cats = (
        await client.get(
            "/api/v1/lab/billing/expenses/categories",
            headers=mgr_headers,
            params={"active_only": True},
        )
    ).json()
    cat_by_code = {c["code"]: c for c in cats}
    assert "CALIBRATION_EXPENSES" in cat_by_code
    assert "OFFICE_EXPENSES" in cat_by_code

    upsert_cat = await client.put(
        "/api/v1/lab/billing/expenses/categories",
        headers=mgr_headers,
        json={
            "code": "NABL_AUDIT_FEES",
            "name": "NABL Assessment & Proficiency Fees",
            "description": "Accreditation fees",
            "requires_attachment": True,
            "sort_order": 11,
            "is_active": True,
        },
    )
    assert upsert_cat.status_code == 200, upsert_cat.text
    tenant_cats = (
        await client.get("/api/v1/lab/billing/expenses/categories", headers=mgr_headers)
    ).json()
    tenant_cat_map = {c["code"]: c for c in tenant_cats}
    assert "NABL_AUDIT_FEES" in tenant_cat_map
    calib_cat_id = tenant_cat_map["CALIBRATION_EXPENSES"]["id"]
    office_cat_id = tenant_cat_map["OFFICE_EXPENSES"]["id"]

    # 2. Threshold approval policies (Global auto <= 1000; Calibration auto <= 5000)
    p_global = await client.put(
        "/api/v1/lab/billing/expenses/approval-policies",
        headers=mgr_headers,
        json={
            "auto_approve_up_to_amount": "1000.00",
            "approval_required_above_amount": "1000.00",
            "approver_role_code": "ACCOUNTS_MGR",
            "is_active": True,
        },
    )
    assert p_global.status_code == 200, p_global.text

    p_calib = await client.put(
        "/api/v1/lab/billing/expenses/approval-policies",
        headers=mgr_headers,
        json={
            "expense_category_id": calib_cat_id,
            "auto_approve_up_to_amount": "5000.00",
            "approval_required_above_amount": "5000.00",
            "approver_role_code": "ACCOUNTS_MGR",
            "is_active": True,
        },
    )
    assert p_calib.status_code == 200, p_calib.text

    # 3. Vendor CRUD + GSTIN check + permission gating
    assert (
        await client.post(
            "/api/v1/lab/billing/expenses/vendors",
            headers=viewer_headers,
            json={"name": "Viewer Denied Vendor"},
        )
    ).status_code == 403

    bad_vendor = await client.post(
        "/api/v1/lab/billing/expenses/vendors",
        headers=acct_headers,
        json={"name": "Bad GSTIN Calibration Co", "gstin": "27INVALID0000Z1"},
    )
    assert bad_vendor.status_code == 422

    valid_gstin = _build_dynamic_valid_gstin("27")
    v_name = f"Precision Metrology {_dyn_digits(4)}"
    v_resp = await client.post(
        "/api/v1/lab/billing/expenses/vendors",
        headers=acct_headers,
        json={
            "name": v_name,
            "gstin": valid_gstin,
            "contact_email": f"vendor-{_dyn_digits(4)}@test.local",
        },
    )
    assert v_resp.status_code == 201, v_resp.text
    vendor_id = v_resp.json()["id"]

    # Duplicate vendor name blocked
    assert (
        await client.post(
            "/api/v1/lab/billing/expenses/vendors",
            headers=acct_headers,
            json={"name": v_name},
        )
    ).status_code == 409

    # 4. Attachment enforcement: calibration requires attachment -> blocked without bill_attachment_key
    no_att = await client.post(
        "/api/v1/lab/billing/expenses",
        headers=acct_headers,
        json={
            "vendor_id": vendor_id,
            "expense_category_id": calib_cat_id,
            "instrument_id": str(inst_id),
            "description": "Calibrating compression frame without bill PDF",
            "amount": "2000.00",
            "tax_amount": "360.00",
            "payment_method_code": "NEFT",
            "submit": True,
        },
    )
    assert no_att.status_code == 422

    # 5. Auto-approved expense within global threshold (total 944.00 <= 1000.00, no attachment needed for OFFICE_EXPENSES)
    e_auto = await client.post(
        "/api/v1/lab/billing/expenses",
        headers=acct_headers,
        json={
            "expense_category_id": office_cat_id,
            "description": "Printer stationery and lab notebooks",
            "amount": "800.00",
            "tax_amount": "144.00",
            "payment_method_code": "UPI",
            "submit": True,
        },
    )
    assert e_auto.status_code == 201, e_auto.text
    e_auto_data = e_auto.json()
    assert e_auto_data["status"] == "APPROVED"
    assert e_auto_data["expense_number"]
    assert Decimal(e_auto_data["total_amount"]) == Decimal("944.00")

    # 6. High-value equipment-linked calibration expense (total 9440.00 > 5000.00) -> requires ACCOUNTS_MGR approval
    e_high = await client.post(
        "/api/v1/lab/billing/expenses",
        headers=acct_headers,
        json={
            "vendor_id": vendor_id,
            "expense_category_id": calib_cat_id,
            "instrument_id": str(inst_id),
            "description": "Annual ISO 17025 load cell calibration",
            "amount": "8000.00",
            "tax_amount": "1440.00",
            "payment_method_code": "NEFT",
            "bill_attachment_key": f"tenants/{tenant_id}/expenses/cal-bill.pdf",
            "submit": True,
        },
    )
    assert e_high.status_code == 201, e_high.text
    e_high_data = e_high.json()
    assert e_high_data["status"] == "PENDING_APPROVAL"
    assert e_high_data["instrument_code"] == inst_code
    assert e_high_data["vendor_gstin"] == valid_gstin

    # Maker / ACCOUNTANT cannot approve expense above threshold
    assert (
        await client.post(
            f"/api/v1/lab/billing/expenses/{e_high_data['id']}/decide",
            headers=acct_headers,
            json={"decision": "APPROVE", "reason": "Self approve"},
        )
    ).status_code == 403

    # Accounts Manager approves cleanly
    e_approved = await client.post(
        f"/api/v1/lab/billing/expenses/{e_high_data['id']}/decide",
        headers=mgr_headers,
        json={"decision": "APPROVE", "reason": "Calibration certificate and invoice verified"},
    )
    assert e_approved.status_code == 200, e_approved.text
    assert e_approved.json()["status"] == "APPROVED"

    # 7. Basic Expense Summary & Strict Scope Boundary Check
    summary = (await client.get("/api/v1/lab/billing/expenses/summary", headers=mgr_headers)).json()
    assert summary["approved_count"] == 2
    assert summary["pending_count"] == 0
    assert Decimal(summary["total_approved_base_amount"]) == Decimal("8800.00")
    assert Decimal(summary["total_approved_tax_amount"]) == Decimal("1584.00")
    assert Decimal(summary["total_approved_amount"]) == Decimal("10384.00")
    assert "not a general ledger" in summary["scope_boundary_note"].lower()

    # Operational expenses NEVER leak into customer_ledger_entries
    await set_tenant_context(db_session, tenant_id)
    cust_ledger_cnt = await db_session.scalar(
        select(func.count(CustomerLedgerEntry.id)).where(CustomerLedgerEntry.tenant_id == tenant_id)
    )
    assert (cust_ledger_cnt or 0) == 0

    # 8. Cross-tenant isolation check
    other_ctx = await _provision_expense_lab(db_session)
    other_headers = other_ctx["mgr_headers"]
    assert isinstance(other_headers, dict)
    other_expenses = (
        await client.get("/api/v1/lab/billing/expenses", headers=other_headers)
    ).json()
    assert other_expenses == []
    other_vendors = (
        await client.get("/api/v1/lab/billing/expenses/vendors", headers=other_headers)
    ).json()
    assert other_vendors == []

    other_tid = other_ctx["tenant_id"]
    assert isinstance(other_tid, uuid.UUID)
    await db_session.commit()
    db_session.expire_all()
    has_app_role = await db_session.scalar(
        text("SELECT 1 FROM pg_roles WHERE rolname = 'lims_app'")
    )
    if has_app_role:
        await db_session.execute(text("SET LOCAL ROLE lims_app"))
    await set_super_admin_context(db_session, False)
    await set_tenant_context(db_session, other_tid)
    db_other_exp = list(
        (await db_session.scalars(select(Expense).execution_options(populate_existing=True))).all()
    )
    assert db_other_exp == []
    await db_session.rollback()
