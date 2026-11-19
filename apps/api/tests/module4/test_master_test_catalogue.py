"""Part 4.5 Master Test Catalogue & Lab Enablement Integration Tests.

Proves:
1. Central blueprint creation by Super Admin with versioning and audit logging.
2. Platform master test immutability for tenant laboratories (403 Forbidden).
3. Selective test enablement by tenant laboratories with custom pricing and TAT.
4. Strict filtering of non-enabled tests and tenant boundary isolation.
5. Safe deactivation preserving all historical catalogue links and audit trails.
"""

import uuid
from collections.abc import AsyncGenerator
from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import get_settings
from app.core.exceptions import ForbiddenError
from app.infrastructure.db.rls import set_super_admin_context, set_tenant_context
from app.modules.catalogues.lab_test_schemas import (
    EnableMasterTestRequest,
)
from app.modules.catalogues.lab_test_service import LabTestService
from app.modules.catalogues.master_test_schemas import (
    CreateMasterTestRequest,
    UpdateMasterTestRequest,
)
from app.modules.catalogues.master_test_service import MasterTestService
from app.modules.configuration.models import ConfigurationAuditLog
from app.modules.laboratories.models import Laboratory, LaboratoryType, Tenant


@pytest.fixture
async def db_session() -> AsyncGenerator[AsyncSession, None]:
    """Provides an isolated AsyncSession bound to a NullPool engine per test function."""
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


@pytest.fixture
async def lab_fixture(db_session: AsyncSession) -> dict:
    """Creates two distinct testing laboratory facilities and tenants."""
    await set_super_admin_context(db_session)

    type_res = await db_session.execute(select(LaboratoryType).limit(1))
    lab_type = type_res.scalar_one_or_none()
    if not lab_type:
        lab_type = LaboratoryType(
            id=uuid.uuid4(),
            code=f"TYPE_{uuid.uuid4().hex[:6]}",
            name="Testing Facility",
        )
        db_session.add(lab_type)
        await db_session.flush()

    # Lab 1
    lab1_id = uuid.uuid4()
    tenant1_id = uuid.uuid4()
    lab1 = Laboratory(
        id=lab1_id,
        name="Alpha Materials Lab",
        legal_name="Alpha Materials Testing Pvt Ltd",
        lab_type_id=lab_type.id,
        contact_number="+919876543210",
        official_email=f"alpha_{uuid.uuid4().hex[:6]}@alphalab.test",
        address_line1="Alpha Industrial Hub",
        city="Mumbai",
        state="Maharashtra",
        pincode="400001",
        status="ACTIVE",
    )
    db_session.add(lab1)
    await db_session.flush()

    tenant1 = Tenant(
        id=tenant1_id,
        laboratory_id=lab1_id,
        slug=f"tenant-alpha-{uuid.uuid4().hex[:6]}",
        is_active=True,
    )
    db_session.add(tenant1)
    await db_session.flush()

    # Lab 2
    lab2_id = uuid.uuid4()
    tenant2_id = uuid.uuid4()
    lab2 = Laboratory(
        id=lab2_id,
        name="Beta Chemical Lab",
        legal_name="Beta Chemical Testing Pvt Ltd",
        lab_type_id=lab_type.id,
        contact_number="+919876543211",
        official_email=f"beta_{uuid.uuid4().hex[:6]}@betalab.test",
        address_line1="Beta Testing Zone",
        city="Pune",
        state="Maharashtra",
        pincode="411001",
        status="ACTIVE",
    )
    db_session.add(lab2)
    await db_session.flush()

    tenant2 = Tenant(
        id=tenant2_id,
        laboratory_id=lab2_id,
        slug=f"tenant-beta-{uuid.uuid4().hex[:6]}",
        is_active=True,
    )
    db_session.add(tenant2)
    await db_session.flush()
    await db_session.commit()

    return {
        "lab1_id": lab1_id,
        "tenant1_id": tenant1_id,
        "lab2_id": lab2_id,
        "tenant2_id": tenant2_id,
    }


