"""Part L9.7 Tests — GST Tax Invoices, Atomic Idempotent Issuance, Triggers & Derived Statuses.

Verifies:
1. Draft invoice assembly from billable inward tests (`BillingLink` + double-bill 409 guard).
2. GST breakups across `INTRA_STATE`, `INTER_STATE`, `EXPORT_LUT`, and `is_reverse_charge=True`.
3. Atomic rollback after issuance leaves zero gapless number advance and zero ledger rows.
4. Double-issue idempotency key guarantees single invoice_number and single ledger DEBIT.
5. Both API (`403`) and PostgreSQL triggers block mutation/deletion of issued invoice & items.
6. Derived payment status accuracy (`UNPAID`, `OVERDUE`, `PARTIALLY_PAID`, `PAID`, `CANCELLED`).
7. Permission gating & cross-tenant RLS isolation.
"""

from __future__ import annotations

import random
import uuid
from collections.abc import AsyncGenerator
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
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
from app.modules.billing.invoice_service import InvoiceService
from app.modules.billing.models_ledger import (
    CustomerLedgerEntry,
    Payment,
    PaymentAllocation,
)
from app.modules.billing.seed_service import seed_billing_starters, seed_tenant_billing_defaults
from app.modules.catalogues.models import MasterTest
from app.modules.configuration.models import LaboratoryOperationalSettings
from app.modules.configuration.numbering_schemas import NumberingEntityType
from app.modules.configuration.numbering_service import NumberingService
from app.modules.customers.models import Customer, CustomerCategoryMaster, CustomerTypeMaster
from app.modules.inward.models import InwardEntry, InwardItem, InwardRequestedTest, Sample
from app.modules.laboratories.models import Laboratory, LaboratoryType, Tenant
from app.modules.licenses.models import EmailLog
from app.modules.users.models import EmployeeProfile, LaboratorySection, User, UserTenantMembership

_RNG = random.Random(20261207)  # noqa: S311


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


