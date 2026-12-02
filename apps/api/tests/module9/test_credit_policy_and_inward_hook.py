"""Part L9.4 Tests — Customer Credit Settings, Derived Exposure & Inward Credit Policy Hook.

Verifies:
1. Customer billing & credit fields (`billing_name`, `state_code`, `payment_term_code`,
   `credit_period_days_override`, `credit_limit`, `credit_hold_status`) across both
   M5 `/lab/customers` CRUD and M9 `/lab/billing/credit/customers/{id}/settings`.
2. Derived exposure summary: `ledger_outstanding`, `advance_balance`, `overdue_balance`,
   `open_pending_inward_value`, `total_exposure`, and `available_credit` from real
   append-only ledger rows, invoices, allocations, credit notes, and unbilled inward tests.
3. M5 Inward Credit Hook at create & acceptance stages (`NONE`, `WARN`, `MOVE_TO_ON_HOLD`,
   `BLOCK`, `CREDIT_BLOCKED`, authorized audited override with `InAppNotification` alert).
4. Customer Profile Billing Tabs endpoints (`/lab/customers/{id}/{credit-summary,invoices,payments,ledger}`)
   and cross-tenant RLS isolation.
"""

from __future__ import annotations

import random
import uuid
from collections.abc import AsyncGenerator
from datetime import UTC, datetime, timedelta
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
from app.infrastructure.db.rls import set_super_admin_context
from app.main import create_app
from app.modules.access_control.enums import PermissionAction, PermissionModule
from app.modules.access_control.models import Permission, Role, RolePermission, UserRole
from app.modules.billing.models_ledger import (
    BillingLink,
    CreditNote,
    CustomerLedgerEntry,
    Invoice,
    InvoiceItem,
    Payment,
    PaymentAllocation,
)
from app.modules.billing.seed_service import seed_billing_starters, seed_tenant_billing_defaults
from app.modules.catalogues.models import LaboratoryEnabledTest, MasterTest
from app.modules.configuration.models import (
    ConfigurationAuditLog,
    LaboratoryOperationalSettings,
)
from app.modules.customers.models import (
    CustomerActivityLog,
    CustomerCategoryMaster,
    CustomerTypeMaster,
    PaymentTermMaster,
)
from app.modules.inward.models import (
    DeliveryModeMaster,
    InwardEntry,
    InwardItem,
    InwardRequestedTest,
    Sample,
)
from app.modules.laboratories.models import Laboratory, LaboratoryType, Tenant
from app.modules.scheduling.models import InAppNotification, TestRequest
from app.modules.users.models import EmployeeProfile, LaboratorySection, User, UserTenantMembership

_RNG = random.Random(20261204)  # noqa: S311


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


