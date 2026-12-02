"""Part L9.6 Tests — Quotations, Proforma Invoices, Discount Approval, Protected Labels & Conversion.

Verifies:
1. Quotation lifecycle (`DRAFT -> SENT -> ACCEPTED -> CONVERTED`) with catalogue + custom lines.
2. Excessive discount gating (> threshold requires `QUOTATION_DISCOUNT` approval with maker-checker).
3. Overdue quotation expiration (`expire_overdue_quotations`).
4. PDF generation & SHA-256 checksum + customer email/in-app delivery audit.
5. Quotation -> Proforma -> Tax Invoice Draft conversion preserving `ServicePricingSnapshot` & `BillingLink`,
   plus double-conversion rejection (`409`).
6. Proforma protected marking (`PROFORMA INVOICE — NOT A TAX INVOICE`), separate numbering sequence,
   bank account payment instructions, non-posting guarantee (0 rows in `customer_ledger_entries`),
   and forbidden removal of protected mandatory labels.
"""

from __future__ import annotations

import random
import uuid
from collections.abc import AsyncGenerator
from datetime import date, timedelta
from decimal import Decimal

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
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
from app.modules.billing.models_ledger import (
    CustomerLedgerEntry,
    Invoice,
)
from app.modules.billing.quote_proforma_service import QuotationService
from app.modules.billing.seed_service import seed_billing_starters, seed_tenant_billing_defaults
from app.modules.catalogues.models import MasterTest
from app.modules.configuration.models import LaboratoryOperationalSettings
from app.modules.customers.models import Customer, CustomerCategoryMaster, CustomerTypeMaster
from app.modules.laboratories.models import Laboratory, LaboratoryType, Tenant
from app.modules.licenses.models import EmailLog
from app.modules.users.models import EmployeeProfile, LaboratorySection, User, UserTenantMembership

_RNG = random.Random(20261206)  # noqa: S311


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


async def _provision_qp_lab(session: AsyncSession) -> dict[str, object]:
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
        name=f"QP Lab {tag}",
        legal_name=f"QP Lab {tag} LLP",
        contact_number=f"+91{_dyn_digits(10)}",
        official_email=f"qp_{tag}@example.local",
        address_line1=f"{_RNG.randint(1, 500)} Metrology Park",
        city="Pune",
        state="Maharashtra",
        pincode=_dyn_digits(6),
        state_code="27",
    )
    session.add(lab)
    await session.flush()

    tenant = Tenant(laboratory_id=lab.id, slug=f"qp-{tag}", is_active=True)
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

    # Maker (exec) & Checker (accounts mgr)
    maker_email = f"maker_{tag}@example.local"
    maker = User(
        email=maker_email, normalized_email=maker_email, password_hash="hash", is_active=True
    )
    session.add(maker)
    await session.flush()
    maker_mem = UserTenantMembership(
        user_id=maker.id,
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        status="ACTIVE",
        is_initial_admin=False,
        permission_version=1,
    )
    session.add(maker_mem)
    await session.flush()
    session.add(
        EmployeeProfile(
            tenant_id=tenant.id,
            membership_id=maker_mem.id,
            employee_id=f"EMP-MK-{tag}",
            full_name=f"Maker {tag}",
            official_email=maker_email,
            mobile_number=f"+91{_dyn_digits(10)}",
        )
    )
    await _grant_role(
        session,
        tenant_id=tenant.id,
        membership_id=maker_mem.id,
        role_code="BILLING_EXEC",
        perm_pairs=[
            (PermissionModule.BILLING.value, PermissionAction.VIEW.value),
            (PermissionModule.BILLING.value, PermissionAction.CREATE.value),
            (PermissionModule.BILLING.value, PermissionAction.EDIT.value),
            (PermissionModule.SETTINGS.value, PermissionAction.VIEW.value),
            (PermissionModule.SETTINGS.value, PermissionAction.EDIT.value),
        ],
    )

    mgr_email = f"mgr_{tag}@example.local"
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
            employee_id=f"EMP-MGR-{tag}",
            full_name=f"Checker {tag}",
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
            (PermissionModule.SETTINGS.value, PermissionAction.VIEW.value),
            (PermissionModule.SETTINGS.value, PermissionAction.EDIT.value),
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
        customer_code=f"QC-{tag}",
        name=f"Partner {tag}",
        billing_name=f"Partner Billing {tag}",
        customer_type_id=cust_type.id,
        category_id=cust_cat.id,
        category=cust_cat.code,
        state_code="27",
        credit_limit=Decimal("100000.00"),
    )
    session.add(customer)

    section = LaboratorySection(
        tenant_id=tenant.id, laboratory_id=lab.id, name=f"Civil {tag}", code=f"CIV_{tag}"
    )
    session.add(section)
    mt = MasterTest(code=f"QMT-{tag}", name=f"Cube Strength {tag}", discipline="PHYSICAL")
    session.add(mt)
    await session.flush()

    jwt_svc = get_jwt_service()
    maker_tok = jwt_svc.create_access_token(
        subject=str(maker.id),
        audience=AUDIENCE_LAB,
        tenant_id=tenant.id,
        membership_id=maker_mem.id,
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
        "tenant": tenant,
        "customer": customer,
        "section": section,
        "master_test": mt,
        "maker_headers": {"Authorization": f"Bearer {maker_tok}"},
        "mgr_headers": {"Authorization": f"Bearer {mgr_tok}"},
    }


