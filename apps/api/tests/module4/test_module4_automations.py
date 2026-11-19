"""Tests for Module 4 Part 4.12 - Automations & Notifications.

Verifies:
1. Daily calibration expiry scan task detecting instruments within 30-day early warning window.
2. Calibration scan detecting overdue instruments.
3. Preventive maintenance schedule scan detecting upcoming services within lookahead window.
4. Celery task entrypoints and execution output.
"""

import uuid
from collections.abc import AsyncGenerator
from datetime import date, timedelta
from decimal import Decimal

import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import get_settings
from app.modules.equipment.automation_tasks import (
    run_check_calibration_expiries,
    run_check_maintenance_schedules,
)
from app.modules.equipment.models import Instrument, InstrumentMaintenanceLog
from app.modules.laboratories.models import Laboratory, LaboratoryType, Tenant


async def set_super_admin_context(session: AsyncSession) -> None:
    await session.execute(text("SELECT set_config('app.current_tenant_id', '', false)"))
    await session.execute(text("SELECT set_config('app.is_super_admin', 'true', false)"))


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
async def setup_automation_env(db_session: AsyncSession):
    await set_super_admin_context(db_session)
    suffix = uuid.uuid4().hex[:8]

    lab_type = LaboratoryType(
        code=f"AUTO_TYPE_{suffix}",
        name=f"Automation Lab Type {suffix}",
        is_active=True,
    )
    db_session.add(lab_type)
    await db_session.flush()

    lab = Laboratory(
        name=f"Automation Testing Lab {suffix}",
        legal_name=f"Automation Testing Lab {suffix} Pvt Ltd",
        lab_type_id=lab_type.id,
        contact_number="+919876543210",
        official_email=f"auto_{suffix}@lab.test",
        address_line1="800 Automation Road",
        city="Kolkata",
        state="West Bengal",
        pincode="700001",
        country="India",
        status="ACTIVE",
    )
    db_session.add(lab)
    await db_session.flush()

    tenant_id = uuid.uuid4()
    tenant = Tenant(
        id=tenant_id,
        laboratory_id=lab.id,
        slug=f"tenant-auto-{suffix}",
        is_active=True,
    )
    db_session.add(tenant)
    await db_session.flush()

    today = date.today()

    # 1. Instrument expiring in 15 days (within 30-day window)
    inst_expiring = Instrument(
        tenant_id=tenant_id,
        laboratory_id=lab.id,
        instrument_id=f"EXP-15-{suffix[:4]}",
        name="Upcoming Expiry Spectrometer",
        current_calibration_due=today + timedelta(days=15),
        is_active=True,
    )
    db_session.add(inst_expiring)

    # 2. Instrument already overdue (expired 5 days ago)
    inst_overdue = Instrument(
        tenant_id=tenant_id,
        laboratory_id=lab.id,
        instrument_id=f"OVR-5-{suffix[:4]}",
        name="Overdue Compressive Rig",
        current_calibration_due=today - timedelta(days=5),
        is_active=True,
    )
    db_session.add(inst_overdue)

    # 3. Instrument valid for 200 days (safe)
    inst_safe = Instrument(
        tenant_id=tenant_id,
        laboratory_id=lab.id,
        instrument_id=f"SAFE-{suffix[:4]}",
        name="Safe Moisture Analyzer",
        current_calibration_due=today + timedelta(days=200),
        is_active=True,
    )
    db_session.add(inst_safe)
    await db_session.flush()

    # 4. Maintenance log with next_scheduled_date in 3 days (within 7-day window)
    m_log = InstrumentMaintenanceLog(
        tenant_id=tenant_id,
        instrument_id=inst_expiring.id,
        maintenance_date=today - timedelta(days=90),
        event_type="PREVENTIVE",
        description="Quarterly sensor inspection and optical realignment",
        cost=Decimal("1200.00"),
        next_scheduled_date=today + timedelta(days=3),
    )
    db_session.add(m_log)

    await db_session.commit()

    return {"tenant_id": tenant_id, "lab": lab}


@pytest.mark.asyncio
async def test_calibration_expiry_scan_automation(db_session: AsyncSession, setup_automation_env):
    """Verifies that the calibration scan task correctly counts expiring and overdue instruments."""
    result = await run_check_calibration_expiries(
        lookahead_days=30,
        tenant_id=setup_automation_env["tenant_id"],
        session=db_session,
    )
    assert result["status"] == "success"
    assert result["lookahead_days"] == 30
    assert result["expiring_count"] >= 1
    assert result["overdue_count"] >= 1


@pytest.mark.asyncio
async def test_maintenance_schedule_scan_automation(db_session: AsyncSession, setup_automation_env):
    """Verifies that the maintenance scan task detects instruments due for preventive service."""
    result = await run_check_maintenance_schedules(
        lookahead_days=7,
        tenant_id=setup_automation_env["tenant_id"],
        session=db_session,
    )
    assert result["status"] == "success"
    assert result["lookahead_days"] == 7
    assert result["upcoming_maintenance_count"] >= 1