@pytest.mark.asyncio
async def test_platform_master_test_creation_and_versioning(
    db_session: AsyncSession,
) -> None:
    """Verifies creation of platform-level master test blueprint and version incrementing on update."""
    await set_super_admin_context(db_session)

    code = f"TEST_TENSILE_{uuid.uuid4().hex[:6].upper()}"
    create_req = CreateMasterTestRequest(
        code=code,
        name="Tensile Strength of Rebars",
        discipline="CIVIL",
        turnaround_time_hours=48,
        sample_retention_days=45,
        minimum_sample_quantity="3 Rebars of 1m length",
        description="Standard tensile test for reinforcing steel bars",
    )

    created = await MasterTestService.create_master_test(
        db=db_session,
        payload=create_req,
        tenant_id=None,
    )
    await db_session.commit()

    assert created.code == code
    assert created.version == 1
    assert created.discipline == "CIVIL"

    # Verify audit log for creation
    await set_super_admin_context(db_session)
    audit_stmt = select(ConfigurationAuditLog).where(
        ConfigurationAuditLog.entity_type == "MASTER_TEST",
        ConfigurationAuditLog.entity_id == created.id,
        ConfigurationAuditLog.action == "CREATE",
    )
    audit_create = (await db_session.execute(audit_stmt)).scalars().first()
    assert audit_create is not None
    assert audit_create.after_state["code"] == code

    # Update master test
    await set_super_admin_context(db_session)
    update_req = UpdateMasterTestRequest(
        name="Tensile & Yield Strength of Rebars (Updated Protocol)",
        sample_retention_days=60,
    )
    updated = await MasterTestService.update_master_test(
        db=db_session,
        test_id=created.id,
        payload=update_req,
        tenant_id=None,
    )
    await db_session.commit()

    assert updated.name == "Tensile & Yield Strength of Rebars (Updated Protocol)"
    assert updated.version == 2

    # Verify audit log for update
    await set_super_admin_context(db_session)
    audit_update_stmt = select(ConfigurationAuditLog).where(
        ConfigurationAuditLog.entity_type == "MASTER_TEST",
        ConfigurationAuditLog.entity_id == created.id,
        ConfigurationAuditLog.action == "UPDATE",
    )
    audit_update = (await db_session.execute(audit_update_stmt)).scalars().first()
    assert audit_update is not None
    assert audit_update.before_state["version"] == 1
    assert audit_update.after_state["version"] == 2


@pytest.mark.asyncio
async def test_tenant_cannot_mutate_platform_master_test(
    db_session: AsyncSession,
    lab_fixture: dict,
) -> None:
    """Verifies that a tenant laboratory user cannot alter or delete platform blueprints."""
    tenant1_id = lab_fixture["tenant1_id"]

    await set_super_admin_context(db_session)
    code = f"TEST_SHEAR_{uuid.uuid4().hex[:6].upper()}"
    created = await MasterTestService.create_master_test(
        db=db_session,
        payload=CreateMasterTestRequest(
            code=code,
            name="Direct Shear Test on Soil",
            discipline="CIVIL",
            turnaround_time_hours=24,
        ),
        tenant_id=None,
    )
    await db_session.commit()

    # Attempt to update platform test from tenant context
    await set_tenant_context(db_session, tenant1_id)
    with pytest.raises(ForbiddenError) as exc_info:
        await MasterTestService.update_master_test(
            db=db_session,
            test_id=created.id,
            payload=UpdateMasterTestRequest(name="Tampered Name"),
            tenant_id=tenant1_id,
        )
    assert "Platform master tests can only be modified by Super Administrators" in str(
        exc_info.value
    )


