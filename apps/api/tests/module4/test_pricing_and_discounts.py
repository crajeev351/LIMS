"""Tests for Module 4 Part 4.9 - Test Pricing & Service Configuration.

Verifies:
1. Standard price and minimum floor price invariants (standard_price >= minimum_price).
2. Customer-specific contractual price overrides with floor validation.
3. Point-in-time pricing resolution (standard rate vs contract rate).
4. Date-bounded contract rate validity (effective_from, effective_to).
5. Accurate subtotal, GST calculation, and total price breakdown.
6. Fallback to standard price when rule is deactivated or out of date window.
7. Append-only configuration audit logging for pricing modifications.
"""

import uuid
from collections.abc import AsyncGenerator
from datetime import date, timedelta
from decimal import Decimal

import pytest
import pytest_asyncio
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import get_settings
from app.core.exceptions import ValidationError
from app.modules.catalogues.lab_test_schemas import (
    CreatePricingRuleRequest,
    EnableMasterTestRequest,
    PriceQuoteCalculationRequest,
)
from app.modules.catalogues.lab_test_service import LabTestService
from app.modules.catalogues.master_test_schemas import CreateMasterTestRequest
from app.modules.catalogues.master_test_service import MasterTestService
from app.modules.configuration.models import ConfigurationAuditLog
from app.modules.laboratories.models import Laboratory, LaboratoryType, Tenant
from app.modules.users.models import LaboratorySection, User, UserTenantMembership


async def set_super_admin_context(session: AsyncSession) -> None:
    await session.execute(text("SELECT set_config('app.current_tenant_id', '', false)"))
    await session.execute(text("SELECT set_config('app.is_super_admin', 'true', false)"))


async def set_tenant_context(session: AsyncSession, tenant_id: uuid.UUID) -> None:
    await session.execute(
        text("SELECT set_config('app.current_tenant_id', :tenant_id, false)"),
        {"tenant_id": str(tenant_id)},
    )


@pytest.fixture
async def db_session() -> AsyncGenerator[AsyncSession, None]:
    settings = get_settings()
    engine = create_async_engine(
        settings.database_url.get_secret_value(),
        poolclass=NullPool,
    )
    factory = async_sessionmaker(
        bind=engine,
        class_=AsyncSession,
        autoflush=False,
        expire_on_commit=False,
    )
    async with factory() as session:
        yield session

    await engine.dispose()


@pytest_asyncio.fixture
async def setup_pricing_env(db_session: AsyncSession):
    await set_super_admin_context(db_session)
    suffix = uuid.uuid4().hex[:8]

    lab_type = LaboratoryType(
        code=f"PRC_TYPE_{suffix}",
        name=f"Pricing Lab Type {suffix}",
        is_active=True,
    )
    db_session.add(lab_type)
    await db_session.flush()

    lab = Laboratory(
        name=f"Commercial Testing Lab {suffix}",
        legal_name=f"Commercial Testing Lab {suffix} Pvt Ltd",
        lab_type_id=lab_type.id,
        contact_number="+919876543210",
        official_email=f"billing_{suffix}@lab.test",
        address_line1="500 Finance Way",
        city="Hyderabad",
        state="Telangana",
        pincode="500001",
        country="India",
        status="ACTIVE",
    )
    db_session.add(lab)
    await db_session.flush()

    tenant_id = uuid.uuid4()
    tenant = Tenant(
        id=tenant_id,
        laboratory_id=lab.id,
        slug=f"tenant-prc-{suffix}",
        is_active=True,
    )
    db_session.add(tenant)
    await db_session.flush()

    user = User(
        email=f"billingmgr_{suffix}@lab.test",
        normalized_email=f"billingmgr_{suffix}@lab.test",
        password_hash="hash_placeholder",
        is_active=True,
    )
    db_session.add(user)
    await db_session.flush()

    membership = UserTenantMembership(
        tenant_id=tenant_id,
        laboratory_id=lab.id,
        user_id=user.id,
        status="ACTIVE",
    )
    db_session.add(membership)
    await db_session.flush()

    section = LaboratorySection(
        tenant_id=tenant_id,
        laboratory_id=lab.id,
        code=f"SEC_{suffix[:4]}",
        name="Building Materials Section",
        is_active=True,
    )
    db_session.add(section)
    await db_session.flush()

    await db_session.commit()
    await set_tenant_context(db_session, tenant_id)

    return {
        "lab": lab,
        "tenant_id": tenant_id,
        "user": user,
        "section": section,
    }