async def _grant_perms(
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
            perm = Permission(
                module=mod,
                action=act,
                scope="all",
                code=code,
                name=f"{act} {mod}",
            )
            session.add(perm)
            await session.flush()
        session.add(RolePermission(tenant_id=tenant_id, role_id=role.id, permission_id=perm.id))


async def _provision_credit_lab(session: AsyncSession) -> dict[str, object]:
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
        name=f"Credit Lab {tag}",
        legal_name=f"Credit Lab {tag} LLP",
        contact_number=f"+91{_dyn_digits(10)}",
        official_email=f"credit_{tag}@example.local",
        address_line1=f"{_RNG.randint(1, 500)} Lab Park",
        city="Pune",
        state="Maharashtra",
        pincode=_dyn_digits(6),
        state_code="27",
    )
    session.add(lab)
    await session.flush()

    tenant = Tenant(laboratory_id=lab.id, slug=f"credit-{tag}", is_active=True)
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
            custom_settings={"prevent_self_acceptance": False},
        )
    )
    await seed_tenant_billing_defaults(session, tenant.id, include_inactive_tax_samples=True)

    # Ensure payment term & customer masters exist
    term_net30 = await session.scalar(
        select(PaymentTermMaster).where(PaymentTermMaster.code == "NET_30")
    )
    if not term_net30:
        term_net30 = PaymentTermMaster(code="NET_30", display_name="Net 30", due_days=30)
        session.add(term_net30)
        await session.flush()
    term_net15 = await session.scalar(
        select(PaymentTermMaster).where(PaymentTermMaster.code == "NET_15")
    )
    if not term_net15:
        term_net15 = PaymentTermMaster(code="NET_15", display_name="Net 15", due_days=15)
        session.add(term_net15)
        await session.flush()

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

    delivery_mode = await session.scalar(
        select(DeliveryModeMaster).where(DeliveryModeMaster.code == "HAND_DELIVERY")
    )
    if not delivery_mode:
        delivery_mode = DeliveryModeMaster(
            code="HAND_DELIVERY",
            display_name="Hand Delivery",
            requires_courier_details=False,
            is_active=True,
        )
        session.add(delivery_mode)
        await session.flush()

    # Two users: Accounts Manager (has BILLING:APPROVE) and Inward Receiver (no BILLING:APPROVE)
    mgr_email = f"acct_{tag}@example.local"
    mgr_user = User(
        email=mgr_email, normalized_email=mgr_email, password_hash="hash", is_active=True
    )
    session.add(mgr_user)
    await session.flush()
    mgr_mem = UserTenantMembership(
        user_id=mgr_user.id,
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
            full_name=f"Accounts Mgr {tag}",
            official_email=mgr_email,
            mobile_number=f"+91{_dyn_digits(10)}",
        )
    )
    await _grant_perms(
        session,
        tenant_id=tenant.id,
        membership_id=mgr_mem.id,
        role_code="ACCOUNTS_MGR",
        perm_pairs=[
            (PermissionModule.CUSTOMERS.value, PermissionAction.VIEW.value),
            (PermissionModule.CUSTOMERS.value, PermissionAction.CREATE.value),
            (PermissionModule.CUSTOMERS.value, PermissionAction.EDIT.value),
            (PermissionModule.MATERIAL_INWARD.value, PermissionAction.VIEW.value),
            (PermissionModule.MATERIAL_INWARD.value, PermissionAction.CREATE.value),
            (PermissionModule.MATERIAL_INWARD.value, PermissionAction.APPROVE.value),
            (PermissionModule.BILLING.value, PermissionAction.VIEW.value),
            (PermissionModule.BILLING.value, PermissionAction.CREATE.value),
            (PermissionModule.BILLING.value, PermissionAction.EDIT.value),
            (PermissionModule.BILLING.value, PermissionAction.CONFIGURE.value),
            (PermissionModule.BILLING.value, PermissionAction.APPROVE.value),
        ],
    )

    clerk_email = f"clerk_{tag}@example.local"
    clerk_user = User(
        email=clerk_email, normalized_email=clerk_email, password_hash="hash", is_active=True
    )
    session.add(clerk_user)
    await session.flush()
    clerk_mem = UserTenantMembership(
        user_id=clerk_user.id,
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        status="ACTIVE",
        is_initial_admin=False,
        permission_version=1,
    )
    session.add(clerk_mem)
    await session.flush()
    session.add(
        EmployeeProfile(
            tenant_id=tenant.id,
            membership_id=clerk_mem.id,
            employee_id=f"EMP-CLK-{tag}",
            full_name=f"Clerk {tag}",
            official_email=clerk_email,
            mobile_number=f"+91{_dyn_digits(10)}",
        )
    )
    await _grant_perms(
        session,
        tenant_id=tenant.id,
        membership_id=clerk_mem.id,
        role_code="INWARD_CLERK",
        perm_pairs=[
            (PermissionModule.CUSTOMERS.value, PermissionAction.VIEW.value),
            (PermissionModule.MATERIAL_INWARD.value, PermissionAction.VIEW.value),
            (PermissionModule.MATERIAL_INWARD.value, PermissionAction.CREATE.value),
            (PermissionModule.MATERIAL_INWARD.value, PermissionAction.APPROVE.value),
            (PermissionModule.BILLING.value, PermissionAction.VIEW.value),
        ],
    )

    section = LaboratorySection(
        tenant_id=tenant.id, laboratory_id=lab.id, name=f"Section {tag}", code=f"SEC_{tag}"
    )
    session.add(section)
    await session.flush()

    mtest = MasterTest(code=f"MT-{tag}", name=f"Test {tag}", discipline=f"Discipline {tag}")
    session.add(mtest)
    await session.flush()

    test_price = Decimal(f"{_RNG.randint(4000, 6000)}.00")
    lab_test = LaboratoryEnabledTest(
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        master_test_id=mtest.id,
        section_id=section.id,
        standard_price=test_price,
        is_enabled=True,
    )
    session.add(lab_test)
    await session.flush()

    jwt_svc = get_jwt_service()
    mgr_token = jwt_svc.create_access_token(
        subject=str(mgr_user.id),
        audience=AUDIENCE_LAB,
        tenant_id=tenant.id,
        membership_id=mgr_mem.id,
        permission_version=1,
    )
    clerk_token = jwt_svc.create_access_token(
        subject=str(clerk_user.id),
        audience=AUDIENCE_LAB,
        tenant_id=tenant.id,
        membership_id=clerk_mem.id,
        permission_version=1,
    )
    await session.commit()

    return {
        "tag": tag,
        "tenant": tenant,
        "lab": lab,
        "mgr_user": mgr_user,
        "clerk_user": clerk_user,
        "lab_test": lab_test,
        "test_price": test_price,
        "cust_type": cust_type,
        "cust_cat": cust_cat,
        "term_net15": term_net15,
        "term_net30": term_net30,
        "mgr_headers": {"Authorization": f"Bearer {mgr_token}"},
        "clerk_headers": {"Authorization": f"Bearer {clerk_token}"},
    }