@pytest.mark.asyncio
async def test_tenant_test_enablement_and_filtering(
    db_session: AsyncSession,
    lab_fixture: dict,
) -> None:
    """Verifies selective test enablement by tenant and strict catalog isolation between tenants."""
    tenant1_id = lab_fixture["tenant1_id"]
    lab1_id = lab_fixture["lab1_id"]
    tenant2_id = lab_fixture["tenant2_id"]

    # 1. Create 2 platform tests
    await set_super_admin_context(db_session)
    code1 = f"TEST_CUBE_{uuid.uuid4().hex[:6].upper()}"
    code2 = f"TEST_WATER_{uuid.uuid4().hex[:6].upper()}"

    t1 = await MasterTestService.create_master_test(
        db=db_session,
        payload=CreateMasterTestRequest(
            code=code1, name="Concrete Cube Strength", discipline="CIVIL"
        ),
        tenant_id=None,
    )
    t2 = await MasterTestService.create_master_test(
        db=db_session,
        payload=CreateMasterTestRequest(
            code=code2, name="Water pH Analysis", discipline="CHEMICAL"
        ),
        tenant_id=None,
    )
    await db_session.commit()

    # 2. Tenant 1 enables ONLY Concrete Cube test
    await set_tenant_context(db_session, tenant1_id)
    enable_req = EnableMasterTestRequest(
        master_test_id=t1.id,
        standard_price=Decimal("1500.00"),
        minimum_price=Decimal("1200.00"),
        sac_code="998346",
        gst_rate_percent=Decimal("18.00"),
        turnaround_days=3,
    )
    enabled_t1 = await LabTestService.enable_master_test(
        db=db_session,
        tenant_id=tenant1_id,
        laboratory_id=lab1_id,
        payload=enable_req,
    )
    await db_session.commit()

    assert enabled_t1.master_test_code == code1
    assert enabled_t1.standard_price == Decimal("1500.00")
    assert enabled_t1.turnaround_days == 3

    # 3. Tenant 1 enabled test catalogue must contain ONLY t1, not t2
    await set_tenant_context(db_session, tenant1_id)
    list_t1 = await LabTestService.list_enabled_tests(
        db=db_session,
        tenant_id=tenant1_id,
        laboratory_id=lab1_id,
    )
    codes_t1 = {it.master_test_code for it in list_t1.items}
    assert code1 in codes_t1
    assert code2 not in codes_t1

    # 4. Tenant 2 enabled test catalogue must be completely empty (zero cross-tenant bleed)
    await set_tenant_context(db_session, tenant2_id)
    list_t2 = await LabTestService.list_enabled_tests(
        db=db_session,
        tenant_id=tenant2_id,
        laboratory_id=lab_fixture["lab2_id"],
    )
    assert len(list_t2.items) == 0