@pytest.mark.asyncio
async def test_standard_price_floor_invariants(db_session: AsyncSession, setup_pricing_env):
    """Enforces standard_price >= minimum_price floor price invariant."""
    env = setup_pricing_env
    tenant_id = env["tenant_id"]
    await set_tenant_context(db_session, tenant_id)

    test_id = uuid.uuid4()

    # 1. standard_price < minimum_price raises ValueError on request
    with pytest.raises(
        ValueError, match="Standard base price .* cannot be lower than the minimum floor price"
    ):
        EnableMasterTestRequest(
            master_test_id=test_id,
            standard_price=Decimal("800.00"),
            minimum_price=Decimal("1200.00"),
        )


@pytest.mark.asyncio
async def test_contractual_pricing_rules_and_floor_enforcement(
    db_session: AsyncSession, setup_pricing_env
):
    """Verifies customer contractual rate overrides and floor price constraint."""
    env = setup_pricing_env
    tenant_id = env["tenant_id"]
    await set_tenant_context(db_session, tenant_id)

    # Create master test
    master_test = await MasterTestService.create_master_test(
        db_session,
        CreateMasterTestRequest(
            code=f"TEST_CONC_{uuid.uuid4().hex[:4]}",
            name="Concrete Compressive Strength",
            discipline="Civil",
            department="Building Materials",
        ),
        tenant_id=tenant_id,
    )

    # Enable test with standard_price = 1500, minimum_price = 1000
    enabled = await LabTestService.enable_master_test(
        db_session,
        tenant_id,
        env["lab"].id,
        EnableMasterTestRequest(
            master_test_id=master_test.id,
            section_id=env["section"].id,
            standard_price=Decimal("1500.00"),
            minimum_price=Decimal("1000.00"),
            gst_rate_percent=Decimal("18.00"),
            sac_code="998346",
        ),
    )

    customer_a = uuid.uuid4()

    # 1. Attempting rule with rate < minimum_price (e.g. 800 < 1000) raises ValidationError
    with pytest.raises(ValidationError, match="cannot be below the test minimum floor price"):
        await LabTestService.create_pricing_rule(
            db_session,
            tenant_id,
            enabled.id,
            CreatePricingRuleRequest(
                customer_id=customer_a,
                rate=Decimal("800.00"),
                effective_from=date.today(),
            ),
        )

    # 2. Valid contractual rate (1200 >= 1000) succeeds
    rule = await LabTestService.create_pricing_rule(
        db_session,
        tenant_id,
        enabled.id,
        CreatePricingRuleRequest(
            customer_id=customer_a,
            rate=Decimal("1200.00"),
            effective_from=date.today() - timedelta(days=5),
            effective_to=date.today() + timedelta(days=365),
        ),
    )
    assert rule.id is not None
    assert rule.rate == Decimal("1200.00")

    # 3. Verify audit entry was logged
    audit_stmt = select(ConfigurationAuditLog).where(
        ConfigurationAuditLog.entity_type == "PRICING",
        ConfigurationAuditLog.entity_id == rule.id,
        ConfigurationAuditLog.action == "CREATE",
    )
    audit = (await db_session.execute(audit_stmt)).scalar_one_or_none()
    assert audit is not None