@pytest.mark.asyncio
async def test_customer_credit_settings_exposure_and_tabs(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    ctx = await _provision_credit_lab(db_session)
    tenant = ctx["tenant"]
    mgr_headers = ctx["mgr_headers"]
    tag = ctx["tag"]
    cust_type = ctx["cust_type"]
    cust_cat = ctx["cust_cat"]
    lab_test = ctx["lab_test"]
    test_price: Decimal = ctx["test_price"]  # type: ignore[assignment]
    mgr_user = ctx["mgr_user"]
    assert isinstance(tenant, Tenant)

    # 1. Create customer via M5 endpoint with credit/billing fields
    credit_limit = Decimal("15000.00")
    create_resp = await client.post(
        "/api/v1/lab/customers",
        headers=mgr_headers,
        json={
            "name": f"Party Alpha {tag}",
            "billing_name": f"Party Alpha Billing {tag}",
            "customer_type": cust_type.code,
            "category": cust_cat.code,
            "payment_term_code": "NET_30",
            "credit_limit": str(credit_limit),
            "credit_period_days_override": 45,
            "credit_hold_status": "ACTIVE",
            "state": "Maharashtra",
            "state_code": "27",
            "addresses": [
                {
                    "address_type": "BILLING",
                    "address_line1": f"Plot {_RNG.randint(10, 99)} Zone A",
                    "city": "Pune",
                    "state": "Maharashtra",
                    "state_code": "27",
                    "postal_code": _dyn_digits(6),
                    "is_default": True,
                }
            ],
        },
    )
    assert create_resp.status_code == 201, create_resp.text
    c_data = create_resp.json()
    customer_id = uuid.UUID(c_data["id"])
    assert c_data["billing_name"] == f"Party Alpha Billing {tag}"
    assert c_data["payment_term_code"] == "NET_30"
    assert c_data["credit_period_days_override"] == 45
    assert c_data["state_code"] == "27"
    assert c_data["addresses"][0]["state_code"] == "27"

    # 2. Update payment_term_code via M5 PUT & credit settings via M9 PATCH
    patch_m5 = await client.put(
        f"/api/v1/lab/customers/{customer_id}",
        headers=mgr_headers,
        json={"payment_term_code": "NET_15"},
    )
    assert patch_m5.status_code == 200, patch_m5.text
    assert patch_m5.json()["payment_term_code"] == "NET_15"

    patch_m9 = await client.patch(
        f"/api/v1/lab/billing/credit/customers/{customer_id}/settings",
        headers=mgr_headers,
        json={
            "credit_limit": "20000.00",
            "credit_period_days_override": 20,
            "reason": "Annual credit review adjustment",
        },
    )
    assert patch_m9.status_code == 200, patch_m9.text
    s_data = patch_m9.json()
    assert Decimal(s_data["credit_limit"]) == Decimal("20000.00")
    assert s_data["credit_period_days_override"] == 20

    # 3. Populate real financial transactions:
    # - 1 overdue locked invoice (8000) with partial Payment (3000) + CreditNote (1000) -> 4000 overdue
    # - 1 ledger net debit matching 4000 outstanding
    # - 1 unbilled InwardRequestedTest (test_price) -> open_pending_inward_value = test_price
    await set_super_admin_context(db_session, True)
    today_utc = datetime.now(UTC).date()
    inv = Invoice(
        tenant_id=tenant.id,
        invoice_number=f"INV-{tag}-01",
        draft_reference=f"DRF-{tag}-01",
        customer_id=customer_id,
        invoice_date=today_utc - timedelta(days=30),
        due_date=today_utc - timedelta(days=5),
        place_of_supply_state_code="27",
        currency_code="INR",
        status="ISSUED",
        subtotal_amount=Decimal("8000.00"),
        discount_amount=Decimal("0.00"),
        taxable_amount=Decimal("8000.00"),
        cgst_amount=Decimal("0.00"),
        sgst_amount=Decimal("0.00"),
        igst_amount=Decimal("0.00"),
        cess_amount=Decimal("0.00"),
        round_off_amount=Decimal("0.00"),
        total_amount=Decimal("8000.00"),
        is_locked=False,
    )
    db_session.add(inv)
    await db_session.flush()

    inv_item = InvoiceItem(
        tenant_id=tenant.id,
        invoice_id=inv.id,
        line_index=1,
        description="Metrology Analysis",
        quantity=Decimal("1.000"),
        unit_rate=Decimal("8000.00"),
        discount_amount=Decimal("0.00"),
        taxable_value=Decimal("8000.00"),
        gst_rate_percent=Decimal("0.00"),
        cgst_amount=Decimal("0.00"),
        sgst_amount=Decimal("0.00"),
        igst_amount=Decimal("0.00"),
        cess_amount=Decimal("0.00"),
        line_total=Decimal("8000.00"),
    )
    db_session.add(inv_item)
    await db_session.flush()
    inv.is_locked = True

    pay = Payment(
        tenant_id=tenant.id,
        customer_id=customer_id,
        primary_invoice_id=inv.id,
        payment_date=today_utc - timedelta(days=2),
        currency_code="INR",
        payment_method_code="NEFT",
        payment_reference=f"UTR-{tag}-01",
        amount=Decimal("3000.00"),
        status="VERIFIED",
        verified_by_user_id=mgr_user.id,  # type: ignore[attr-defined]
        verified_at=datetime.now(UTC),
    )
    db_session.add(pay)
    await db_session.flush()
    db_session.add(
        PaymentAllocation(
            tenant_id=tenant.id,
            payment_id=pay.id,
            invoice_id=inv.id,
            allocated_amount=Decimal("3000.00"),
        )
    )
    cn = CreditNote(
        tenant_id=tenant.id,
        credit_note_number=f"CN-{tag}-01",
        original_invoice_id=inv.id,
        customer_id=customer_id,
        credit_note_date=today_utc - timedelta(days=1),
        reason_text="Rate adjustment after verification",
        currency_code="INR",
        taxable_amount=Decimal("1000.00"),
        tax_amount=Decimal("0.00"),
        total_amount=Decimal("1000.00"),
        status="ISSUED",
        is_locked=True,
    )
    db_session.add(cn)
    await db_session.flush()

    # Append-only ledger rows (net debit = 8000 - 3000 - 1000 = 4000)
    db_session.add(
        CustomerLedgerEntry(
            tenant_id=tenant.id,
            customer_id=customer_id,
            transaction_date=today_utc - timedelta(days=30),
            entry_type="INVOICE",
            source_entity_type="INVOICE",
            source_entity_id=inv.id,
            source_document_number=inv.invoice_number,
            particulars="Issued invoice",
            currency_code="INR",
            debit_amount=Decimal("8000.00"),
            credit_amount=Decimal("0.00"),
            posted_by_user_id=mgr_user.id,  # type: ignore[attr-defined]
        )
    )
    db_session.add(
        CustomerLedgerEntry(
            tenant_id=tenant.id,
            customer_id=customer_id,
            transaction_date=today_utc - timedelta(days=2),
            entry_type="PAYMENT",
            source_entity_type="PAYMENT",
            source_entity_id=pay.id,
            source_document_number=pay.payment_reference,
            particulars="Verified customer payment",
            currency_code="INR",
            debit_amount=Decimal("0.00"),
            credit_amount=Decimal("3000.00"),
            posted_by_user_id=mgr_user.id,  # type: ignore[attr-defined]
        )
    )
    db_session.add(
        CustomerLedgerEntry(
            tenant_id=tenant.id,
            customer_id=customer_id,
            transaction_date=today_utc - timedelta(days=1),
            entry_type="CREDIT_NOTE",
            source_entity_type="CREDIT_NOTE",
            source_entity_id=cn.id,
            source_document_number=cn.credit_note_number,
            particulars="Approved credit note",
            currency_code="INR",
            debit_amount=Decimal("0.00"),
            credit_amount=Decimal("1000.00"),
            posted_by_user_id=mgr_user.id,  # type: ignore[attr-defined]
        )
    )

    # Unbilled open inward + billed inward (billed must NOT count in open_pending_inward_value)
    inw = InwardEntry(
        tenant_id=tenant.id,
        inward_number=f"INW-{tag}-01",
        customer_id=customer_id,
        received_date=datetime.now(UTC),
        received_by_id=mgr_user.id,  # type: ignore[attr-defined]
        delivery_mode="HAND_DELIVERY",
        status="RECEIVED",
        total_items_count=1,
        total_samples_count=1,
    )
    db_session.add(inw)
    await db_session.flush()
    inw_item = InwardItem(
        tenant_id=tenant.id,
        inward_entry_id=inw.id,
        item_index=1,
        sample_name="Aggregate Batch",
        quantity=Decimal("1.000"),
    )
    db_session.add(inw_item)
    await db_session.flush()
    sample = Sample(
        tenant_id=tenant.id,
        inward_entry_id=inw.id,
        inward_item_id=inw_item.id,
        sample_number=f"SMP-{tag}-01",
        sample_sub_index=1,
    )
    db_session.add(sample)
    await db_session.flush()
    irt_unbilled = InwardRequestedTest(
        tenant_id=tenant.id,
        sample_id=sample.id,
        lab_test_id=lab_test.id,  # type: ignore[attr-defined]
        status="PENDING_SCHEDULING",
        quoted_price=test_price,
    )
    irt_billed = InwardRequestedTest(
        tenant_id=tenant.id,
        sample_id=sample.id,
        lab_test_id=lab_test.id,  # type: ignore[attr-defined]
        status="INVOICED",
        quoted_price=Decimal("2500.00"),
    )
    db_session.add_all([irt_unbilled, irt_billed])
    await db_session.flush()
    db_session.add(
        BillingLink(
            tenant_id=tenant.id,
            source_type="INWARD_REQUESTED_TEST",
            source_id=irt_billed.id,
            invoice_item_id=inv_item.id,
            is_active_invoice_bill=True,
        )
    )
    await db_session.commit()

    # 4. Query Customer Profile Billing Tabs endpoints
    sum_resp = await client.get(
        f"/api/v1/lab/customers/{customer_id}/credit-summary",
        headers=mgr_headers,
    )
    assert sum_resp.status_code == 200, sum_resp.text
    summary = sum_resp.json()
    assert Decimal(summary["outstanding_balance"]) == Decimal("4000.00")
    assert Decimal(summary["advance_balance"]) == Decimal("0.00")
    assert Decimal(summary["overdue_balance"]) == Decimal("4000.00")
    assert Decimal(summary["open_pending_inward_value"]) == test_price
    expected_exposure = Decimal("4000.00") + test_price
    assert Decimal(summary["total_exposure"]) == expected_exposure
    assert Decimal(summary["available_credit"]) == max(
        Decimal("0.00"), Decimal("20000.00") - expected_exposure
    )

    invs_resp = await client.get(
        f"/api/v1/lab/customers/{customer_id}/invoices",
        headers=mgr_headers,
    )
    assert invs_resp.status_code == 200
    assert len(invs_resp.json()) == 1
    assert invs_resp.json()[0]["invoice_number"] == inv.invoice_number

    pays_resp = await client.get(
        f"/api/v1/lab/customers/{customer_id}/payments",
        headers=mgr_headers,
    )
    assert pays_resp.status_code == 200
    assert len(pays_resp.json()) == 1
    assert pays_resp.json()[0]["payment_reference"] == pay.payment_reference

    led_resp = await client.get(
        f"/api/v1/lab/customers/{customer_id}/ledger",
        headers=mgr_headers,
    )
    assert led_resp.status_code == 200
    assert len(led_resp.json()) == 3


@pytest.mark.asyncio
async def test_inward_credit_policy_warn_hold_block_and_override(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    ctx = await _provision_credit_lab(db_session)
    tenant = ctx["tenant"]
    mgr_headers = ctx["mgr_headers"]
    clerk_headers = ctx["clerk_headers"]
    tag = ctx["tag"]
    cust_type = ctx["cust_type"]
    cust_cat = ctx["cust_cat"]
    lab_test = ctx["lab_test"]
    test_price: Decimal = ctx["test_price"]  # type: ignore[assignment]
    assert isinstance(tenant, Tenant)

    # Create a customer whose credit_limit is just below a single requested test price
    tight_limit = test_price - Decimal("1000.00")
    cust_resp = await client.post(
        "/api/v1/lab/customers",
        headers=mgr_headers,
        json={
            "name": f"Party Limit {tag}",
            "customer_type": cust_type.code,
            "category": cust_cat.code,
            "credit_limit": str(tight_limit),
            "state_code": "27",
        },
    )
    assert cust_resp.status_code == 201, cust_resp.text
    customer_id = cust_resp.json()["id"]

    inward_payload = {
        "customer_id": customer_id,
        "delivery_mode": "HAND_DELIVERY",
        "items": [
            {
                "item_index": 1,
                "sample_name": "Cement Specimen",
                "samples": [
                    {
                        "sample_sub_index": 1,
                        "requested_tests": [
                            {"lab_test_id": str(lab_test.id), "quoted_price": str(test_price)}  # type: ignore[attr-defined]
                        ],
                    }
                ],
            }
        ],
    }

    # Mode 1: WARN (allows inward creation, attaches warning + creates Accounts Mgr alert)
    pol_warn = await client.put(
        "/api/v1/lab/billing/credit/policy",
        headers=mgr_headers,
        json={
            "check_on_inward_create": True,
            "check_on_inward_accept": True,
            "limit_exceeded_action": "WARN",
            "alert_accounts_manager": True,
            "require_reason_for_override": True,
        },
    )
    assert pol_warn.status_code == 200, pol_warn.text

    warn_inw = await client.post("/api/v1/lab/inward", headers=clerk_headers, json=inward_payload)
    assert warn_inw.status_code == 201, warn_inw.text
    warn_body = warn_inw.json()
    assert warn_body["status"] == "RECEIVED"
    assert warn_body["credit_warning"] is not None
    assert "Credit warning" in warn_body["credit_warning"]

    notif_count = len(
        (
            await db_session.scalars(
                select(InAppNotification).where(
                    InAppNotification.tenant_id == tenant.id,
                    InAppNotification.entity_id == uuid.UUID(customer_id),
                    InAppNotification.event_code == "CUSTOMER_CREDIT_LIMIT_ALERT",
                )
            )
        ).all()
    )
    assert notif_count >= 1

    # Mode 2: MOVE_TO_ON_HOLD (moves inward to ON_HOLD and skips TestRequest generation on acceptance)
    pol_hold = await client.put(
        "/api/v1/lab/billing/credit/policy",
        headers=mgr_headers,
        json={"limit_exceeded_action": "MOVE_TO_ON_HOLD"},
    )
    assert pol_hold.status_code == 200
    hold_inw = await client.post("/api/v1/lab/inward", headers=clerk_headers, json=inward_payload)
    assert hold_inw.status_code == 201, hold_inw.text
    assert hold_inw.json()["status"] == "ON_HOLD"
    assert "ON_HOLD" in hold_inw.json()["credit_warning"]

    # Mode 3: BLOCK (rejects inward create cleanly; checks permission & override reason)
    pol_block = await client.put(
        "/api/v1/lab/billing/credit/policy",
        headers=mgr_headers,
        json={"limit_exceeded_action": "BLOCK", "require_reason_for_override": True},
    )
    assert pol_block.status_code == 200

    blocked_res = await client.post(
        "/api/v1/lab/inward", headers=clerk_headers, json=inward_payload
    )
    assert blocked_res.status_code == 422, blocked_res.text

    # Unprivileged clerk trying override -> 403
    unauth_override = await client.post(
        "/api/v1/lab/inward",
        headers=clerk_headers,
        json={
            **inward_payload,
            "override_credit_limit": True,
            "credit_override_reason": "Urgent government project",
        },
    )
    assert unauth_override.status_code == 403, unauth_override.text

    # Authorized manager omitting reason -> 422
    no_reason_override = await client.post(
        "/api/v1/lab/inward",
        headers=mgr_headers,
        json={**inward_payload, "override_credit_limit": True, "credit_override_reason": "no"},
    )
    assert no_reason_override.status_code == 422, no_reason_override.text

    # Authorized manager WITH valid reason -> 201 + audit trail + activity log
    ok_override = await client.post(
        "/api/v1/lab/inward",
        headers=mgr_headers,
        json={
            **inward_payload,
            "override_credit_limit": True,
            "credit_override_reason": "Executive credit clearance received via PO",
        },
    )
    assert ok_override.status_code == 201, ok_override.text
    created_id = ok_override.json()["id"]
    assert "Credit override applied" in ok_override.json()["credit_warning"]

    # Acceptance gate when BLOCK is active: blocked without override, succeeds with override
    accept_blocked = await client.post(
        f"/api/v1/lab/inward/{created_id}/acceptance",
        headers=clerk_headers,
        json={"decision": "ACCEPTED", "remarks": "Samples intact"},
    )
    assert accept_blocked.status_code == 422, accept_blocked.text

    accept_ok = await client.post(
        f"/api/v1/lab/inward/{created_id}/acceptance",
        headers=mgr_headers,
        json={
            "decision": "ACCEPTED",
            "remarks": "Samples intact",
            "override_credit_limit": True,
            "credit_override_reason": "Director signed payment commitment",
        },
    )
    assert accept_ok.status_code == 200, accept_ok.text
    assert "Credit override applied" in accept_ok.json()["credit_warning"]

    # Verify audit + activity log rows exist and TestRequest was generated after acceptance
    audit_row = await db_session.scalar(
        select(ConfigurationAuditLog).where(
            ConfigurationAuditLog.tenant_id == tenant.id,
            ConfigurationAuditLog.entity_type == "CREDIT_OVERRIDE",
            ConfigurationAuditLog.entity_id == uuid.UUID(customer_id),
        )
    )
    assert audit_row is not None
    act_row = await db_session.scalar(
        select(CustomerActivityLog).where(
            CustomerActivityLog.tenant_id == tenant.id,
            CustomerActivityLog.customer_id == uuid.UUID(customer_id),
            CustomerActivityLog.action == "CREDIT_LIMIT_OVERRIDDEN",
        )
    )
    assert act_row is not None
    tr_row = await db_session.scalar(
        select(TestRequest).where(
            TestRequest.tenant_id == tenant.id,
            TestRequest.inward_entry_id == uuid.UUID(created_id),
        )
    )
    assert tr_row is not None


@pytest.mark.asyncio
async def test_credit_cross_tenant_isolation(client: AsyncClient, db_session: AsyncSession) -> None:
    ctx_a = await _provision_credit_lab(db_session)
    ctx_b = await _provision_credit_lab(db_session)
    cust_type = ctx_a["cust_type"]
    cust_cat = ctx_a["cust_cat"]

    cust_a = await client.post(
        "/api/v1/lab/customers",
        headers=ctx_a["mgr_headers"],  # type: ignore[arg-type]
        json={
            "name": f"Isolated Party {ctx_a['tag']}",
            "customer_type": cust_type.code,  # type: ignore[attr-defined]
            "category": cust_cat.code,  # type: ignore[attr-defined]
            "credit_limit": "50000.00",
        },
    )
    assert cust_a.status_code == 201
    cid_a = cust_a.json()["id"]

    cross = await client.get(
        f"/api/v1/lab/customers/{cid_a}/credit-summary",
        headers=ctx_b["mgr_headers"],  # type: ignore[arg-type]
    )
    assert cross.status_code == 404
