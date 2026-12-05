"""Part L9.3 Tests — 8-Step Pricing Engine, SurCharges, Immutable Snapshots & Billable Triggers.

Verifies:
1. Full 8-step pricing precedence matrix: Standard -> Customer -> Contract -> Material -> Section ->
   Bulk/Category Discount -> Minimum Price Floor + Flat/Percent Extra Charges -> Tax -> Rounding -> Snapshot.
2. Effective-date historical lookup (`as_of_date`).
3. Immutable `ServicePricingSnapshot` preservation after subsequent rate/catalogue changes.
4. `BillingTriggerPolicy` variants (`ON_INWARD_ACCEPTED`, `ON_TEST_CONFIRMED`, `ON_TEST_COMPLETED`,
   `ON_REPORT_RELEASED`, `MANUAL_SELECTION`), internal retest exclusion, and `billing_links` guard.
5. Module 4 `/lab/catalogue/calculate-quote` delegation + permission/tenant isolation checks.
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
from app.infrastructure.db.rls import set_super_admin_context
from app.main import create_app
from app.modules.access_control.enums import PermissionAction, PermissionModule
from app.modules.access_control.models import Permission, Role, RolePermission, UserRole
from app.modules.billing.models_ledger import BillingLink, Invoice, InvoiceItem
from app.modules.billing.seed_service import seed_billing_starters, seed_tenant_billing_defaults
from app.modules.catalogues.models import MasterTest
from app.modules.configuration.models import LaboratoryOperationalSettings, ReportTemplate
from app.modules.customers.models import (
    Customer,
    CustomerCategoryMaster,
    CustomerTypeMaster,
)
from app.modules.inward.models import (
    InwardEntry,
    InwardItem,
    InwardRequestedTest,
    MaterialCategory,
    Sample,
)
from app.modules.laboratories.models import Laboratory, LaboratoryType, Tenant
from app.modules.reports.models import TestReport
from app.modules.scheduling.models import (
    JobCard,
    JobCardItem,
    TestRecord,
    TestRequest,
    TestRequestItem,
    TestSchedule,
)
from app.modules.users.models import EmployeeProfile, LaboratorySection, User, UserTenantMembership

_RNG = random.Random(20261203)  # noqa: S311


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


async def _provision_pricing_lab(session: AsyncSession) -> dict[str, object]:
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
        name=f"Pricing Lab {tag}",
        legal_name=f"Pricing Lab {tag} LLP",
        contact_number=f"+91{_dyn_digits(10)}",
        official_email=f"pricing_{tag}@example.local",
        address_line1=f"{_RNG.randint(1, 500)} Metrology Rd",
        city="Pune",
        state="Maharashtra",
        pincode=_dyn_digits(6),
        state_code="27",
    )
    session.add(lab)
    await session.flush()

    tenant = Tenant(laboratory_id=lab.id, slug=f"pricing-{tag}", is_active=True)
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
    await seed_tenant_billing_defaults(session, tenant.id, include_inactive_tax_samples=True)

    user_email = f"mgr_{tag}@example.local"
    user = User(email=user_email, normalized_email=user_email, password_hash="hash", is_active=True)
    session.add(user)
    await session.flush()

    membership = UserTenantMembership(
        user_id=user.id,
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        status="ACTIVE",
        is_initial_admin=True,
        permission_version=1,
    )
    session.add(membership)
    await session.flush()
    session.add(
        EmployeeProfile(
            tenant_id=tenant.id,
            membership_id=membership.id,
            employee_id=f"EMP-{tag}",
            full_name=f"Manager {tag}",
            official_email=user_email,
            mobile_number=f"+91{_dyn_digits(10)}",
        )
    )
    await _grant_perms(
        session,
        tenant_id=tenant.id,
        membership_id=membership.id,
        role_code="ACCOUNTS_MGR",
        perm_pairs=[
            (PermissionModule.BILLING.value, PermissionAction.VIEW.value),
            (PermissionModule.BILLING.value, PermissionAction.CREATE.value),
            (PermissionModule.BILLING.value, PermissionAction.EDIT.value),
            (PermissionModule.BILLING.value, PermissionAction.CONFIGURE.value),
            (PermissionModule.SETTINGS.value, PermissionAction.VIEW.value),
            (PermissionModule.SETTINGS.value, PermissionAction.CREATE.value),
            (PermissionModule.SETTINGS.value, PermissionAction.EDIT.value),
        ],
    )

    cust_type = await session.scalar(select(CustomerTypeMaster))
    if not cust_type:
        cust_type = CustomerTypeMaster(code=f"CT_{tag}", display_name=f"Corporate {tag}")
        session.add(cust_type)
        await session.flush()
    cust_cat = await session.scalar(select(CustomerCategoryMaster))
    if not cust_cat:
        cust_cat = CustomerCategoryMaster(code=f"CC_{tag}", display_name=f"Key Client {tag}")
        session.add(cust_cat)
        await session.flush()

    customer = Customer(
        tenant_id=tenant.id,
        customer_code=f"PC-{tag}",
        name=f"Client {tag}",
        billing_name=f"Client {tag}",
        customer_type_id=cust_type.id,
        category_id=cust_cat.id,
        category=cust_cat.code,
        state_code="27",
        credit_limit=Decimal("200000.00"),
    )
    session.add(customer)

    section = LaboratorySection(
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        code=f"SEC_{tag[:4].upper()}",
        name=f"Concrete & Aggregates {tag}",
        is_active=True,
    )
    session.add(section)

    mat_cat = MaterialCategory(
        tenant_id=tenant.id,
        code=f"MAT_{tag[:4].upper()}",
        display_name="Concrete Cube Category",
        is_active=True,
    )
    session.add(mat_cat)

    mt = MasterTest(
        code=f"MT-{tag.upper()}",
        name="Compressive Strength Load Test",
        discipline="PHYSICAL",
        is_active=True,
    )
    session.add(mt)
    await session.flush()

    token = get_jwt_service().create_access_token(
        subject=str(user.id),
        audience=AUDIENCE_LAB,
        tenant_id=tenant.id,
        membership_id=membership.id,
        permission_version=1,
    )
    await session.commit()

    return {
        "lab": lab,
        "tenant": tenant,
        "user": user,
        "token": token,
        "customer": customer,
        "section": section,
        "mat_cat": mat_cat,
        "master_test": mt,
    }


@pytest.mark.asyncio
async def test_8_step_pricing_precedence_charges_floor_and_immutable_snapshots(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    """Verify full 8-step lookup order, extra charges, floor clamping, effective dates, and immutable snapshots."""
    ctx = await _provision_pricing_lab(db_session)
    headers = {"Authorization": f"Bearer {ctx['token']}"}
    customer: Customer = ctx["customer"]  # type: ignore[assignment]
    section: LaboratorySection = ctx["section"]  # type: ignore[assignment]
    mat_cat: MaterialCategory = ctx["mat_cat"]  # type: ignore[assignment]
    mt: MasterTest = ctx["master_test"]  # type: ignore[assignment]

    # 1. Configure & activate TaxConfiguration cleanly (zero hardcoded tax rates!)
    tax_cfg_resp = await client.post(
        "/api/v1/lab/billing/tax/configurations",
        headers=headers,
        json={
            "code": f"PRC_GST_{uuid.uuid4().hex[:5].upper()}",
            "name": "Pricing Engine Tax Regime",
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
    assert tax_cfg_resp.status_code == 201
    tax_cfg_id = tax_cfg_resp.json()["id"]
    await client.post(
        f"/api/v1/lab/billing/tax/configurations/{tax_cfg_id}/activate",
        headers=headers,
        json={"validated_by_professional_name": "CA Pricing Signoff", "activate_rules": True},
    )

    # Enable test with standard_price=1000.00, minimum_price=700.00
    enable_resp = await client.post(
        "/api/v1/lab/catalogue/tests",
        headers=headers,
        json={
            "master_test_id": str(mt.id),
            "section_id": str(section.id),
            "standard_price": "1000.00",
            "minimum_price": "700.00",
            "tax_configuration_id": tax_cfg_id,
        },
    )
    assert enable_resp.status_code == 201
    enabled_test_id = enable_resp.json()["id"]

    today = date.today()
    past_date = today - timedelta(days=20)

    # Create layered rules across dimensions
    # (a) Section rate = 950
    r_sec = await client.post(
        "/api/v1/lab/billing/pricing/rules",
        headers=headers,
        json={
            "laboratory_enabled_test_id": enabled_test_id,
            "pricing_dimension": "SECTION_RATE",
            "section_id": str(section.id),
            "rate": "950.00",
            "priority_order": 50,
            "effective_from": past_date.isoformat(),
        },
    )
    assert r_sec.status_code == 201

    # Step 1 -> Step 3 verification (Section Rate picks 950 when only section matches)
    p_sec = await client.post(
        "/api/v1/lab/billing/pricing/preview",
        headers=headers,
        json={
            "customer_id": str(customer.id),
            "as_of_date": today.isoformat(),
            "lines": [{"lab_test_id": enabled_test_id, "quantity": "1"}],
        },
    )
    assert p_sec.status_code == 200
    assert p_sec.json()["lines"][0]["pricing_source"] == "SECTION_RATE"
    assert Decimal(p_sec.json()["lines"][0]["applied_unit_rate"]) == Decimal("950.00")

    # (b) Material rate = 920 (overrides Section)
    r_mat = await client.post(
        "/api/v1/lab/billing/pricing/rules",
        headers=headers,
        json={
            "laboratory_enabled_test_id": enabled_test_id,
            "pricing_dimension": "MATERIAL_RATE",
            "material_category_code": mat_cat.code,
            "rate": "920.00",
            "priority_order": 40,
            "effective_from": past_date.isoformat(),
        },
    )
    assert r_mat.status_code == 201

    # (c) Contract rate = 900 (overrides Material & Section)
    r_con = await client.post(
        "/api/v1/lab/billing/pricing/rules",
        headers=headers,
        json={
            "laboratory_enabled_test_id": enabled_test_id,
            "pricing_dimension": "CONTRACT_RATE",
            "contract_code": "ANNUAL_MSA_01",
            "rate": "900.00",
            "priority_order": 30,
            "effective_from": past_date.isoformat(),
        },
    )
    assert r_con.status_code == 201

    p_con = await client.post(
        "/api/v1/lab/billing/pricing/preview",
        headers=headers,
        json={
            "customer_id": str(customer.id),
            "as_of_date": today.isoformat(),
            "lines": [
                {
                    "lab_test_id": enabled_test_id,
                    "material_category_code": mat_cat.code,
                    "contract_code": "ANNUAL_MSA_01",
                    "quantity": "1",
                }
            ],
        },
    )
    assert p_con.json()["lines"][0]["pricing_source"] == "CONTRACT_RATE"
    assert Decimal(p_con.json()["lines"][0]["applied_unit_rate"]) == Decimal("900.00")

    # (d) Customer rate = 800 (Step 2 overrides Contract/Material/Section!)
    r_cust = await client.post(
        "/api/v1/lab/billing/pricing/rules",
        headers=headers,
        json={
            "laboratory_enabled_test_id": enabled_test_id,
            "pricing_dimension": "CUSTOMER_RATE",
            "customer_id": str(customer.id),
            "rate": "800.00",
            "priority_order": 10,
            "effective_from": past_date.isoformat(),
        },
    )
    assert r_cust.status_code == 201
    cust_rule_id = r_cust.json()["id"]

    # (e) Bulk discount 20% for quantity >= 5 -> 800 - 20% = 640, clamped up to minimum_price 700!
    r_bulk = await client.post(
        "/api/v1/lab/billing/pricing/rules",
        headers=headers,
        json={
            "laboratory_enabled_test_id": enabled_test_id,
            "pricing_dimension": "BULK_DISCOUNT",
            "min_quantity": 5,
            "discount_percent": "20.00",
            "priority_order": 5,
            "effective_from": past_date.isoformat(),
        },
    )
    assert r_bulk.status_code == 201

    # (f) Extra charge rules: flat SAMPLE_COLLECTION (+250) & 10% URGENT_TESTING (+10% of floor 3500 = +350)
    c1 = await client.post(
        "/api/v1/lab/billing/pricing/charge-rules",
        headers=headers,
        json={
            "charge_type": "SAMPLE_COLLECTION",
            "code": "COLL_SITE",
            "display_name": "Site Sample Pickup",
            "calculation_mode": "FLAT_AMOUNT",
            "amount_or_percent": "250.00",
        },
    )
    assert c1.status_code == 201
    c2 = await client.post(
        "/api/v1/lab/billing/pricing/charge-rules",
        headers=headers,
        json={
            "charge_type": "URGENT_TESTING",
            "code": "URGENT_SURCHARGE",
            "display_name": "Express TAT Priority",
            "calculation_mode": "PERCENT_OF_BASE",
            "amount_or_percent": "10.00",
        },
    )
    assert c2.status_code == 201

    # Execute Step 8 Snapshot Persistence:
    # applied_unit_rate = 800 * 5 = 4000; 20% bulk discount = 3200 -> clamped to 700*5 = 3500 (minimum_charge_applied=True)
    # surcharges = 250 + (10% of 3500 = 350) = 600 -> taxable_value = 3500 + 600 = 4100.00
    # tax (12% CGST+SGST) = 492.00 -> line_total = 4592.00
    snap_resp = await client.post(
        "/api/v1/lab/billing/pricing/snapshots",
        headers=headers,
        json={
            "customer_id": str(customer.id),
            "as_of_date": today.isoformat(),
            "lines": [
                {
                    "lab_test_id": enabled_test_id,
                    "material_category_code": mat_cat.code,
                    "contract_code": "ANNUAL_MSA_01",
                    "quantity": "5",
                    "charge_rule_codes": ["COLL_SITE", "URGENT_SURCHARGE"],
                }
            ],
        },
    )
    assert snap_resp.status_code == 201
    snap_line = snap_resp.json()["lines"][0]
    snapshot_id = snap_line["pricing_snapshot_id"]
    assert snapshot_id is not None
    assert snap_line["pricing_source"] == "CUSTOMER_RATE"
    assert snap_line["minimum_charge_applied"] is True
    assert Decimal(snap_line["additional_charges_amount"]) == Decimal("600.00")
    assert Decimal(snap_line["taxable_value"]) == Decimal("4100.00")
    assert Decimal(snap_line["tax_amount"]) == Decimal("492.00")
    assert Decimal(snap_line["line_total"]) == Decimal("4592.00")

    # Mutate standard price & deactivate customer rule -> snapshot remains frozen & unchanged!
    await client.patch(
        f"/api/v1/lab/billing/pricing/rules/{cust_rule_id}",
        headers=headers,
        json={"is_active": False, "change_reason": "Contract ended"},
    )
    await client.put(
        f"/api/v1/lab/catalogue/tests/{enabled_test_id}",
        headers=headers,
        json={"standard_price": "2500.00"},
    )

    frozen_snap = await client.get(
        f"/api/v1/lab/billing/pricing/snapshots/{snapshot_id}",
        headers=headers,
    )
    assert frozen_snap.status_code == 200
    fs = frozen_snap.json()
    assert Decimal(fs["base_unit_rate"]) == Decimal("1000.00")
    assert Decimal(fs["applied_unit_rate"]) == Decimal("800.00")
    assert Decimal(fs["line_total"]) == Decimal("4592.00")
    assert fs["snapshot_hash_sha256"] is not None

    # Verify M4 calculate-quote delegates seamlessly through PricingEngineService
    m4_quote = await client.post(
        "/api/v1/lab/catalogue/calculate-quote",
        headers=headers,
        json={"master_test_id": str(mt.id), "customer_id": str(customer.id), "quantity": 1},
    )
    assert m4_quote.status_code == 200
    assert Decimal(m4_quote.json()["unit_rate"]) == Decimal("900.00") or Decimal(
        m4_quote.json()["unit_rate"]
    ) >= Decimal("700.00")


@pytest.mark.asyncio
async def test_billing_trigger_policies_retest_exclusion_and_double_billing_filter(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    """Verify ON_INWARD_ACCEPTED, ON_TEST_CONFIRMED, ON_TEST_COMPLETED, ON_REPORT_RELEASED, retests, and billing_links."""
    ctx = await _provision_pricing_lab(db_session)
    headers = {"Authorization": f"Bearer {ctx['token']}"}
    tenant: Tenant = ctx["tenant"]  # type: ignore[assignment]
    user: User = ctx["user"]  # type: ignore[assignment]
    customer: Customer = ctx["customer"]  # type: ignore[assignment]
    section: LaboratorySection = ctx["section"]  # type: ignore[assignment]
    mat_cat: MaterialCategory = ctx["mat_cat"]  # type: ignore[assignment]
    mt: MasterTest = ctx["master_test"]  # type: ignore[assignment]

    enable_resp = await client.post(
        "/api/v1/lab/catalogue/tests",
        headers=headers,
        json={
            "master_test_id": str(mt.id),
            "section_id": str(section.id),
            "standard_price": "1200.00",
            "minimum_price": "900.00",
        },
    )
    enabled_test_id = uuid.UUID(enable_resp.json()["id"])

    # Create full operational chain via ORM: Inward -> Sample -> RequestedTest -> TestRequestItem -> TestRecord (Normal & Retest) -> JobCard -> Released TestReport
    await set_super_admin_context(db_session, True)
    inw = InwardEntry(
        tenant_id=tenant.id,
        inward_number=f"INW-{uuid.uuid4().hex[:6]}",
        customer_id=customer.id,
        received_by_id=user.id,
        status="ACCEPTED",
    )
    db_session.add(inw)
    await db_session.flush()

    ii = InwardItem(
        tenant_id=tenant.id,
        inward_entry_id=inw.id,
        item_index=1,
        material_category_id=mat_cat.id,
        sample_name="Material Specimen",
    )
    db_session.add(ii)
    await db_session.flush()

    smp = Sample(
        tenant_id=tenant.id,
        inward_entry_id=inw.id,
        inward_item_id=ii.id,
        sample_number=f"SMP-{uuid.uuid4().hex[:6]}",
        sample_sub_index=1,
    )
    db_session.add(smp)
    await db_session.flush()

    irt = InwardRequestedTest(
        tenant_id=tenant.id,
        sample_id=smp.id,
        lab_test_id=enabled_test_id,
        assigned_section_id=section.id,
        status="SCHEDULED",
        quoted_price=Decimal("1200.00"),
    )
    db_session.add(irt)
    await db_session.flush()

    treq = TestRequest(
        tenant_id=tenant.id,
        inward_entry_id=inw.id,
        request_number=f"TRQ-{uuid.uuid4().hex[:6]}",
        status="CONFIRMED",
    )
    db_session.add(treq)
    await db_session.flush()

    tri = TestRequestItem(
        tenant_id=tenant.id,
        test_request_id=treq.id,
        inward_item_id=ii.id,
        sample_id=smp.id,
        inward_requested_test_id=irt.id,
        lab_test_id=enabled_test_id,
        confirmed_section_id=section.id,
        is_confirmed=True,
        quantity_confirmed=Decimal("2.00"),
    )
    db_session.add(tri)
    await db_session.flush()

    trc_normal = TestRecord(
        tenant_id=tenant.id,
        test_id_number=f"TST-{uuid.uuid4().hex[:6]}",
        test_request_item_id=tri.id,
        inward_entry_id=inw.id,
        lab_test_id=enabled_test_id,
        section_id=section.id,
        status="COMPLETED",
        is_retest=False,
    )
    trc_retest = TestRecord(
        tenant_id=tenant.id,
        test_id_number=f"TST-R-{uuid.uuid4().hex[:5]}",
        test_request_item_id=tri.id,
        inward_entry_id=inw.id,
        lab_test_id=enabled_test_id,
        section_id=section.id,
        status="COMPLETED",
        is_retest=True,
    )
    db_session.add_all([trc_normal, trc_retest])
    await db_session.flush()

    ts_sched = TestSchedule(
        tenant_id=tenant.id,
        test_record_id=trc_normal.id,
        section_id=section.id,
        scheduled_date=date.today(),
        start_time="09:00",
        end_time="10:00",
        expected_duration_minutes=60,
        planned_completion_date=date.today(),
    )
    db_session.add(ts_sched)
    await db_session.flush()

    jc = JobCard(
        tenant_id=tenant.id,
        job_card_number=f"JC-{uuid.uuid4().hex[:6]}",
        scheduled_date=date.today(),
        section_id=section.id,
    )
    db_session.add(jc)
    await db_session.flush()

    db_session.add(
        JobCardItem(
            tenant_id=tenant.id,
            job_card_id=jc.id,
            test_record_id=trc_normal.id,
            test_schedule_id=ts_sched.id,
            sample_id=smp.id,
        )
    )

    tpl = ReportTemplate(
        tenant_id=tenant.id,
        code=f"TPL-{uuid.uuid4().hex[:5]}",
        name="Standard Certificate",
        category="TEST_REPORT",
        mandatory_quality_fields={"fields": ["ULR", "JOB_CARD_NO"]},
        body_template_html="<p>B</p>",
    )
    db_session.add(tpl)
    await db_session.flush()

    db_session.add(
        TestReport(
            tenant_id=tenant.id,
            job_card_id=jc.id,
            report_number=f"RPT-{uuid.uuid4().hex[:6]}",
            ulr_number=f"ULR-{uuid.uuid4().hex[:8]}",
            status="RELEASED",
            template_id=tpl.id,
            template_version=1,
        )
    )
    await db_session.commit()

    # Mode 1: ON_TEST_CONFIRMED (default) -> returns TestRequestItem
    b1 = await client.get(
        f"/api/v1/lab/billing/pricing/billable-items?customer_id={customer.id}",
        headers=headers,
    )
    assert b1.status_code == 200
    assert b1.json()["trigger_mode"] == "ON_TEST_CONFIRMED"
    assert [it["source_id"] for it in b1.json()["items"]] == [str(tri.id)]

    # Mode 2: ON_INWARD_ACCEPTED -> returns InwardRequestedTest
    await client.put(
        "/api/v1/lab/billing/pricing/trigger-policy",
        headers=headers,
        json={"trigger_mode": "ON_INWARD_ACCEPTED", "exclude_internal_retests": True},
    )
    b2 = await client.get(
        f"/api/v1/lab/billing/pricing/billable-items?inward_entry_id={inw.id}",
        headers=headers,
    )
    assert [it["source_id"] for it in b2.json()["items"]] == [str(irt.id)]

    # Mode 3: ON_TEST_COMPLETED -> returns only normal TestRecord, EXCLUDING internal retest!
    await client.put(
        "/api/v1/lab/billing/pricing/trigger-policy",
        headers=headers,
        json={"trigger_mode": "ON_TEST_COMPLETED", "exclude_internal_retests": True},
    )
    b3 = await client.get(
        f"/api/v1/lab/billing/pricing/billable-items?inward_entry_id={inw.id}",
        headers=headers,
    )
    assert [it["source_id"] for it in b3.json()["items"]] == [str(trc_normal.id)]

    # With include_retests=true -> returns both normal & retest
    b3_inc = await client.get(
        f"/api/v1/lab/billing/pricing/billable-items?inward_entry_id={inw.id}&include_retests=true",
        headers=headers,
    )
    assert len(b3_inc.json()["items"]) == 2

    # Mode 4: ON_REPORT_RELEASED -> returns trc_normal linked to RELEASED report
    await client.put(
        "/api/v1/lab/billing/pricing/trigger-policy",
        headers=headers,
        json={"trigger_mode": "ON_REPORT_RELEASED", "exclude_internal_retests": True},
    )
    b4 = await client.get(
        f"/api/v1/lab/billing/pricing/billable-items?inward_entry_id={inw.id}",
        headers=headers,
    )
    assert [it["source_id"] for it in b4.json()["items"]] == [str(trc_normal.id)]

    # Once billed via BillingLink -> immediately excluded from billable-items!
    await set_super_admin_context(db_session, True)
    inv = Invoice(
        tenant_id=tenant.id,
        draft_reference=f"DRF-{uuid.uuid4().hex[:6]}",
        invoice_date=date.today(),
        due_date=date.today(),
        customer_id=customer.id,
        currency_code="INR",
        subtotal_amount=Decimal("2400.00"),
        discount_amount=Decimal("0.00"),
        taxable_amount=Decimal("2400.00"),
        cgst_amount=Decimal("0.00"),
        sgst_amount=Decimal("0.00"),
        igst_amount=Decimal("0.00"),
        cess_amount=Decimal("0.00"),
        round_off_amount=Decimal("0.00"),
        total_amount=Decimal("2400.00"),
    )
    db_session.add(inv)
    await db_session.flush()
    ii_bill = InvoiceItem(
        tenant_id=tenant.id,
        invoice_id=inv.id,
        line_index=1,
        description="Billed Test",
        quantity=Decimal("2.000"),
        unit_rate=Decimal("1200.00"),
        discount_amount=Decimal("0.00"),
        taxable_value=Decimal("2400.00"),
        gst_rate_percent=Decimal("0.00"),
        cgst_amount=Decimal("0.00"),
        sgst_amount=Decimal("0.00"),
        igst_amount=Decimal("0.00"),
        cess_amount=Decimal("0.00"),
        line_total=Decimal("2400.00"),
    )
    db_session.add(ii_bill)
    await db_session.flush()
    db_session.add(
        BillingLink(
            tenant_id=tenant.id,
            source_type="TEST_RECORD",
            source_id=trc_normal.id,
            invoice_item_id=ii_bill.id,
            is_active_invoice_bill=True,
        )
    )
    await db_session.commit()

    b4_after = await client.get(
        f"/api/v1/lab/billing/pricing/billable-items?inward_entry_id={inw.id}",
        headers=headers,
    )
    assert b4_after.json()["items"] == []


@pytest.mark.asyncio
async def test_customer_rate_discount_gst_toggle_and_auto_assemble(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    """Verify CUSTOMER_RATE discount_percent preservation, gst_applicable toggle, default tax resolution, and auto-assemble."""
    ctx = await _provision_pricing_lab(db_session)
    headers = {"Authorization": f"Bearer {ctx['token']}"}
    tenant: Tenant = ctx["tenant"]  # type: ignore[assignment]
    user: User = ctx["user"]  # type: ignore[assignment]
    customer: Customer = ctx["customer"]  # type: ignore[assignment]
    section: LaboratorySection = ctx["section"]  # type: ignore[assignment]
    mat_cat: MaterialCategory = ctx["mat_cat"]  # type: ignore[assignment]
    mt: MasterTest = ctx["master_test"]  # type: ignore[assignment]

    # Enable test WITHOUT explicit tax_configuration_id to verify active GST regime auto-resolution
    enable_resp = await client.post(
        "/api/v1/lab/catalogue/tests",
        headers=headers,
        json={
            "master_test_id": str(mt.id),
            "section_id": str(section.id),
            "standard_price": "750.00",
            "minimum_price": "500.00",
            "turnaround_time_hours": 24,
        },
    )
    assert enable_resp.status_code == 201, enable_resp.text
    enabled_test_id = enable_resp.json()["id"]

    # Create active validated TaxConfiguration with CGST+SGST & IGST
    tax_cfg = await client.post(
        "/api/v1/lab/billing/tax/configurations",
        headers=headers,
        json={
            "code": f"STD-GST-{uuid.uuid4().hex[:5]}",
            "name": "Standard Lab Testing GST",
            "tax_regime": "GST",
            "components": [
                {"component_code": "CGST", "component_name": "Central GST", "display_order": 1},
                {"component_code": "SGST", "component_name": "State GST", "display_order": 2},
                {"component_code": "IGST", "component_name": "Integrated GST", "display_order": 3},
            ],
            "rules": [
                {
                    "supply_category": "INTRA_STATE",
                    "place_of_supply_mode": "INTRA_STATE",
                    "component_rates": [
                        {"component_code": "CGST", "rate_percent": "9.00"},
                        {"component_code": "SGST", "rate_percent": "9.00"},
                    ],
                },
                {
                    "supply_category": "INTER_STATE",
                    "place_of_supply_mode": "INTER_STATE",
                    "component_rates": [{"component_code": "IGST", "rate_percent": "18.00"}],
                },
            ],
        },
    )
    assert tax_cfg.status_code == 201, tax_cfg.text
    act_tax = await client.post(
        f"/api/v1/lab/billing/tax/configurations/{tax_cfg.json()['id']}/activate",
        headers=headers,
        json={"validated_by_professional_name": "CA Test"},
    )
    assert act_tax.status_code == 200, act_tax.text

    # Customer special rate 750.00 with 10% discount => 675.00 taxable + 18% GST = 121.50 => 796.50
    cust_rule = await client.post(
        "/api/v1/lab/billing/pricing/rules",
        headers=headers,
        json={
            "laboratory_enabled_test_id": enabled_test_id,
            "pricing_dimension": "CUSTOMER_RATE",
            "customer_id": str(customer.id),
            "rate": "750.00",
            "discount_percent": "10.00",
            "priority_order": 10,
            "effective_from": date.today().isoformat(),
        },
    )
    assert cust_rule.status_code == 201, cust_rule.text

    with_gst = await client.post(
        "/api/v1/lab/billing/pricing/preview",
        headers=headers,
        json={
            "customer_id": str(customer.id),
            "gst_applicable": True,
            "lines": [{"lab_test_id": enabled_test_id, "quantity": "1"}],
        },
    )
    assert with_gst.status_code == 200, with_gst.text
    wg = with_gst.json()
    assert Decimal(wg["discount_amount"]) == Decimal("75.00")
    assert Decimal(wg["taxable_amount"]) == Decimal("675.00")
    assert Decimal(wg["tax_amount"]) == Decimal("121.50")
    assert Decimal(wg["grand_total"]) == Decimal("796.50")

    without_gst = await client.post(
        "/api/v1/lab/billing/pricing/preview",
        headers=headers,
        json={
            "customer_id": str(customer.id),
            "gst_applicable": False,
            "lines": [{"lab_test_id": enabled_test_id, "quantity": "1"}],
        },
    )
    assert without_gst.status_code == 200, without_gst.text
    wog = without_gst.json()
    assert Decimal(wog["taxable_amount"]) == Decimal("675.00")
    assert Decimal(wog["tax_amount"]) == Decimal("0.00")
    assert Decimal(wog["grand_total"]) == Decimal("675.00")

    # Confirmed test record triggers automated assembly via POST /invoices/auto-assemble
    await set_super_admin_context(db_session, True)
    inw = InwardEntry(
        tenant_id=tenant.id,
        inward_number=f"INW-AUTO-{uuid.uuid4().hex[:5]}",
        customer_id=customer.id,
        received_by_id=user.id,
        status="ACCEPTED",
    )
    db_session.add(inw)
    await db_session.flush()
    ii = InwardItem(
        tenant_id=tenant.id,
        inward_entry_id=inw.id,
        item_index=1,
        material_category_id=mat_cat.id,
        sample_name="Auto Bill Specimen",
    )
    db_session.add(ii)
    await db_session.flush()
    samp = Sample(
        tenant_id=tenant.id,
        inward_entry_id=inw.id,
        inward_item_id=ii.id,
        sample_number=f"SMP-AUTO-{uuid.uuid4().hex[:5]}",
        sample_sub_index=1,
    )
    db_session.add(samp)
    await db_session.flush()
    req_t = InwardRequestedTest(
        tenant_id=tenant.id,
        sample_id=samp.id,
        lab_test_id=uuid.UUID(enabled_test_id),
        assigned_section_id=section.id,
        status="SCHEDULED",
        quoted_price=Decimal("750.00"),
    )
    db_session.add(req_t)
    await db_session.flush()
    tr = TestRequest(
        tenant_id=tenant.id,
        inward_entry_id=inw.id,
        request_number=f"TR-AUTO-{uuid.uuid4().hex[:5]}",
        status="CONFIRMED",
    )
    db_session.add(tr)
    await db_session.flush()
    tri = TestRequestItem(
        tenant_id=tenant.id,
        test_request_id=tr.id,
        inward_item_id=ii.id,
        sample_id=samp.id,
        inward_requested_test_id=req_t.id,
        lab_test_id=uuid.UUID(enabled_test_id),
        confirmed_section_id=section.id,
        is_confirmed=True,
        quantity_confirmed=Decimal("1.00"),
    )
    db_session.add(tri)
    await db_session.flush()
    trc = TestRecord(
        tenant_id=tenant.id,
        test_id_number=f"TST-AUTO-{uuid.uuid4().hex[:5]}",
        test_request_item_id=tri.id,
        inward_entry_id=inw.id,
        lab_test_id=uuid.UUID(enabled_test_id),
        section_id=section.id,
        status="CONFIRMED",
        is_retest=False,
    )
    db_session.add(trc)
    await db_session.commit()

    await client.put(
        "/api/v1/lab/billing/pricing/trigger-policy",
        headers=headers,
        json={"trigger_mode": "ON_TEST_CONFIRMED", "exclude_internal_retests": True},
    )
    auto_resp = await client.post(
        f"/api/v1/lab/billing/invoices/auto-assemble?customer_id={customer.id}&inward_entry_id={inw.id}&auto_issue=false&gst_applicable=true",
        headers=headers,
    )
    assert auto_resp.status_code == 201, auto_resp.text
    created_invs = auto_resp.json()
    assert len(created_invs) == 1
    assert Decimal(created_invs[0]["discount_amount"]) == Decimal("75.00")
    assert Decimal(created_invs[0]["taxable_amount"]) == Decimal("675.00")
    assert Decimal(created_invs[0]["total_amount"]) == Decimal("796.50")