@pytest.mark.asyncio
async def test_point_in_time_price_quote_calculation(db_session: AsyncSession, setup_pricing_env):
    """Verifies dynamic price resolution: standard rate vs contract rate, subtotal, and GST."""
    env = setup_pricing_env
    tenant_id = env["tenant_id"]
    await set_tenant_context(db_session, tenant_id)

    master_test = await MasterTestService.create_master_test(
        db_session,
        CreateMasterTestRequest(
            code=f"TEST_STEEL_{uuid.uuid4().hex[:4]}",
            name="Steel Rebar Tensile Test",
            discipline="Mechanical",
            department="Metals",
        ),
        tenant_id=tenant_id,
    )

    enabled = await LabTestService.enable_master_test(
        db_session,
        tenant_id,
        env["lab"].id,
        EnableMasterTestRequest(
            master_test_id=master_test.id,
            section_id=env["section"].id,
            standard_price=Decimal("2000.00"),
            minimum_price=Decimal("1500.00"),
            gst_rate_percent=Decimal("18.00"),
            sac_code="998346",
        ),
    )

    customer_vip = uuid.uuid4()
    customer_other = uuid.uuid4()

    # Create contractual override for customer_vip: 1600.00
    await LabTestService.create_pricing_rule(
        db_session,
        tenant_id,
        enabled.id,
        CreatePricingRuleRequest(
            customer_id=customer_vip,
            rate=Decimal("1600.00"),
            effective_from=date.today() - timedelta(days=30),
            effective_to=date.today() + timedelta(days=60),
        ),
    )

    # 1. Generic customer quote: should resolve to STANDARD_RATE (2000.00)
    quote_std = await LabTestService.calculate_price_quote(
        db_session,
        tenant_id,
        env["lab"].id,
        PriceQuoteCalculationRequest(
            master_test_id=master_test.id,
            customer_id=customer_other,
            quantity=3,
        ),
    )
    assert quote_std.pricing_source == "STANDARD_RATE"
    assert quote_std.unit_rate == Decimal("2000.00")
    assert quote_std.subtotal == Decimal("6000.00")  # 2000 * 3
    assert quote_std.gst_amount == Decimal("1080.00")  # 6000 * 0.18
    assert quote_std.total_price == Decimal("7080.00")

    # 2. Contracted VIP customer quote: should resolve to CONTRACT_RATE (1600.00)
    quote_vip = await LabTestService.calculate_price_quote(
        db_session,
        tenant_id,
        env["lab"].id,
        PriceQuoteCalculationRequest(
            master_test_id=master_test.id,
            customer_id=customer_vip,
            quantity=5,
        ),
    )
    assert quote_vip.pricing_source == "CONTRACT_RATE"
    assert quote_vip.unit_rate == Decimal("1600.00")
    assert quote_vip.subtotal == Decimal("8000.00")  # 1600 * 5
    assert quote_vip.gst_amount == Decimal("1440.00")  # 8000 * 0.18
    assert quote_vip.total_price == Decimal("9440.00")


@pytest.mark.asyncio
async def test_date_bounded_contract_expiration_fallback(
    db_session: AsyncSession, setup_pricing_env
):
    """Verifies that quotes fallback to standard price when contractual rule has expired."""
    env = setup_pricing_env
    tenant_id = env["tenant_id"]
    await set_tenant_context(db_session, tenant_id)

    master_test = await MasterTestService.create_master_test(
        db_session,
        CreateMasterTestRequest(
            code=f"TEST_WATER_{uuid.uuid4().hex[:4]}",
            name="Water Chemical Analysis",
            discipline="Chemical",
            department="Environmental",
        ),
        tenant_id=tenant_id,
    )

    enabled = await LabTestService.enable_master_test(
        db_session,
        tenant_id,
        env["lab"].id,
        EnableMasterTestRequest(
            master_test_id=master_test.id,
            section_id=env["section"].id,
            standard_price=Decimal("1800.00"),
            minimum_price=Decimal("1200.00"),
            gst_rate_percent=Decimal("18.00"),
        ),
    )

    customer_id = uuid.uuid4()

    # Rule expired 10 days ago
    rule = await LabTestService.create_pricing_rule(
        db_session,
        tenant_id,
        enabled.id,
        CreatePricingRuleRequest(
            customer_id=customer_id,
            rate=Decimal("1400.00"),
            effective_from=date.today() - timedelta(days=100),
            effective_to=date.today() - timedelta(days=10),
        ),
    )

    # Execution date today: rule has expired, so fallback to STANDARD_RATE
    quote_today = await LabTestService.calculate_price_quote(
        db_session,
        tenant_id,
        env["lab"].id,
        PriceQuoteCalculationRequest(
            master_test_id=master_test.id,
            customer_id=customer_id,
            quantity=1,
            execution_date=date.today(),
        ),
    )
    assert quote_today.pricing_source == "STANDARD_RATE"
    assert quote_today.unit_rate == Decimal("1800.00")

    # Execution date in the past within contract window: resolves to CONTRACT_RATE
    quote_past = await LabTestService.calculate_price_quote(
        db_session,
        tenant_id,
        env["lab"].id,
        PriceQuoteCalculationRequest(
            master_test_id=master_test.id,
            customer_id=customer_id,
            quantity=1,
            execution_date=date.today() - timedelta(days=20),
        ),
    )
    assert quote_past.pricing_source == "CONTRACT_RATE"
    assert quote_past.unit_rate == Decimal("1400.00")
