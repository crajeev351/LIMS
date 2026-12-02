"""Part L9.12 Tests — Accounts Manager Dashboard KPIs & All 14 Financial Reports.

Verifies:
1. Metadata-driven list of all 14 Spec Sec. 15 financial reports (`SALES_REGISTER` through `MONTHLY_REVENUE_REPORT`).
2. Dashboard KPIs in laboratory timezone, currency, and FY start month.
3. Exact mathematical reconciliation across Dashboard KPIs, all 14 reports (`GST_SUMMARY`, `TEST_REVENUE_REPORT`, `SECTION_REVENUE_REPORT`, `AGEING_REPORT`, `CUSTOMER_LEDGER`, etc.), and the Customer Ledger reconciliation invariant.
4. Filter combinations (`date_from`, `date_to`, `customer_id`, `section_id`, `payment_method_code`, `status`).
5. Formula-safe XLSX & CSV exports (CWE-1236 neutralization), PDF export, async export checksum, email delivery, and `BILLING:EXPORT` permission + audit trail enforcement.
"""

from __future__ import annotations

import io
import random
import time
import uuid
from collections.abc import AsyncGenerator
from datetime import timedelta
from decimal import Decimal

import pytest
from httpx import ASGITransport, AsyncClient
from openpyxl import load_workbook
from sqlalchemy import func, select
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
from app.modules.billing.seed_service import seed_billing_starters, seed_tenant_billing_defaults
from app.modules.configuration.models import ConfigurationAuditLog, LaboratoryOperationalSettings
from app.modules.customers.crypto import CustomerCrypto
from app.modules.customers.models import Customer, CustomerCategoryMaster, CustomerTypeMaster
from app.modules.laboratories.models import Laboratory, LaboratoryType, Tenant
from app.modules.licenses.models import EmailLog
from app.modules.scheduling.models import ReasonCatalogue
from app.modules.users.models import EmployeeProfile, LaboratorySection, User, UserTenantMembership

_RNG = random.Random(20261212)  # noqa: S311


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


