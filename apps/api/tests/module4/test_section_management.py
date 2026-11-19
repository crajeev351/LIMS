"""Part 4.4 Laboratory Section Management Integration Tests.

Proves:
1. Default section seeding with 5 standard clean testing sections.
2. Section creation with custom numbering prefix and Configuration Audit Logging.
3. Section deactivation preserves all historical data (never hard-deleted).
4. Section manager assignment role eligibility enforcement.
"""

import uuid
from collections.abc import AsyncGenerator

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import get_settings
from app.core.exceptions import BadRequestError
from app.infrastructure.db.rls import set_super_admin_context, set_tenant_context
from app.modules.configuration.models import ConfigurationAuditLog
from app.modules.laboratories.models import Laboratory, LaboratoryType, Tenant
from app.modules.users.dependencies import AuthenticatedContext
from app.modules.users.models import (
    EmployeeProfile,
    User,
    UserTenantMembership,
)
from app.modules.users.section_schemas import (
    CreateSectionRequest,
    UpdateSectionRequest,
)
from app.modules.users.section_service import SectionService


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
async def lab_context(db_session: AsyncSession) -> dict:
    """Creates a laboratory, tenant, admin user, and AuthenticatedContext fixture."""
    await set_super_admin_context(db_session)

    # 1. Laboratory Type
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

    # 2. Lab & Tenant
    lab_id = uuid.uuid4()
    tenant_id = uuid.uuid4()
    lab = Laboratory(
        id=lab_id,
        name="Precision Geo Testing Lab",
        legal_name="Precision Geo Testing Pvt Ltd",
        lab_type_id=lab_type.id,
        contact_number="+919876543210",
        official_email=f"admin_{uuid.uuid4().hex[:6]}@geolab.test",
        address_line1="42 Testing Highway",
        city="Pune",
        state="Maharashtra",
        pincode="411001",
        country="India",
        status="ACTIVE",
    )
    db_session.add(lab)
    await db_session.flush()

    tenant = Tenant(
        id=tenant_id,
        laboratory_id=lab_id,
        slug=f"tenant-{uuid.uuid4().hex[:8]}",
        is_active=True,
    )
    db_session.add(tenant)
    await db_session.flush()

    # 3. User & Membership
    user_id = uuid.uuid4()
    email_str = f"head_{uuid.uuid4().hex[:6]}@geolab.test"
    user = User(
        id=user_id,
        email=email_str,
        normalized_email=email_str.lower().strip(),
        password_hash="hash_placeholder",
        is_active=True,
    )
    db_session.add(user)
    await db_session.flush()

    membership = UserTenantMembership(
        id=uuid.uuid4(),
        tenant_id=tenant_id,
        user_id=user_id,
        laboratory_id=lab_id,
        status="ACTIVE",
        is_initial_admin=True,
        permission_version=1,
    )
    db_session.add(membership)
    await db_session.flush()

    profile = EmployeeProfile(
        id=uuid.uuid4(),
        tenant_id=tenant_id,
        membership_id=membership.id,
        employee_id=f"EMP-{uuid.uuid4().hex[:4].upper()}",
        full_name="Dr. Sarah Technical Head",
        official_email=email_str,
        mobile_number="+919876543210",
        designation="Technical Director",
    )
    db_session.add(profile)
    await db_session.flush()
    await db_session.commit()

    actor = AuthenticatedContext(
        user=user,
        membership=membership,
        session_id=None,
    )

    return {
        "tenant_id": tenant_id,
        "lab_id": lab_id,
        "actor": actor,
        "profile": profile,
    }


@pytest.mark.asyncio
async def test_default_sections_seeded_and_clean(
    db_session: AsyncSession,
    lab_context: dict,
) -> None:
    """Verifies that standard clean testing sections are seeded without placeholder junk."""
    tenant_id = lab_context["tenant_id"]
    lab_id = lab_context["lab_id"]

    await set_tenant_context(db_session, tenant_id)
    sections = await SectionService.seed_default_sections(
        db=db_session,
        tenant_id=tenant_id,
        laboratory_id=lab_id,
    )
    await db_session.commit()

    assert len(sections) >= 5
    names = {s.name for s in sections}
    codes = {s.code for s in sections}

    assert "Building Materials" in names or "BUILDING_MATERIALS" in codes
    assert "Soil Testing" in names or "SOIL_TESTING" in codes
    assert "Water Chemical" in names or "WATER_CHEMICAL" in codes
    assert "Metal Chemical" in names or "METAL_CHEMICAL" in codes
    assert "NDT" in names or "NDT" in codes


