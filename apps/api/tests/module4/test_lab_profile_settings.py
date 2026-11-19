"""Part 4.3 Laboratory Profile & General Settings Integration Tests.

Proves:
1. Registered legal details vs report-facing lab details separation (zero accidental overwrites).
2. Timezone, date format, and currency code validation against IANA and ISO specifications.
3. Equipment restriction mode configuration (BLOCK, REQUIRE_OVERRIDE, WARN).
4. Full append-only Configuration Audit Log generation on profile and operational settings updates.
"""

import uuid
from collections.abc import AsyncGenerator

import pytest
from pydantic import ValidationError as PydanticValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import get_settings
from app.infrastructure.db.rls import set_super_admin_context, set_tenant_context
from app.modules.configuration.models import ConfigurationAuditLog
from app.modules.configuration.settings_schemas import (
    UpdateLaboratoryOperationalSettingsRequest,
    UpdateLaboratoryProfileRequest,
)
from app.modules.configuration.settings_service import SettingsService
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
    """Creates a persistent test Laboratory and Tenant pair."""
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

    lab_id = uuid.uuid4()
    tenant_id = uuid.uuid4()
    lab = Laboratory(
        id=lab_id,
        name="Regal Analytical Lab",
        legal_name="Regal Testing Services Pvt Ltd",
        lab_type_id=lab_type.id,
        gst_number="27AAAAA0000A1Z5",
        pan_number="AAAAA0000A",
        contact_number="+919876543210",
        official_email=f"compliance_{uuid.uuid4().hex[:6]}@regallabs.test",
        address_line1="100 Industrial Estate",
        city="Mumbai",
        state="Maharashtra",
        pincode="400001",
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
    await db_session.commit()

    return {"tenant_id": tenant_id, "lab_id": lab_id}


@pytest.mark.asyncio
async def test_registered_vs_report_facing_details_isolation(
    db_session: AsyncSession,
    lab_fixture: dict,
) -> None:
    """Verifies registered legal details remain strictly decoupled from report-facing display details."""
    tenant_id = lab_fixture["tenant_id"]
    lab_id = lab_fixture["lab_id"]

    await set_tenant_context(db_session, tenant_id)

    # 1. Update operational settings with distinct report-facing details
    op_payload = UpdateLaboratoryOperationalSettingsRequest(
        report_lab_name="Regal Materials Testing Center (Report Brand)",
        report_address="Special Testing Zone, Hangar 4, Industrial Area",
        report_contact_email="reports@regallabs.test",
        report_contact_phone="+912222222222",
        equipment_restriction_mode="BLOCK",
    )
    updated_op = await SettingsService.update_operational_settings(
        db=db_session,
        tenant_id=tenant_id,
        laboratory_id=lab_id,
        payload=op_payload,
    )
    await db_session.commit()

    assert updated_op.report_lab_name == "Regal Materials Testing Center (Report Brand)"
    assert updated_op.report_address == "Special Testing Zone, Hangar 4, Industrial Area"
    assert updated_op.report_contact_email == "reports@regallabs.test"
    assert updated_op.equipment_restriction_mode == "BLOCK"

    # 2. Check full settings: Legal profile must NOT be modified
    await set_tenant_context(db_session, tenant_id)
    full = await SettingsService.get_full_settings(
        db=db_session,
        tenant_id=tenant_id,
        laboratory_id=lab_id,
    )
    assert full.profile.legal_name == "Regal Testing Services Pvt Ltd"
    assert full.profile.address_line1 == "100 Industrial Estate"
    assert full.profile.gst_number == "27AAAAA0000A1Z5"
    assert (
        full.operational_settings.report_lab_name == "Regal Materials Testing Center (Report Brand)"
    )

    # 3. Update legal profile (e.g. legal entity name or tax ID changed)
    await set_tenant_context(db_session, tenant_id)
    prof_payload = UpdateLaboratoryProfileRequest(
        legal_name="Regal Testing Services Holding Pvt Ltd",
        address_line1="200 Corporate Towers",
    )
    updated_prof = await SettingsService.update_profile(
        db=db_session,
        tenant_id=tenant_id,
        laboratory_id=lab_id,
        payload=prof_payload,
    )
    await db_session.commit()

    assert updated_prof.legal_name == "Regal Testing Services Holding Pvt Ltd"
    assert updated_prof.address_line1 == "200 Corporate Towers"

    # 4. Operational settings must still retain report-facing values
    await set_tenant_context(db_session, tenant_id)
    op_refetch = await SettingsService.get_or_create_operational_settings(
        db=db_session,
        tenant_id=tenant_id,
        laboratory_id=lab_id,
    )
    assert op_refetch.report_lab_name == "Regal Materials Testing Center (Report Brand)"
    assert op_refetch.report_address == "Special Testing Zone, Hangar 4, Industrial Area"


@pytest.mark.asyncio
async def test_timezone_and_localization_validation(
    db_session: AsyncSession,
    lab_fixture: dict,
) -> None:
    """Verifies timezone, date format, and currency code validators."""
    tenant_id = lab_fixture["tenant_id"]
    lab_id = lab_fixture["lab_id"]

    await set_tenant_context(db_session, tenant_id)

    # Valid IANA timezone and formats
    valid_payload = UpdateLaboratoryOperationalSettingsRequest(
        timezone="Asia/Kolkata",
        date_format="DD/MM/YYYY",
        time_format="24H",
        currency_code="INR",
        financial_year_start_month=4,
    )
    res = await SettingsService.update_operational_settings(
        db=db_session,
        tenant_id=tenant_id,
        laboratory_id=lab_id,
        payload=valid_payload,
    )
    await db_session.commit()
    assert res.timezone == "Asia/Kolkata"
    assert res.date_format == "DD/MM/YYYY"
    assert res.currency_code == "INR"

    # Invalid IANA timezone must raise Pydantic validation error
    with pytest.raises(PydanticValidationError) as exc_tz:
        UpdateLaboratoryOperationalSettingsRequest(timezone="Mars/Olympus_Mons")
    assert "Invalid IANA timezone identifier" in str(exc_tz.value)

    # Invalid date format must raise Pydantic validation error
    with pytest.raises(PydanticValidationError) as exc_df:
        UpdateLaboratoryOperationalSettingsRequest(date_format="INVALID_FORMAT")
    assert "Unsupported date format" in str(exc_df.value)

    # Invalid currency code must raise Pydantic validation error
    with pytest.raises(PydanticValidationError) as exc_curr:
        UpdateLaboratoryOperationalSettingsRequest(currency_code="TOOLONG")
    assert "Currency code must be a 3-letter ISO 4217 code" in str(exc_curr.value)


@pytest.mark.asyncio
async def test_equipment_restriction_mode_update(
    db_session: AsyncSession,
    lab_fixture: dict,
) -> None:
    """Verifies toggling of equipment restriction mode across ISO 17025 governance tiers."""
    tenant_id = lab_fixture["tenant_id"]
    lab_id = lab_fixture["lab_id"]

    for mode in ["BLOCK", "REQUIRE_OVERRIDE", "WARN"]:
        await set_tenant_context(db_session, tenant_id)
        payload = UpdateLaboratoryOperationalSettingsRequest(
            equipment_restriction_mode=mode,
        )
        res = await SettingsService.update_operational_settings(
            db=db_session,
            tenant_id=tenant_id,
            laboratory_id=lab_id,
            payload=payload,
        )
        await db_session.commit()
        assert res.equipment_restriction_mode == mode


@pytest.mark.asyncio
async def test_profile_and_settings_audit_logging(
    db_session: AsyncSession,
    lab_fixture: dict,
) -> None:
    """Verifies that changes to profile and operational settings generate append-only audit entries."""
    tenant_id = lab_fixture["tenant_id"]
    lab_id = lab_fixture["lab_id"]

    await set_tenant_context(db_session, tenant_id)

    # Update profile
    prof_payload = UpdateLaboratoryProfileRequest(
        name="Regal Precision Labs",
    )
    await SettingsService.update_profile(
        db=db_session,
        tenant_id=tenant_id,
        laboratory_id=lab_id,
        payload=prof_payload,
    )
    await db_session.commit()

    # Query audit logs for LABORATORY_PROFILE
    await set_tenant_context(db_session, tenant_id)
    audit_stmt = (
        select(ConfigurationAuditLog)
        .where(
            ConfigurationAuditLog.tenant_id == tenant_id,
            ConfigurationAuditLog.entity_type == "LABORATORY_PROFILE",
            ConfigurationAuditLog.entity_id == lab_id,
        )
        .order_by(ConfigurationAuditLog.created_at.desc())
    )
    profile_audit = (await db_session.execute(audit_stmt)).scalars().first()
    assert profile_audit is not None
    assert profile_audit.action == "UPDATE"
    assert profile_audit.after_state["name"] == "Regal Precision Labs"

    # Update operational settings
    await set_tenant_context(db_session, tenant_id)
    op_payload = UpdateLaboratoryOperationalSettingsRequest(
        report_lab_name="Regal Precision Reporting Division",
    )
    await SettingsService.update_operational_settings(
        db=db_session,
        tenant_id=tenant_id,
        laboratory_id=lab_id,
        payload=op_payload,
    )
    await db_session.commit()

    # Query audit logs for LABORATORY_OPERATIONAL_SETTINGS
    await set_tenant_context(db_session, tenant_id)
    audit_op_stmt = (
        select(ConfigurationAuditLog)
        .where(
            ConfigurationAuditLog.tenant_id == tenant_id,
            ConfigurationAuditLog.entity_type == "LABORATORY_OPERATIONAL_SETTINGS",
        )
        .order_by(ConfigurationAuditLog.created_at.desc())
    )
    op_audit = (await db_session.execute(audit_op_stmt)).scalars().first()
    assert op_audit is not None
    assert op_audit.after_state["report_lab_name"] == "Regal Precision Reporting Division"