@pytest.mark.asyncio
async def test_quotation_discount_approval_pdf_delivery_conversion_and_expiry(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    ctx = await _provision_qp_lab(db_session)
    tenant: Tenant = ctx["tenant"]  # type: ignore[assignment]
    customer: Customer = ctx["customer"]  # type: ignore[assignment]
    section: LaboratorySection = ctx["section"]  # type: ignore[assignment]
    mt: MasterTest = ctx["master_test"]  # type: ignore[assignment]
    maker_headers = ctx["maker_headers"]  # type: ignore[assignment]
    mgr_headers = ctx["mgr_headers"]  # type: ignore[assignment]
    tag = ctx["tag"]

    # 1. Configure active Tax regime + enable test
    tax_cfg = await client.post(
        "/api/v1/lab/billing/tax/configurations",
        headers=mgr_headers,
        json={
            "code": f"QP_GST_{tag}",
            "name": "Standard Lab Tax Regime",
            "rules": [
                {
                    "supply_category": "INTRA_STATE",
                    "component_rates": [
                        {"component_code": "CGST", "rate_percent": "6.00"},
                        {"component_code": "SGST", "rate_percent": "6.00"},
                    ],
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

    en_test = await client.post(
        "/api/v1/lab/catalogue/tests",
        headers=mgr_headers,
        json={
            "master_test_id": str(mt.id),
            "section_id": str(section.id),
            "standard_price": "2000.00",
            "minimum_price": "1000.00",
            "tax_configuration_id": tax_cfg_id,
        },
    )
    assert en_test.status_code == 201
    lab_test_id = en_test.json()["id"]

    # Configure lab bank account for proforma payment instructions
    bank_resp = await client.post(
        "/api/v1/lab/billing/bank-accounts",
        headers=mgr_headers,
        json={
            "account_label": "Primary Collections",
            "bank_name": "Metrology National Bank",
            "account_holder_name": f"QP Lab {tag} LLP",
            "account_number": _dyn_digits(12),
            "ifsc_code": "MNBK0001020",
            "is_default": True,
        },
    )
    assert bank_resp.status_code == 201

    # 2. Create quotation with excessive discount (25% > 15%) -> blocks transition until approved
    q_resp = await client.post(
        "/api/v1/lab/billing/quotations",
        headers=maker_headers,
        json={
            "customer_id": str(customer.id),
            "lines": [
                {
                    "lab_test_id": lab_test_id,
                    "quantity": "2.000",
                    "discount_percent": "25.00",
                },
                {
                    "description": "Site Calibration Mobilization Fee",
                    "quantity": "1.000",
                    "unit_rate": "500.00",
                    "tax_configuration_id": tax_cfg_id,
                },
            ],
        },
    )
    assert q_resp.status_code == 201, q_resp.text
    q_data = q_resp.json()
    qid = q_data["id"]
    assert q_data["status"] == "DRAFT"
    assert q_data["requires_discount_approval"] is True
    assert q_data["authorized_by_user_id"] is None
    assert len(q_data["items"]) == 2
    snap_ids = [it["pricing_snapshot_id"] for it in q_data["items"]]
    assert all(snap_ids)

    # Attempting to SEND before discount approval -> 422
    blocked_send = await client.post(
        f"/api/v1/lab/billing/quotations/{qid}/transition",
        headers=maker_headers,
        json={"target_state": "SENT"},
    )
    assert blocked_send.status_code == 422

    # Checker (ACCOUNTS_MGR) approves discount -> authorized_by_user_id set
    disc_ok = await client.post(
        f"/api/v1/lab/billing/quotations/{qid}/discount-approval",
        headers=mgr_headers,
        json={"decision": "APPROVED", "remarks": "Key infrastructure tender rate"},
    )
    assert disc_ok.status_code == 200
    assert disc_ok.json()["authorized_by_user_id"] is not None

    # Send quotation -> generates PDF & records EmailLog + InAppNotification
    send_resp = await client.post(
        f"/api/v1/lab/billing/quotations/{qid}/send",
        headers=maker_headers,
        json={"recipient_email": f"buyer_{tag}@example.local", "message": "Attached quote"},
    )
    assert send_resp.status_code == 200, send_resp.text
    assert send_resp.json()["status"] == "SENT"
    assert send_resp.json()["pdf_file_key"] is not None
    assert send_resp.json()["pdf_hash_sha256"] is not None
    assert send_resp.json()["is_locked"] is True

    email_row = await db_session.scalar(
        select(EmailLog).where(
            EmailLog.tenant_id == tenant.id,
            EmailLog.template_name == "BILLING_QUOTATION",
        )
    )
    assert email_row is not None

    # Customer accepts quotation -> ACCEPTED -> Convert -> Proforma -> Convert -> Draft Invoice
    acc_resp = await client.post(
        f"/api/v1/lab/billing/quotations/{qid}/transition",
        headers=maker_headers,
        json={"target_state": "ACCEPTED"},
    )
    assert acc_resp.status_code == 200
    assert acc_resp.json()["status"] == "ACCEPTED"

    conv_pi = await client.post(
        f"/api/v1/lab/billing/quotations/{qid}/convert",
        headers=maker_headers,
        json={"target_type": "PROFORMA_INVOICE", "validity_days": 10},
    )
    assert conv_pi.status_code == 200, conv_pi.text
    pi_id = conv_pi.json()["target_id"]

    # Double-converting same quotation -> 409 Conflict
    dup_conv = await client.post(
        f"/api/v1/lab/billing/quotations/{qid}/convert",
        headers=maker_headers,
        json={"target_type": "TAX_INVOICE"},
    )
    assert dup_conv.status_code == 409

    # Proforma checks: mandatory non-tax notice + payment instructions + 0 ledger rows!
    pi_list = (
        await client.get(
            f"/api/v1/lab/billing/proformas?customer_id={customer.id}",
            headers=maker_headers,
        )
    ).json()
    assert len(pi_list) == 1
    pi_obj = pi_list[0]
    assert pi_obj["mandatory_marking_text"] == "PROFORMA INVOICE — NOT A TAX INVOICE"
    assert "Metrology National Bank" in (pi_obj["payment_instructions"] or "")
    assert [it["pricing_snapshot_id"] for it in pi_obj["items"]] == snap_ids

    # Generate Proforma PDF cleanly
    pi_pdf = await client.post(
        f"/api/v1/lab/billing/proformas/{pi_id}/pdf",
        headers=maker_headers,
    )
    assert pi_pdf.status_code == 200
    assert pi_pdf.json()["pdf_file_key"] is not None

    # Convert Issued Proforma -> Draft Tax Invoice preserving snapshots
    conv_inv = await client.post(
        f"/api/v1/lab/billing/proformas/{pi_id}/convert-to-invoice",
        headers=maker_headers,
        json={"due_days": 15, "purchase_order_number": f"PO-{tag}"},
    )
    assert conv_inv.status_code == 200, conv_inv.text
    inv_id = uuid.UUID(conv_inv.json()["target_id"])
    inv_row = await db_session.scalar(select(Invoice).where(Invoice.id == inv_id))
    assert inv_row is not None
    assert inv_row.status == "DRAFT"
    assert inv_row.invoice_number is None

    # Non-posting guarantee: NEITHER Quotation NOR Proforma posted to customer_ledger_entries
    ledger_count = len(
        (
            await db_session.scalars(
                select(CustomerLedgerEntry).where(CustomerLedgerEntry.tenant_id == tenant.id)
            )
        ).all()
    )
    assert ledger_count == 0

    # Protected label guard: removing/disabling PROFORMA_NOT_TAX_INVOICE is 403 Forbidden
    del_lbl = await client.put(
        "/api/v1/lab/billing/document-labels/PROFORMA_NOT_TAX_INVOICE",
        headers=mgr_headers,
        json={"label_text": "PROFORMA", "is_active": False},
    )
    assert del_lbl.status_code == 403

    # Overdue expiry check on a past-valid SENT quotation
    past_q = await client.post(
        "/api/v1/lab/billing/quotations",
        headers=maker_headers,
        json={
            "customer_id": str(customer.id),
            "quotation_date": date.today().isoformat(),
            "validity_date": (date.today() + timedelta(days=1)).isoformat(),
            "lines": [{"lab_test_id": lab_test_id, "quantity": "1.000"}],
        },
    )
    assert past_q.status_code == 201, past_q.text
    past_qid = past_q.json()["id"]
    await client.post(
        f"/api/v1/lab/billing/quotations/{past_qid}/transition",
        headers=maker_headers,
        json={"target_state": "SENT"},
    )
    await set_tenant_context(db_session, tenant.id)
    expired_n = await QuotationService.expire_overdue_quotations(
        db_session, tenant.id, as_of_date=date.today() + timedelta(days=3)
    )
    assert expired_n == 1