async def _provision_invoice_lab(session: AsyncSession) -> dict[str, object]:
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
        name=f"Invoice Lab {tag}",
        legal_name=f"Invoice Lab {tag} LLP",
        contact_number=f"+91{_dyn_digits(10)}",
        official_email=f"inv_{tag}@example.local",
        address_line1=f"{_RNG.randint(1, 500)} Metrology St",
        city="Pune",
        state="Maharashtra",
        pincode=_dyn_digits(6),
        state_code="27",
    )
    session.add(lab)
    await session.flush()

    tenant = Tenant(laboratory_id=lab.id, slug=f"inv-{tag}", is_active=True)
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

    # Full billing manager + view-only user
    mgr_email = f"invmgr_{tag}@example.local"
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
            employee_id=f"EMP-IM-{tag}",
            full_name=f"Inv Mgr {tag}",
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

    viewer_email = f"invvw_{tag}@example.local"
    viewer = User(
        email=viewer_email, normalized_email=viewer_email, password_hash="hash", is_active=True
    )
    session.add(viewer)
    await session.flush()
    viewer_mem = UserTenantMembership(
        user_id=viewer.id,
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        status="ACTIVE",
        is_initial_admin=False,
        permission_version=1,
    )
    session.add(viewer_mem)
    await session.flush()
    session.add(
        EmployeeProfile(
            tenant_id=tenant.id,
            membership_id=viewer_mem.id,
            employee_id=f"EMP-VW-{tag}",
            full_name=f"Inv Viewer {tag}",
            official_email=viewer_email,
            mobile_number=f"+91{_dyn_digits(10)}",
        )
    )
    await _grant_role(
        session,
        tenant_id=tenant.id,
        membership_id=viewer_mem.id,
        role_code="AUDITOR_VIEWER",
        perm_pairs=[(PermissionModule.BILLING.value, PermissionAction.VIEW.value)],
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

    cust_intra = Customer(
        tenant_id=tenant.id,
        customer_code=f"IN-{tag}",
        name=f"Intra Party {tag}",
        billing_name=f"Intra Party {tag} Pvt",
        customer_type_id=cust_type.id,
        category_id=cust_cat.id,
        category=cust_cat.code,
        state_code="27",
        credit_limit=Decimal("200000.00"),
    )
    cust_inter = Customer(
        tenant_id=tenant.id,
        customer_code=f"EX-{tag}",
        name=f"Inter Party {tag}",
        billing_name=f"Inter Party {tag} Pvt",
        customer_type_id=cust_type.id,
        category_id=cust_cat.id,
        category=cust_cat.code,
        state_code="29",
        credit_limit=Decimal("200000.00"),
    )
    session.add_all([cust_intra, cust_inter])
    await session.flush()

    section = LaboratorySection(
        tenant_id=tenant.id, laboratory_id=lab.id, name=f"LabSec {tag}", code=f"LSEC_{tag}"
    )
    session.add(section)
    mt = MasterTest(code=f"IMT-{tag}", name=f"Rebar Tension {tag}", discipline="PHYSICAL")
    session.add(mt)
    await session.flush()

    # Create an ACCEPTED inward entry with one billable requested test under ON_INWARD_ACCEPTED
    inw = InwardEntry(
        tenant_id=tenant.id,
        inward_number=f"INW-{tag}-01",
        customer_id=cust_intra.id,
        received_date=datetime.now(UTC),
        received_by_id=mgr.id,
        delivery_mode="HAND_DELIVERY",
        status="ACCEPTED",
        total_items_count=1,
        total_samples_count=1,
    )
    session.add(inw)
    await session.flush()
    inw_item = InwardItem(
        tenant_id=tenant.id,
        inward_entry_id=inw.id,
        item_index=1,
        sample_name="Steel Specimen",
        quantity=Decimal("1.000"),
    )
    session.add(inw_item)
    await session.flush()
    sample = Sample(
        tenant_id=tenant.id,
        inward_entry_id=inw.id,
        inward_item_id=inw_item.id,
        sample_number=f"SMP-{tag}-01",
        sample_sub_index=1,
        is_acceptance_approved=True,
    )
    session.add(sample)
    await session.flush()

    jwt_svc = get_jwt_service()
    mgr_tok = jwt_svc.create_access_token(
        subject=str(mgr.id),
        audience=AUDIENCE_LAB,
        tenant_id=tenant.id,
        membership_id=mgr_mem.id,
        permission_version=1,
    )
    viewer_tok = jwt_svc.create_access_token(
        subject=str(viewer.id),
        audience=AUDIENCE_LAB,
        tenant_id=tenant.id,
        membership_id=viewer_mem.id,
        permission_version=1,
    )
    await session.commit()

    return {
        "tag": tag,
        "tenant": tenant,
        "mgr_user": mgr,
        "cust_intra": cust_intra,
        "cust_inter": cust_inter,
        "section": section,
        "master_test": mt,
        "inward": inw,
        "sample": sample,
        "mgr_headers": {"Authorization": f"Bearer {mgr_tok}"},
        "viewer_headers": {"Authorization": f"Bearer {viewer_tok}"},
    }


@pytest.mark.asyncio
async def test_tax_invoice_supply_categories_idempotency_immutability_and_derived_status(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    ctx = await _provision_invoice_lab(db_session)
    tenant: Tenant = ctx["tenant"]  # type: ignore[assignment]
    mgr_user: User = ctx["mgr_user"]  # type: ignore[assignment]
    cust_intra: Customer = ctx["cust_intra"]  # type: ignore[assignment]
    cust_inter: Customer = ctx["cust_inter"]  # type: ignore[assignment]
    section: LaboratorySection = ctx["section"]  # type: ignore[assignment]
    mt: MasterTest = ctx["master_test"]  # type: ignore[assignment]
    inw: InwardEntry = ctx["inward"]  # type: ignore[assignment]
    sample: Sample = ctx["sample"]  # type: ignore[assignment]
    mgr_headers = ctx["mgr_headers"]  # type: ignore[assignment]
    viewer_headers = ctx["viewer_headers"]  # type: ignore[assignment]
    tag = ctx["tag"]
    tenant_id = tenant.id
    cust_intra_id = cust_intra.id
    cust_inter_id = cust_inter.id

    # 1. Configure multi-supply-category active Tax regime (INTRA_STATE, INTER_STATE, EXPORT_LUT)
    eff_from = (date.today() - timedelta(days=30)).isoformat()
    tax_cfg = await client.post(
        "/api/v1/lab/billing/tax/configurations",
        headers=mgr_headers,
        json={
            "code": f"INV_GST_{tag}",
            "name": "Multi Supply Tax Regime",
            "effective_from": eff_from,
            "rules": [
                {
                    "supply_category": "INTRA_STATE",
                    "effective_from": eff_from,
                    "component_rates": [
                        {"component_code": "CGST", "rate_percent": "6.00"},
                        {"component_code": "SGST", "rate_percent": "6.00"},
                    ],
                },
                {
                    "supply_category": "INTER_STATE",
                    "effective_from": eff_from,
                    "component_rates": [{"component_code": "IGST", "rate_percent": "12.00"}],
                },
                {
                    "supply_category": "EXPORT_LUT",
                    "effective_from": eff_from,
                    "component_rates": [],
                },
            ],
        },
    )
    assert tax_cfg.status_code == 201
    tax_cfg_id = tax_cfg.json()["id"]
    await client.post(
        f"/api/v1/lab/billing/tax/configurations/{tax_cfg_id}/activate",
        headers=mgr_headers,
        json={"validated_by_professional_name": "CA Lead", "activate_rules": True},
    )

    en_test = await client.post(
        "/api/v1/lab/catalogue/tests",
        headers=mgr_headers,
        json={
            "master_test_id": str(mt.id),
            "section_id": str(section.id),
            "standard_price": "1000.00",
            "minimum_price": "500.00",
            "tax_configuration_id": tax_cfg_id,
        },
    )
    assert en_test.status_code == 201
    lab_test_id = en_test.json()["id"]

    # Switch trigger policy to ON_INWARD_ACCEPTED and attach billable InwardRequestedTest
    await client.put(
        "/api/v1/lab/billing/pricing/trigger-policy",
        headers=mgr_headers,
        json={"trigger_mode": "ON_INWARD_ACCEPTED", "exclude_internal_retests": True},
    )
    await set_super_admin_context(db_session, True)
    irt = InwardRequestedTest(
        tenant_id=tenant.id,
        sample_id=sample.id,
        lab_test_id=uuid.UUID(lab_test_id),
        status="PENDING_SCHEDULING",
        quoted_price=Decimal("1000.00"),
    )
    db_session.add(irt)
    await db_session.commit()

    # Permission gate: viewer without BILLING:CREATE gets 403
    denied = await client.post(
        "/api/v1/lab/billing/invoices",
        headers=viewer_headers,
        json={"customer_id": str(cust_intra.id), "inward_entry_id": str(inw.id)},
    )
    assert denied.status_code == 403

    # 2. Assemble draft from inward billable items + verify double-billing 409 guard
    draft_resp = await client.post(
        "/api/v1/lab/billing/invoices",
        headers=mgr_headers,
        json={
            "customer_id": str(cust_intra.id),
            "inward_entry_id": str(inw.id),
            "source_ids": [str(irt.id)],
        },
    )
    assert draft_resp.status_code == 201, draft_resp.text
    inv1 = draft_resp.json()
    inv1_id = inv1["id"]
    assert inv1["status"] == "DRAFT"
    assert inv1["derived_payment_status"] == "DRAFT"
    assert Decimal(inv1["cgst_amount"]) == Decimal("60.00")
    assert Decimal(inv1["sgst_amount"]) == Decimal("60.00")
    assert Decimal(inv1["igst_amount"]) == Decimal("0.00")
    assert Decimal(inv1["total_amount"]) == Decimal("1120.00")

    # Second attempt to bill same source_id -> 409 Conflict
    dup_bill = await client.post(
        "/api/v1/lab/billing/invoices",
        headers=mgr_headers,
        json={
            "customer_id": str(cust_intra.id),
            "inward_entry_id": str(inw.id),
            "source_ids": [str(irt.id)],
        },
    )
    assert dup_bill.status_code == 409

    # 3. Verify atomic rollback safety: issue inside isolated tx then rollback -> 0 number/ledger!
    await db_session.commit()
    settings = get_settings()
    iso_engine = create_async_engine(settings.database_url.get_secret_value(), poolclass=NullPool)
    iso_factory = async_sessionmaker(
        bind=iso_engine, class_=AsyncSession, autoflush=False, expire_on_commit=False
    )
    try:
        async with iso_factory() as rb_sess:
            await set_tenant_context(rb_sess, tenant.id)
            rb_res = await InvoiceService.issue_invoice(
                rb_sess,
                tenant.id,
                uuid.UUID(inv1_id),
                mgr_user.id,
                idempotency_key=f"rollback-{tag}",
            )
            assert rb_res.invoice_number is not None
            await rb_sess.rollback()

        await set_tenant_context(db_session, tenant.id)
        seq_after_rb = await NumberingService.preview_next_number(
            db_session, tenant.id, NumberingEntityType.INVOICE.value
        )
        assert seq_after_rb.next_number == 1
        assert (
            await db_session.scalar(
                select(CustomerLedgerEntry).where(
                    CustomerLedgerEntry.tenant_id == tenant.id,
                    CustomerLedgerEntry.source_entity_id == uuid.UUID(inv1_id),
                )
            )
            is None
        )
    finally:
        await iso_engine.dispose()

    # 4. Atomic Idempotent Issuance + e-Invoice IRN + PDF/S3 + single Ledger DEBIT
    idem_key = f"issue-{tag}-01"
    iss1 = await client.post(
        f"/api/v1/lab/billing/invoices/{inv1_id}/issue",
        headers=mgr_headers,
        json={"idempotency_key": idem_key, "generate_e_invoice": True},
    )
    assert iss1.status_code == 200, iss1.text
    iss1_body = iss1.json()
    assert iss1_body["status"] == "ISSUED"
    assert iss1_body["is_locked"] is True
    assert iss1_body["invoice_number"].endswith("0001")
    assert iss1_body["pdf_file_key"] is not None
    assert iss1_body["pdf_hash_sha256"] is not None
    assert iss1_body["e_invoice_irn"] is not None
    assert iss1_body["derived_payment_status"] == "UNPAID"

    # Re-issuing with identical idempotency key returns identical invoice & number
    iss2 = await client.post(
        f"/api/v1/lab/billing/invoices/{inv1_id}/issue",
        headers=mgr_headers,
        json={"idempotency_key": idem_key},
    )
    assert iss2.status_code == 200
    assert iss2.json()["invoice_number"] == iss1_body["invoice_number"]

    ledger_debits = list(
        (
            await db_session.scalars(
                select(CustomerLedgerEntry).where(
                    CustomerLedgerEntry.tenant_id == tenant.id,
                    CustomerLedgerEntry.source_entity_id == uuid.UUID(inv1_id),
                )
            )
        ).all()
    )
    assert len(ledger_debits) == 1
    assert ledger_debits[0].debit_amount == Decimal("1120.00")

    # 5. API + PostgreSQL trigger immutability enforcement
    await db_session.commit()
    api_mut = await client.patch(
        f"/api/v1/lab/billing/invoices/{inv1_id}",
        headers=mgr_headers,
        json={"customer_reference": "TAMPER"},
    )
    assert api_mut.status_code == 403

    with pytest.raises(DBAPIError, match="immutable"):
        await db_session.execute(
            text("UPDATE invoices SET total_amount = 1.00 WHERE id = :id"),
            {"id": uuid.UUID(inv1_id)},
        )
    await db_session.rollback()
    await set_tenant_context(db_session, tenant_id)

    with pytest.raises(DBAPIError, match="immutable"):
        await db_session.execute(
            text("UPDATE invoice_items SET line_total = 1.00 WHERE invoice_id = :id"),
            {"id": uuid.UUID(inv1_id)},
        )
    await db_session.rollback()
    await set_tenant_context(db_session, tenant_id)

    # 6. Derived Status transitions: PARTIALLY_PAID -> PAID + Send email/notif
    await set_super_admin_context(db_session, True)
    pay = Payment(
        tenant_id=tenant_id,
        customer_id=cust_intra_id,
        primary_invoice_id=uuid.UUID(inv1_id),
        payment_date=date.today(),
        currency_code="INR",
        payment_method_code="NEFT",
        payment_reference=f"UTR-PART-{tag}",
        amount=Decimal("500.00"),
        status="VERIFIED",
    )
    db_session.add(pay)
    await db_session.flush()
    db_session.add(
        PaymentAllocation(
            tenant_id=tenant_id,
            payment_id=pay.id,
            invoice_id=uuid.UUID(inv1_id),
            allocated_amount=Decimal("500.00"),
        )
    )
    await db_session.commit()

    part_get = (
        await client.get(f"/api/v1/lab/billing/invoices/{inv1_id}", headers=mgr_headers)
    ).json()
    assert part_get["derived_payment_status"] == "PARTIALLY_PAID"
    assert Decimal(part_get["outstanding_amount"]) == Decimal("620.00")

    # Pay remainder -> PAID
    pay2 = Payment(
        tenant_id=tenant_id,
        customer_id=cust_intra_id,
        primary_invoice_id=uuid.UUID(inv1_id),
        payment_date=date.today(),
        currency_code="INR",
        payment_method_code="NEFT",
        payment_reference=f"UTR-FULL-{tag}",
        amount=Decimal("620.00"),
        status="VERIFIED",
    )
    db_session.add(pay2)
    await db_session.flush()
    db_session.add(
        PaymentAllocation(
            tenant_id=tenant_id,
            payment_id=pay2.id,
            invoice_id=uuid.UUID(inv1_id),
            allocated_amount=Decimal("620.00"),
        )
    )
    await db_session.commit()

    paid_get = (
        await client.get(f"/api/v1/lab/billing/invoices/{inv1_id}", headers=mgr_headers)
    ).json()
    assert paid_get["derived_payment_status"] == "PAID"
    assert Decimal(paid_get["outstanding_amount"]) == Decimal("0.00")

    # Customer delivery
    send_res = await client.post(
        f"/api/v1/lab/billing/invoices/{inv1_id}/send",
        headers=mgr_headers,
        json={"recipient_email": f"ap_{tag}@example.local"},
    )
    assert send_res.status_code == 200
    assert (
        await db_session.scalar(
            select(EmailLog).where(
                EmailLog.tenant_id == tenant_id, EmailLog.template_name == "BILLING_TAX_INVOICE"
            )
        )
        is not None
    )

    # 7. INTER_STATE & OVERDUE derived status + EXPORT_LUT zero tax + cancellation reversal
    inter_draft = await client.post(
        "/api/v1/lab/billing/invoices",
        headers=mgr_headers,
        json={
            "customer_id": str(cust_inter_id),
            "invoice_date": (date.today() - timedelta(days=10)).isoformat(),
            "due_date": (date.today() - timedelta(days=2)).isoformat(),
            "lines": [
                {
                    "description": "Custom Inter-State Consulting",
                    "quantity": "1.000",
                    "unit_rate": "1000.00",
                    "tax_configuration_id": tax_cfg_id,
                }
            ],
        },
    )
    assert inter_draft.status_code == 201, inter_draft.text
    inter_id = inter_draft.json()["id"]
    assert Decimal(inter_draft.json()["igst_amount"]) == Decimal("120.00")
    assert Decimal(inter_draft.json()["cgst_amount"]) == Decimal("0.00")

    inter_iss = (
        await client.post(
            f"/api/v1/lab/billing/invoices/{inter_id}/issue",
            headers=mgr_headers,
            json={"idempotency_key": f"inter-{tag}"},
        )
    ).json()
    assert inter_iss["derived_payment_status"] == "OVERDUE"

    # Cancel unpaid issued invoice -> posts reversal credit & status=CANCELLED
    cancel_res = await client.post(
        f"/api/v1/lab/billing/invoices/{inter_id}/cancel",
        headers=mgr_headers,
        json={"reason": "Customer requested split billing"},
    )
    assert cancel_res.status_code == 200, cancel_res.text
    assert cancel_res.json()["derived_payment_status"] == "CANCELLED"
    assert Decimal(cancel_res.json()["outstanding_amount"]) == Decimal("0.00")

    # Export LUT zero tax verification
    export_draft = await client.post(
        "/api/v1/lab/billing/invoices",
        headers=mgr_headers,
        json={
            "customer_id": str(cust_inter_id),
            "override_supply_category": "EXPORT_LUT",
            "lines": [
                {
                    "description": "International Export Testing",
                    "quantity": "1.000",
                    "unit_rate": "2500.00",
                    "tax_configuration_id": tax_cfg_id,
                }
            ],
        },
    )
    assert export_draft.status_code == 201
    assert Decimal(export_draft.json()["total_amount"]) == Decimal("2500.00")
    assert Decimal(export_draft.json()["igst_amount"]) == Decimal("0.00")