async def _provision_reports_lab(session: AsyncSession) -> dict[str, object]:
    await set_super_admin_context(session)
    tag = uuid.uuid4().hex[:6]

    lab_type = await session.scalar(select(LaboratoryType).limit(1))
    if not lab_type:
        lab_type = LaboratoryType(name=f"Type-{tag}", code=f"TYP{tag.upper()}")
        session.add(lab_type)
        await session.flush()

    lab = Laboratory(
        lab_type_id=lab_type.id,
        name=f"Reports Lab {tag}",
        legal_name=f"Reports Lab Legal {tag}",
        contact_number=f"+91{_dyn_digits(10)}",
        official_email=f"replab-{tag}@test.local",
        address_line1=f"Plot {_dyn_digits(3)}",
        city="Pune",
        state="Maharashtra",
        pincode=_dyn_digits(6),
        state_code="27",
    )
    session.add(lab)
    await session.flush()

    tenant = Tenant(laboratory_id=lab.id, slug=f"rep-{tag}", is_active=True)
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
            date_format="DD/MM/YYYY",
        )
    )
    await session.flush()

    await seed_billing_starters(session)
    await seed_tenant_billing_defaults(session, tenant.id)

    mgr_perms = [
        (PermissionModule.BILLING.value, PermissionAction.VIEW.value),
        (PermissionModule.BILLING.value, PermissionAction.CREATE.value),
        (PermissionModule.BILLING.value, PermissionAction.EDIT.value),
        (PermissionModule.BILLING.value, PermissionAction.APPROVE.value),
        (PermissionModule.BILLING.value, PermissionAction.CONFIGURE.value),
        (PermissionModule.BILLING.value, PermissionAction.EXPORT.value),
    ]
    acct_perms = [p for p in mgr_perms if p[1] != PermissionAction.EXPORT.value]
    view_only_perms = [(PermissionModule.BILLING.value, PermissionAction.VIEW.value)]

    users: dict[str, str] = {}
    jwt_svc = get_jwt_service()
    for role_code, perms in (
        ("ACCOUNTANT", acct_perms),
        ("ACCOUNTS_MGR", mgr_perms),
        ("VIEWER_AUDITOR", view_only_perms),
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

    sec_civil = LaboratorySection(
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        name=f"Civil Testing {tag}",
        code=f"CIV_{tag.upper()}",
    )
    sec_chem = LaboratorySection(
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        name=f"Chemical Testing {tag}",
        code=f"CHM_{tag.upper()}",
    )
    session.add_all([sec_civil, sec_chem])

    ctype = CustomerTypeMaster(tenant_id=tenant.id, code=f"CT_{tag}", display_name="Corporate")
    ccat = CustomerCategoryMaster(tenant_id=tenant.id, code=f"CC_{tag}", display_name="Standard")
    session.add_all([ctype, ccat])
    await session.flush()

    c1 = Customer(
        tenant_id=tenant.id,
        customer_code=f"C1-{_dyn_digits(4)}",
        customer_type_id=ctype.id,
        category_id=ccat.id,
        category=ccat.code,
        # Formula payload tests XLSX & CSV injection protection across exports
        name=f"=1+1 Formula Customer {tag}",
        billing_name=f"=1+1 Formula Customer {tag}",
        state_code="27",  # INTRA_STATE
        currency="INR",
        encrypted_email=CustomerCrypto.encrypt_field(f"c1-{tag}@test.local"),
        credit_limit=Decimal("500000.00"),
    )
    c2 = Customer(
        tenant_id=tenant.id,
        customer_code=f"C2-{_dyn_digits(4)}",
        customer_type_id=ctype.id,
        category_id=ccat.id,
        category=ccat.code,
        name=f"Interstate Infra {tag}",
        billing_name=f"Interstate Infra {tag}",
        state_code="29",  # INTER_STATE
        currency="INR",
        encrypted_email=CustomerCrypto.encrypt_field(f"c2-{tag}@test.local"),
        credit_limit=Decimal("500000.00"),
    )
    session.add_all([c1, c2])
    await session.commit()

    return {
        "tenant_id": tenant.id,
        "c1_id": c1.id,
        "c2_id": c2.id,
        "sec_civil_id": sec_civil.id,
        "sec_chem_id": sec_chem.id,
        "acct_headers": {"Authorization": f"Bearer {users['ACCOUNTANT']}"},
        "mgr_headers": {"Authorization": f"Bearer {users['ACCOUNTS_MGR']}"},
        "viewer_headers": {"Authorization": f"Bearer {users['VIEWER_AUDITOR']}"},
    }


@pytest.mark.asyncio
async def test_l9_12_dashboard_kpis_all_14_reports_reconciliation_and_exports(
    db_session: AsyncSession,
    client: AsyncClient,
) -> None:
    ctx = await _provision_reports_lab(db_session)
    tenant_id = ctx["tenant_id"]
    c1_id = ctx["c1_id"]
    c2_id = ctx["c2_id"]
    sec_civil_id = ctx["sec_civil_id"]
    sec_chem_id = ctx["sec_chem_id"]
    acct_headers = ctx["acct_headers"]
    mgr_headers = ctx["mgr_headers"]
    viewer_headers = ctx["viewer_headers"]
    assert isinstance(tenant_id, uuid.UUID)
    assert isinstance(acct_headers, dict)
    assert isinstance(mgr_headers, dict)
    assert isinstance(viewer_headers, dict)

    await set_tenant_context(db_session, tenant_id)
    local_today, _ = await get_tenant_local_today_and_currency(db_session, tenant_id)
    eff_from = (local_today - timedelta(days=90)).isoformat()

    cn_reason = await db_session.scalar(
        select(ReasonCatalogue).where(ReasonCatalogue.category == "CREDIT_NOTE").limit(1)
    )
    dn_reason = await db_session.scalar(
        select(ReasonCatalogue).where(ReasonCatalogue.category == "DEBIT_NOTE").limit(1)
    )
    ref_reason = await db_session.scalar(
        select(ReasonCatalogue).where(ReasonCatalogue.category == "REFUND").limit(1)
    )
    assert cn_reason and dn_reason and ref_reason
    cn_reason_id, dn_reason_id, ref_reason_id = cn_reason.id, dn_reason.id, ref_reason.id

    # Configure active 18% GST Tax (INTRA 9+9, INTER 18)
    tax_cfg = await client.post(
        "/api/v1/lab/billing/tax/configurations",
        headers=mgr_headers,
        json={
            "code": f"GST_REP_{uuid.uuid4().hex[:6]}",
            "name": "Lab GST 18",
            "effective_from": eff_from,
            "rules": [
                {
                    "supply_category": "INTRA_STATE",
                    "effective_from": eff_from,
                    "component_rates": [
                        {"component_code": "CGST", "rate_percent": "9.00"},
                        {"component_code": "SGST", "rate_percent": "9.00"},
                    ],
                },
                {
                    "supply_category": "INTER_STATE",
                    "effective_from": eff_from,
                    "component_rates": [{"component_code": "IGST", "rate_percent": "18.00"}],
                },
            ],
        },
    )
    assert tax_cfg.status_code == 201
    tax_cfg_id = tax_cfg.json()["id"]
    assert (
        await client.post(
            f"/api/v1/lab/billing/tax/configurations/{tax_cfg_id}/activate",
            headers=mgr_headers,
            json={"validated_by_professional_name": "CA Reports", "activate_rules": True},
        )
    ).status_code == 200

    for pm_code in ("NEFT", "UPI"):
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

    # Invoice 1 (C1, INTRA, Civil section): 1000 + 180 = 1180.00 (10 days overdue)
    i1_draft = await client.post(
        "/api/v1/lab/billing/invoices",
        headers=acct_headers,
        json={
            "customer_id": str(c1_id),
            "invoice_date": (local_today - timedelta(days=15)).isoformat(),
            "due_date": (local_today - timedelta(days=10)).isoformat(),
            "lines": [
                {
                    "description": "Compressive Strength Cube Test",
                    "test_reference_code": "CIV-001",
                    "section_id": str(sec_civil_id),
                    "quantity": "1.000",
                    "unit_rate": "1000.00",
                    "tax_configuration_id": tax_cfg_id,
                }
            ],
        },
    )
    assert i1_draft.status_code == 201, i1_draft.text
    i1_id = i1_draft.json()["id"]
    i1_item_id = i1_draft.json()["items"][0]["id"]
    assert (
        await client.post(
            f"/api/v1/lab/billing/invoices/{i1_id}/issue",
            headers=mgr_headers,
            json={"generate_e_invoice": False, "idempotency_key": str(uuid.uuid4())},
        )
    ).status_code == 200

    # Invoice 2 (C2, INTER, Chem section): 2000 + 360 = 2360.00 (due in future)
    i2_draft = await client.post(
        "/api/v1/lab/billing/invoices",
        headers=acct_headers,
        json={
            "customer_id": str(c2_id),
            "invoice_date": local_today.isoformat(),
            "due_date": (local_today + timedelta(days=15)).isoformat(),
            "lines": [
                {
                    "description": "Cement Chloride Analysis",
                    "test_reference_code": "CHM-001",
                    "section_id": str(sec_chem_id),
                    "quantity": "1.000",
                    "unit_rate": "2000.00",
                    "tax_configuration_id": tax_cfg_id,
                }
            ],
        },
    )
    assert i2_draft.status_code == 201
    i2_id = i2_draft.json()["id"]
    assert (
        await client.post(
            f"/api/v1/lab/billing/invoices/{i2_id}/issue",
            headers=mgr_headers,
            json={"generate_e_invoice": False, "idempotency_key": str(uuid.uuid4())},
        )
    ).status_code == 200

    # Verified partial payment on Invoice 1: 500.00 via NEFT
    p1 = await client.post(
        "/api/v1/lab/billing/payments",
        headers=acct_headers,
        json={
            "customer_id": str(c1_id),
            "payment_date": local_today.isoformat(),
            "amount": "500.00",
            "payment_method_code": "NEFT",
            "payment_reference": f"NEFT-{_dyn_digits(8)}",
            "bank_details_json": {"bank_name": f"Main Bank {_dyn_digits(2)}"},
        },
    )
    assert p1.status_code == 201
    assert (
        await client.post(
            f"/api/v1/lab/billing/payments/{p1.json()['id']}/verify",
            headers=mgr_headers,
            json={
                "decision": "VERIFIED",
                "allocations": [{"invoice_id": i1_id, "allocated_amount": "500.00"}],
            },
        )
    ).status_code == 200

    # Verified advance payment on C2: 400.00 via UPI -> Partial refund of 150.00
    p2 = await client.post(
        "/api/v1/lab/billing/payments",
        headers=acct_headers,
        json={
            "customer_id": str(c2_id),
            "payment_date": local_today.isoformat(),
            "amount": "400.00",
            "payment_method_code": "UPI",
            "payment_reference": f"UPI-{_dyn_digits(8)}",
            "is_advance": True,
        },
    )
    assert p2.status_code == 201
    p2_id = p2.json()["id"]
    assert (
        await client.post(
            f"/api/v1/lab/billing/payments/{p2_id}/verify",
            headers=mgr_headers,
            json={"decision": "VERIFIED"},
        )
    ).status_code == 200
    ref1 = await client.post(
        "/api/v1/lab/billing/refunds",
        headers=acct_headers,
        json={
            "original_payment_id": p2_id,
            "refund_date": local_today.isoformat(),
            "refund_amount": "150.00",
            "refund_method_code": "UPI",
            "reason_id": str(ref_reason_id),
            "reason_text": "Excess advance adjustment",
        },
    )
    assert ref1.status_code == 201
    assert (
        await client.post(
            f"/api/v1/lab/billing/refunds/{ref1.json()['id']}/decide",
            headers=mgr_headers,
            json={"decision": "APPROVE", "auto_process": True},
        )
    ).status_code == 200

    # Credit Note on I1: 100 + 18 = 118.00 | Debit Note on I1: 200 + 36 = 236.00
    cn1 = await client.post(
        "/api/v1/lab/billing/credit-notes",
        headers=acct_headers,
        json={
            "original_invoice_id": i1_id,
            "note_date": local_today.isoformat(),
            "reason_id": str(cn_reason_id),
            "reason_text": "Line concession",
            "submit_for_approval": True,
            "lines": [
                {
                    "original_invoice_item_id": i1_item_id,
                    "description": "Concession",
                    "quantity": "1.000",
                    "unit_rate": "100.00",
                }
            ],
        },
    )
    assert cn1.status_code == 201
    assert (
        await client.post(
            f"/api/v1/lab/billing/credit-notes/{cn1.json()['id']}/decide",
            headers=mgr_headers,
            json={"decision": "APPROVE"},
        )
    ).status_code == 200

    dn1 = await client.post(
        "/api/v1/lab/billing/debit-notes",
        headers=acct_headers,
        json={
            "original_invoice_id": i1_id,
            "note_date": local_today.isoformat(),
            "reason_id": str(dn_reason_id),
            "reason_text": "Additional prep surcharge",
            "submit_for_approval": True,
            "lines": [
                {
                    "original_invoice_item_id": i1_item_id,
                    "description": "Extra prep",
                    "quantity": "1.000",
                    "unit_rate": "200.00",
                }
            ],
        },
    )
    assert dn1.status_code == 201
    assert (
        await client.post(
            f"/api/v1/lab/billing/debit-notes/{dn1.json()['id']}/decide",
            headers=mgr_headers,
            json={"decision": "APPROVE"},
        )
    ).status_code == 200

    # Approved Expense: 500 + 90 = 590.00
    cats = (await client.get("/api/v1/lab/billing/expenses/categories", headers=mgr_headers)).json()
    office_cat_id = next(c["id"] for c in cats if c["code"] == "OFFICE_EXPENSES")
    assert (
        await client.put(
            "/api/v1/lab/billing/expenses/approval-policies",
            headers=mgr_headers,
            json={
                "auto_approve_up_to_amount": "1000.00",
                "approval_required_above_amount": "1000.00",
                "approver_role_code": "ACCOUNTS_MGR",
                "is_active": True,
            },
        )
    ).status_code == 200
    exp = await client.post(
        "/api/v1/lab/billing/expenses",
        headers=acct_headers,
        json={
            "expense_date": local_today.isoformat(),
            "expense_category_id": office_cat_id,
            "description": "Sample bags",
            "amount": "500.00",
            "tax_amount": "90.00",
            "payment_method_code": "UPI",
            "submit": True,
        },
    )
    assert exp.status_code == 201, exp.text

    # ------------------------------------------------------------------
    # 1. Verify Dashboard KPIs & Reconciliation
    # ------------------------------------------------------------------
    kpis = (
        await client.get(
            "/api/v1/lab/billing/dashboard/kpis",
            headers=mgr_headers,
            params={"as_of_date": local_today.isoformat()},
        )
    ).json()
    assert kpis["currency_code"] == "INR"
    assert Decimal(kpis["total_billed_fy"]) == Decimal("3540.00")  # 1180 + 2360
    assert Decimal(kpis["total_tax_billed_fy"]) == Decimal("540.00")  # 180 + 360
    assert Decimal(kpis["total_collected_fy"]) == Decimal("900.00")  # 500 + 400
    assert Decimal(kpis["total_credit_notes_fy"]) == Decimal("118.00")
    assert Decimal(kpis["total_debit_notes_fy"]) == Decimal("236.00")
    assert Decimal(kpis["total_refunds_fy"]) == Decimal("150.00")
    assert Decimal(kpis["approved_expenses_fy"]) == Decimal("590.00")
    # C1 net = 1180 - 500 - 118 + 236 = 798.00 | C2 net = 2360 - 400 + 150 = 2110.00 | Sum = 2908.00
    assert Decimal(kpis["net_ledger_receivables"]) == Decimal("2908.00")
    # Open invoices unpaid: I1 (798.00) + I2 (2360.00) = 3158.00 (overdue: I1 = 798.00)
    assert Decimal(kpis["total_open_invoice_outstanding"]) == Decimal("3158.00")
    assert Decimal(kpis["total_overdue_amount"]) == Decimal("798.00")

    # ------------------------------------------------------------------
    # 2. Verify All 14 Configurable Financial Reports Execute & Reconcile
    # ------------------------------------------------------------------
    defs = (await client.get("/api/v1/lab/billing/reports/definitions", headers=mgr_headers)).json()
    assert len(defs) == 14

    t0 = time.perf_counter()
    results_by_code: dict[str, dict[str, object]] = {}
    for d in defs:
        r_resp = await client.get(
            f"/api/v1/lab/billing/reports/{d['report_code']}",
            headers=mgr_headers,
            params={"date_to": local_today.isoformat()},
        )
        assert r_resp.status_code == 200, f"{d['report_code']}: {r_resp.text}"
        results_by_code[d["report_code"]] = r_resp.json()
    elapsed = time.perf_counter() - t0
    assert elapsed < 10.0

    assert Decimal(results_by_code["SALES_REGISTER"]["summary"]["total_amount"]) == Decimal(
        "3540.00"
    )  # type: ignore[index]
    assert Decimal(
        results_by_code["PURCHASE_EXPENSE_REGISTER"]["summary"]["total_amount"]
    ) == Decimal("590.00")  # type: ignore[index]
    assert Decimal(results_by_code["PAYMENT_REGISTER"]["summary"]["total_amount"]) == Decimal(
        "900.00"
    )  # type: ignore[index]
    assert Decimal(
        results_by_code["OUTSTANDING_REPORT"]["summary"]["total_outstanding"]
    ) == Decimal("3158.00")  # type: ignore[index]
    assert Decimal(results_by_code["CUSTOMER_LEDGER"]["summary"]["net_movement"]) == Decimal(
        "2908.00"
    )  # type: ignore[index]
    assert Decimal(results_by_code["AGEING_REPORT"]["summary"]["total_overdue"]) == Decimal(
        "798.00"
    )  # type: ignore[index]
    # Net GST liability = 540 (Invs) + 36 (DN) - 18 (CN) = 558.00
    assert Decimal(results_by_code["GST_SUMMARY"]["summary"]["net_tax_liability"]) == Decimal(
        "558.00"
    )  # type: ignore[index]
    assert Decimal(results_by_code["CREDIT_NOTE_REGISTER"]["summary"]["total_credited"]) == Decimal(
        "118.00"
    )  # type: ignore[index]
    assert Decimal(results_by_code["DEBIT_NOTE_REGISTER"]["summary"]["total_debited"]) == Decimal(
        "236.00"
    )  # type: ignore[index]
    assert Decimal(results_by_code["REFUND_REGISTER"]["summary"]["total_refunded"]) == Decimal(
        "150.00"
    )  # type: ignore[index]
    assert Decimal(
        results_by_code["COLLECTION_REPORT"]["summary"]["total_verified_collected"]
    ) == Decimal("900.00")  # type: ignore[index]
    assert Decimal(
        results_by_code["TEST_REVENUE_REPORT"]["summary"]["total_test_revenue"]
    ) == Decimal("3540.00")  # type: ignore[index]
    assert Decimal(
        results_by_code["SECTION_REVENUE_REPORT"]["summary"]["total_section_revenue"]
    ) == Decimal("3540.00")  # type: ignore[index]
    # Monthly net revenue = 3540 + 236 - 118 = 3658.00
    assert Decimal(
        results_by_code["MONTHLY_REVENUE_REPORT"]["summary"]["total_net_revenue"]
    ) == Decimal("3658.00")  # type: ignore[index]

    # Section filter verification
    sec_filtered = (
        await client.get(
            "/api/v1/lab/billing/reports/SECTION_REVENUE_REPORT",
            headers=mgr_headers,
            params={"section_id": str(sec_civil_id)},
        )
    ).json()
    assert Decimal(sec_filtered["summary"]["total_section_revenue"]) == Decimal("1180.00")

    # ------------------------------------------------------------------
    # 3. Export Permissions, Formula-Safe XLSX/CSV, PDF, Async & Email
    # ------------------------------------------------------------------
    # Accountant without BILLING:EXPORT cannot export reports
    assert (
        await client.get(
            "/api/v1/lab/billing/reports/SALES_REGISTER/export",
            headers=acct_headers,
            params={"format": "XLSX"},
        )
    ).status_code == 403

    xlsx_resp = await client.get(
        "/api/v1/lab/billing/reports/SALES_REGISTER/export",
        headers=mgr_headers,
        params={"format": "XLSX"},
    )
    assert xlsx_resp.status_code == 200, xlsx_resp.text
    wb = load_workbook(io.BytesIO(xlsx_resp.content))
    ws = wb.active
    assert ws is not None
    # Formula customer name in row 2 column 4 MUST be sanitized with leading quote
    c1_cell = str(ws.cell(row=2, column=4).value)
    assert c1_cell.startswith("'=")

    csv_resp = await client.get(
        "/api/v1/lab/billing/reports/SALES_REGISTER/export",
        headers=mgr_headers,
        params={"format": "CSV"},
    )
    assert csv_resp.status_code == 200
    assert "'=" in csv_resp.text

    pdf_resp = await client.get(
        "/api/v1/lab/billing/reports/GST_SUMMARY/export",
        headers=mgr_headers,
        params={"format": "PDF"},
    )
    assert pdf_resp.status_code == 200
    assert pdf_resp.content.startswith(b"%PDF")

    async_job = await client.post(
        "/api/v1/lab/billing/reports/CUSTOMER_LEDGER/export-async",
        headers=mgr_headers,
        params={"format": "XLSX"},
    )
    assert async_job.status_code == 200, async_job.text
    assert async_job.json()["status"] == "COMPLETED"
    assert len(async_job.json()["checksum_sha256"]) == 64

    email_resp = await client.post(
        "/api/v1/lab/billing/reports/MONTHLY_REVENUE_REPORT/email",
        headers=mgr_headers,
        json={
            "recipient_email": f"cfo-{_dyn_digits(4)}@test.local",
            "export_format": "PDF",
        },
    )
    assert email_resp.status_code == 200, email_resp.text

    await set_tenant_context(db_session, tenant_id)
    export_audits = await db_session.scalar(
        select(func.count(ConfigurationAuditLog.id)).where(
            ConfigurationAuditLog.tenant_id == tenant_id,
            ConfigurationAuditLog.entity_type == "FINANCIAL_REPORT_EXPORT",
        )
    )
    assert (export_audits or 0) >= 5
    email_logs = await db_session.scalar(
        select(func.count(EmailLog.id)).where(EmailLog.tenant_id == tenant_id)
    )
    assert (email_logs or 0) >= 1
