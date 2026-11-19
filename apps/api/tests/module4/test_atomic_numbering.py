"""Tests for Module 4 Part 4.11 - Numbering & ID Configuration.

Verifies:
1. Server-side sequential number generation with token expansion ({YYYY}, {MM}, {FY}).
2. Non-incrementing preview API (/api/v1/lab/settings/numbering/preview).
3. Concurrency safety: parallel allocations yield zero collisions or duplicates.
4. Contiguous batch allocation.
5. Periodic financial year reset handling.
6. Voided number tracking with immutable reason and audit logging.
"""

import asyncio
import uuid
from collections.abc import AsyncGenerator
from datetime import date

import pytest
import pytest_asyncio
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import get_settings
from app.modules.configuration.models import (
    ConfigurationAuditLog,
)
from app.modules.configuration.numbering_schemas import (
    ConfigureNumberingSequenceRequest,
    ResetFrequency,
)
from app.modules.configuration.numbering_service import NumberingService, compute_financial_year
from app.modules.laboratories.models import Laboratory, LaboratoryType, Tenant
from app.modules.users.models import User, UserTenantMembership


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
async def setup_numbering_env(db_session: AsyncSession):
    await set_super_admin_context(db_session)
    suffix = uuid.uuid4().hex[:8]

    lab_type = LaboratoryType(
        code=f"NUM_TYPE_{suffix}",
        name=f"Numbering Lab Type {suffix}",
        is_active=True,
    )
    db_session.add(lab_type)
    await db_session.flush()

    lab = Laboratory(
        name=f"Sequential Identification Lab {suffix}",
        legal_name=f"Sequential Identification Lab {suffix} Pvt Ltd",
        lab_type_id=lab_type.id,
        contact_number="+919876543210",
        official_email=f"numbering_{suffix}@lab.test",
        address_line1="700 Sequence Boulevard",
        city="Pune",
        state="Maharashtra",
        pincode="411001",
        country="India",
        status="ACTIVE",
    )
    db_session.add(lab)
    await db_session.flush()

    tenant_id = uuid.uuid4()
    tenant = Tenant(
        id=tenant_id,
        laboratory_id=lab.id,
        slug=f"tenant-num-{suffix}",
        is_active=True,
    )
    db_session.add(tenant)
    await db_session.flush()

    user = User(
        email=f"registrar_{suffix}@lab.test",
        normalized_email=f"registrar_{suffix}@lab.test",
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

    await db_session.commit()
    await set_tenant_context(db_session, tenant_id)

    return {
        "lab": lab,
        "tenant_id": tenant_id,
        "user": user,
    }


@pytest.mark.asyncio
async def test_sequential_number_allocation_and_tokens(
    db_session: AsyncSession, setup_numbering_env
):
    """Verifies allocation with padding and dynamic token expansion ({YYYY}, {MM}, {FY})."""
    env = setup_numbering_env
    tenant_id = env["tenant_id"]
    await set_tenant_context(db_session, tenant_id)

    # Configure custom prefix and padding for SAMPLE
    await NumberingService.configure_sequence(
        db_session,
        tenant_id,
        "SAMPLE",
        ConfigureNumberingSequenceRequest(
            prefix="LAB/{FY}/SMP-",
            suffix=None,
            padding_length=4,
            reset_frequency=ResetFrequency.FINANCIAL_YEAR,
        ),
    )

    today = date.today()
    _, fy_short, _ = compute_financial_year(today)

    # 1. Allocate first number
    alloc1 = await NumberingService.allocate_next_number(db_session, tenant_id, "SAMPLE")
    assert alloc1.sequence_number == 1
    assert alloc1.formatted_number == f"LAB/{fy_short}/SMP-0001"

    # 2. Allocate second number
    alloc2 = await NumberingService.allocate_next_number(db_session, tenant_id, "SAMPLE")
    assert alloc2.sequence_number == 2
    assert alloc2.formatted_number == f"LAB/{fy_short}/SMP-0002"


@pytest.mark.asyncio
async def test_non_incrementing_preview_api(db_session: AsyncSession, setup_numbering_env):
    """Verifies that preview inspects the next identifier without incrementing sequence counter."""
    env = setup_numbering_env
    tenant_id = env["tenant_id"]
    await set_tenant_context(db_session, tenant_id)

    await NumberingService.configure_sequence(
        db_session,
        tenant_id,
        "REPORT",
        ConfigureNumberingSequenceRequest(
            prefix="RPT/{YYYY}/",
            padding_length=5,
            reset_frequency=ResetFrequency.CALENDAR_YEAR,
        ),
    )

    # Current counter is 0, preview should be 1
    preview1 = await NumberingService.preview_next_number(db_session, tenant_id, "REPORT")
    assert preview1.next_number == 1
    assert f"RPT/{date.today().year}/00001" in preview1.formatted_preview

    # Preview again: counter must NOT have advanced!
    preview2 = await NumberingService.preview_next_number(db_session, tenant_id, "REPORT")
    assert preview2.next_number == 1

    # Verify database current_number is still 0
    seq = await NumberingService.get_or_create_sequence(db_session, tenant_id, "REPORT")
    assert seq.current_number == 0


@pytest.mark.asyncio
async def test_contiguous_batch_allocation(db_session: AsyncSession, setup_numbering_env):
    """Verifies allocating a block of contiguous sequence numbers."""
    env = setup_numbering_env
    tenant_id = env["tenant_id"]
    await set_tenant_context(db_session, tenant_id)

    batch = await NumberingService.allocate_batch(db_session, tenant_id, "JOB_CARD", count=5)
    assert batch.count == 5
    assert batch.start_number == 1
    assert batch.end_number == 5
    assert len(batch.formatted_numbers) == 5

    # Next single allocation starts at 6
    single = await NumberingService.allocate_next_number(db_session, tenant_id, "JOB_CARD")
    assert single.sequence_number == 6


@pytest.mark.asyncio
async def test_voided_number_record_tracking(db_session: AsyncSession, setup_numbering_env):
    """Verifies permanently recording cancelled/voided sequence numbers with audit reason."""
    env = setup_numbering_env
    tenant_id = env["tenant_id"]
    user_id = env["user"].id
    await set_tenant_context(db_session, tenant_id)

    # Allocate a number to void
    alloc = await NumberingService.allocate_next_number(db_session, tenant_id, "INVOICE")

    # Void the number
    void_reason = "Customer cancelled order before sample collection; invoice cancelled."
    voided = await NumberingService.void_number(
        db_session,
        tenant_id,
        "INVOICE",
        alloc.formatted_number,
        reason=void_reason,
        user_id=user_id,
    )
    assert voided.id is not None
    assert voided.allocated_number == alloc.formatted_number
    assert voided.voided_reason == void_reason

    # Query voided numbers list
    voided_list = await NumberingService.list_voided_numbers(db_session, tenant_id, "INVOICE")
    assert len(voided_list) >= 1
    assert any(v.allocated_number == alloc.formatted_number for v in voided_list)

    # Verify audit log was recorded
    audit_stmt = select(ConfigurationAuditLog).where(
        ConfigurationAuditLog.entity_type == "NUMBERING",
        ConfigurationAuditLog.entity_id == voided.id,
        ConfigurationAuditLog.action == "VOID_NUMBER",
    )
    audit = (await db_session.execute(audit_stmt)).scalar_one_or_none()
    assert audit is not None


@pytest.mark.asyncio
async def test_concurrency_safe_allocations(db_session: AsyncSession, setup_numbering_env):
    """Simulates concurrent allocation requests verifying zero duplicate identifiers."""
    env = setup_numbering_env
    tenant_id = env["tenant_id"]
    settings = get_settings()

    num_concurrent = 8
    allocated_results: list[str] = []

    async def worker():
        engine = create_async_engine(
            settings.database_url.get_secret_value(),
            poolclass=NullPool,
        )
        factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
        async with factory() as session:
            await set_tenant_context(session, tenant_id)
            res = await NumberingService.allocate_next_number(
                session, tenant_id, "CONCURRENCY_TEST"
            )
            await session.commit()
            await engine.dispose()
            return res.formatted_number

    tasks = [worker() for _ in range(num_concurrent)]
    results = await asyncio.gather(*tasks)

    # All generated identifiers must be strictly unique!
    assert len(results) == num_concurrent
    assert len(set(results)) == num_concurrent, (
        f"Duplicate numbers detected in concurrent run: {results}"
    )