@pytest.mark.asyncio
async def test_section_creation_with_numbering_prefix(
    db_session: AsyncSession,
    lab_context: dict,
) -> None:
    """Verifies section creation with custom numbering prefix and audit log generation."""
    tenant_id = lab_context["tenant_id"]
    lab_id = lab_context["lab_id"]
    actor = lab_context["actor"]

    await set_tenant_context(db_session, tenant_id)
    sec_code = f"GEO_{uuid.uuid4().hex[:4].upper()}"
    create_req = CreateSectionRequest(
        name=f"Geotechnical Section {sec_code}",
        code=sec_code,
        description="Soil and rock mechanics testing",
        numbering_prefix="GEO",
    )

    created = await SectionService.create_section(
        db=db_session,
        tenant_id=tenant_id,
        laboratory_id=lab_id,
        actor=actor,
        payload=create_req,
    )

    assert created.code == sec_code
    assert created.numbering_prefix == "GEO"
    assert created.is_active is True

    # Verify ConfigurationAuditLog entry
    await set_tenant_context(db_session, tenant_id)
    audit_stmt = select(ConfigurationAuditLog).where(
        ConfigurationAuditLog.tenant_id == tenant_id,
        ConfigurationAuditLog.entity_type == "LABORATORY_SECTION",
        ConfigurationAuditLog.entity_id == created.id,
    )
    audit_entry = (await db_session.execute(audit_stmt)).scalars().first()
    assert audit_entry is not None
    assert audit_entry.action == "CREATE"
    assert audit_entry.after_state["numbering_prefix"] == "GEO"


@pytest.mark.asyncio
async def test_section_deactivation_preserves_history(
    db_session: AsyncSession,
    lab_context: dict,
) -> None:
    """Verifies section deactivation does not delete row, and preserves data integrity."""
    tenant_id = lab_context["tenant_id"]
    lab_id = lab_context["lab_id"]
    actor = lab_context["actor"]

    await set_tenant_context(db_session, tenant_id)
    sec_code = f"ENV_{uuid.uuid4().hex[:4].upper()}"
    create_req = CreateSectionRequest(
        name=f"Environmental Section {sec_code}",
        code=sec_code,
        description="Air and ambient noise quality testing",
        numbering_prefix="ENV",
    )
    created = await SectionService.create_section(
        db=db_session,
        tenant_id=tenant_id,
        laboratory_id=lab_id,
        actor=actor,
        payload=create_req,
    )

    # Deactivate the section
    await set_tenant_context(db_session, tenant_id)
    update_req = UpdateSectionRequest(
        is_active=False,
    )
    updated = await SectionService.update_section(
        db=db_session,
        tenant_id=tenant_id,
        section_id=created.id,
        actor=actor,
        payload=update_req,
    )
    assert updated.is_active is False

    # Verify section remains queryable in database
    await set_tenant_context(db_session, tenant_id)
    active_sections = await SectionService.list_sections(
        db=db_session,
        tenant_id=tenant_id,
        include_inactive=False,
    )
    assert all(s.id != created.id for s in active_sections)

    await set_tenant_context(db_session, tenant_id)
    all_sections = await SectionService.list_sections(
        db=db_session,
        tenant_id=tenant_id,
        include_inactive=True,
    )
    assert any(s.id == created.id for s in all_sections)


@pytest.mark.asyncio
async def test_section_manager_assignment_eligibility(
    db_session: AsyncSession,
    lab_context: dict,
) -> None:
    """Verifies that non-eligible staff cannot be assigned as section manager."""
    tenant_id = lab_context["tenant_id"]
    lab_id = lab_context["lab_id"]
    actor = lab_context["actor"]

    await set_tenant_context(db_session, tenant_id)

    # Create a junior technician without supervisory privileges
    junior_email = f"intern_{uuid.uuid4().hex[:6]}@geolab.test"
    junior_user = User(
        id=uuid.uuid4(),
        email=junior_email,
        normalized_email=junior_email.lower().strip(),
        password_hash="hash_placeholder",
        is_active=True,
    )
    db_session.add(junior_user)
    await db_session.flush()

    junior_membership = UserTenantMembership(
        id=uuid.uuid4(),
        tenant_id=tenant_id,
        user_id=junior_user.id,
        laboratory_id=lab_id,
        status="ACTIVE",
        is_initial_admin=False,
        permission_version=1,
    )
    db_session.add(junior_membership)
    await db_session.flush()

    junior_profile = EmployeeProfile(
        id=uuid.uuid4(),
        tenant_id=tenant_id,
        membership_id=junior_membership.id,
        employee_id=f"EMP-{uuid.uuid4().hex[:4].upper()}",
        full_name="Junior Trainee",
        official_email=junior_email,
        mobile_number="+919876543211",
        designation="Testing Trainee",
    )
    db_session.add(junior_profile)
    await db_session.flush()
    await db_session.commit()

    # Attempt to assign junior profile as section manager in a section
    sec_code = f"ROBOTIC_{uuid.uuid4().hex[:4].upper()}"
    await set_tenant_context(db_session, tenant_id)

    with pytest.raises(BadRequestError) as exc_info:
        await SectionService.create_section(
            db=db_session,
            tenant_id=tenant_id,
            laboratory_id=lab_id,
            actor=actor,
            payload=CreateSectionRequest(
                name=f"Robotic Testing {sec_code}",
                code=sec_code,
                section_manager_id=junior_profile.id,
            ),
        )
    assert "Designated section manager must hold an eligible supervisory/technical role" in str(
        exc_info.value
    )