@pytest.mark.asyncio
async def test_tenant_disable_enabled_test_preserves_history(
    db_session: AsyncSession,
    lab_fixture: dict,
) -> None:
    """Verifies that disabling an enabled test hides it from active testing while preserving records."""
    tenant1_id = lab_fixture["tenant1_id"]
    lab1_id = lab_fixture["lab1_id"]

    await set_super_admin_context(db_session)
    code = f"TEST_NDT_{uuid.uuid4().hex[:6].upper()}"
    t_master = await MasterTestService.create_master_test(
        db=db_session,
        payload=CreateMasterTestRequest(
            code=code, name="Ultrasonic Pulse Velocity", discipline="NDT"
        ),
        tenant_id=None,
    )
    await db_session.commit()

    # Enable test
    await set_tenant_context(db_session, tenant1_id)
    enabled = await LabTestService.enable_master_test(
        db=db_session,
        tenant_id=tenant1_id,
        laboratory_id=lab1_id,
        payload=EnableMasterTestRequest(
            master_test_id=t_master.id,
            standard_price=Decimal("2500.00"),
            minimum_price=Decimal("2000.00"),
            sac_code="998346",
        ),
    )
    await db_session.commit()

    # Disable test
    await set_tenant_context(db_session, tenant1_id)
    disabled = await LabTestService.disable_enabled_test(
        db=db_session,
        tenant_id=tenant1_id,
        enabled_test_id=enabled.id,
    )
    await db_session.commit()
    assert disabled.is_enabled is False

    # Query active enabled tests -> must not appear
    await set_tenant_context(db_session, tenant1_id)
    active_list = await LabTestService.list_enabled_tests(
        db=db_session,
        tenant_id=tenant1_id,
        laboratory_id=lab1_id,
        is_enabled=True,
    )
    assert all(it.id != enabled.id for it in active_list.items)

    # Query all tests (including disabled) -> must still exist with intact prices
    await set_tenant_context(db_session, tenant1_id)
    all_list = await LabTestService.list_enabled_tests(
        db=db_session,
        tenant_id=tenant1_id,
        laboratory_id=lab1_id,
        is_enabled=None,
    )
    matching = [it for it in all_list.items if it.id == enabled.id]
    assert len(matching) == 1
    assert matching[0].standard_price == Decimal("2500.00")
    assert matching[0].is_enabled is False

    # Check ConfigurationAuditLog
    await set_tenant_context(db_session, tenant1_id)
    audit_stmt = select(ConfigurationAuditLog).where(
        ConfigurationAuditLog.tenant_id == tenant1_id,
        ConfigurationAuditLog.entity_type == "LABORATORY_ENABLED_TEST",
        ConfigurationAuditLog.entity_id == enabled.id,
        ConfigurationAuditLog.action == "UPDATE",
    )
    audit_entry = (await db_session.execute(audit_stmt)).scalars().first()
    assert audit_entry is not None
    assert audit_entry.before_state["is_enabled"] is True
    assert audit_entry.after_state["is_enabled"] is False


@pytest.mark.asyncio
async def test_super_admin_update_and_delete_master_test(
    db_session: AsyncSession,
    lab_fixture: dict,
) -> None:
    """Proves Super Admin can update all fields of a master test and delete it cleanly."""
    await set_super_admin_context(db_session)

    # 1. Create a platform master test
    test_code = f"DEL-TEST-{uuid.uuid4().hex[:6].upper()}"
    created = await MasterTestService.create_master_test(
        db=db_session,
        payload=CreateMasterTestRequest(
            code=test_code,
            name="Initial Test Blueprint",
            discipline="CIVIL",
            department="Building Materials",
            sub_discipline="Concrete",
            default_turnaround_days=5,
            description="Initial test description",
        ),
        tenant_id=None,
    )
    await db_session.commit()
    assert created.name == "Initial Test Blueprint"
    assert created.default_turnaround_days == 5

    # 2. Update all fields
    await set_super_admin_context(db_session)
    updated = await MasterTestService.update_master_test(
        db=db_session,
        test_id=created.id,
        payload=UpdateMasterTestRequest(
            name="Updated Test Blueprint Title",
            department="Advanced Testing Section",
            sub_discipline="Precast Concrete",
            default_turnaround_days=10,
            description="Completely revised technical procedure",
            is_active=True,
        ),
        tenant_id=None,
    )
    await db_session.commit()
    assert updated.name == "Updated Test Blueprint Title"
    assert updated.department == "Advanced Testing Section"
    assert updated.sub_discipline == "Precast Concrete"
    assert updated.default_turnaround_days == 10
    assert updated.turnaround_time_hours == 240
    assert updated.version == 2

    # 3. Delete master test
    await set_super_admin_context(db_session)
    await MasterTestService.delete_master_test(
        db=db_session,
        test_id=created.id,
        tenant_id=None,
    )
    await db_session.commit()

    # 4. Verify lookup raises NotFoundError
    from app.core.exceptions import NotFoundError

    with pytest.raises(NotFoundError):
        await MasterTestService.get_master_test(
            db=db_session,
            test_id=created.id,
            tenant_id=None,
        )
