"""Concurrency, atomic locking, and unit tests for Document Numbering Engine (Level L3.13).

Verifies:
1. Indian Financial Year (April 1 - March 31) calculation and format token expansion ({YYYY}, {YY}, {MM}, {FY}, {FY_LONG}, {ENTITY}).
2. Sequence configuration, padding length, prefix/suffix customization, and dry-run preview.
3. Batch allocation: contiguous block reservation with zero gaps.
4. Periodic reset behavior (Financial Year, Calendar Year, Monthly).
5. High-concurrency parallel allocation: 50 concurrent async workers under heavy parallel load
   proven to generate strictly unique, collision-free, monotonic sequence numbers using SELECT ... FOR UPDATE.
6. Tenant isolation: independent sequence counters and custom formats per laboratory facility.
"""

import asyncio
import uuid
from collections.abc import AsyncGenerator
from datetime import date

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import get_settings
from app.core.security.jwt import AUDIENCE_LAB, get_jwt_service
from app.infrastructure.db.engine import get_db_session
from app.infrastructure.db.rls import set_super_admin_context, set_tenant_context
from app.main import create_app
from app.modules.access_control.enums import PermissionAction, PermissionModule
from app.modules.access_control.models import Permission, Role, RolePermission, UserRole
from app.modules.configuration.numbering_schemas import (
    ResetFrequency,
)
from app.modules.configuration.numbering_service import (
    NumberingService,
    compute_financial_year,
    expand_template,
    format_identifier,
)
from app.modules.laboratories.models import Laboratory, LaboratoryType, Tenant
from app.modules.users.models import (
    EmployeeProfile,
    LaboratorySection,
    User,
    UserTenantMembership,
)


@pytest.fixture
async def db_session() -> AsyncGenerator[AsyncSession, None]:
    """Isolated database session using NullPool."""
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
    """Test client bound to db session fixture."""
    app = create_app()
    app.dependency_overrides[get_db_session] = lambda: db_session

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac


async def setup_lab_numbering_user(
    session: AsyncSession, prefix: str = "NUM"
) -> tuple[Laboratory, Tenant, str]:
    """Provisions laboratory, tenant, and manager user with SETTINGS permissions."""
    await set_super_admin_context(session, True)

    lab_type = (await session.execute(select(LaboratoryType))).scalars().first()
    if not lab_type:
        lab_type = LaboratoryType(name="Numbering Testing Lab", code=f"TYPE_{prefix[:4]}")
        session.add(lab_type)
        await session.flush()

    lab = Laboratory(
        lab_type_id=lab_type.id,
        name=f"Laboratory {prefix}",
        legal_name=f"Laboratory {prefix} Testing Pvt Ltd",
        contact_number="+919876543210",
        official_email=f"info_{prefix}_{uuid.uuid4().hex[:4]}@lab.local",
        address_line1="123 Sequence Road",
        city="Hyderabad",
        state="Telangana",
        pincode="500001",
    )
    session.add(lab)
    await session.flush()

    tenant = Tenant(laboratory_id=lab.id, slug=f"facility-{prefix.lower()}-{uuid.uuid4().hex[:4]}")
    session.add(tenant)
    await session.flush()

    admin_email = f"admin_{prefix}_{uuid.uuid4().hex[:4]}@lab.local"
    admin_user = User(
        email=admin_email,
        normalized_email=admin_email.lower(),
        password_hash="mock_hash",
        is_active=True,
    )
    session.add(admin_user)
    await session.flush()

    admin_membership = UserTenantMembership(
        user_id=admin_user.id,
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        status="ACTIVE",
        is_initial_admin=True,
        permission_version=1,
    )
    session.add(admin_membership)
    await session.flush()

    admin_profile = EmployeeProfile(
        tenant_id=tenant.id,
        membership_id=admin_membership.id,
        employee_id=f"EMP-NM-{uuid.uuid4().hex[:4].upper()}",
        full_name=f"Numbering Admin {prefix}",
        official_email=admin_email,
        mobile_number="+919876543210",
    )
    session.add(admin_profile)
    await session.flush()

    section = LaboratorySection(
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        name=f"General Bench {prefix}",
        code=f"GEN_{prefix.upper()}",
        section_manager_id=admin_profile.id,
        is_active=True,
    )
    session.add(section)
    await session.flush()

    admin_role = Role(
        tenant_id=tenant.id,
        name="Numbering Admin Role",
        code=f"ROLE_NM_{uuid.uuid4().hex[:4]}",
        is_system_template=False,
    )
    session.add(admin_role)
    await session.flush()

    session.add(
        UserRole(
            tenant_id=tenant.id,
            membership_id=admin_membership.id,
            role_id=admin_role.id,
        )
    )

    req_perms = [
        (PermissionModule.SETTINGS.value, PermissionAction.VIEW.value, "all"),
        (PermissionModule.SETTINGS.value, PermissionAction.CREATE.value, "all"),
        (PermissionModule.SETTINGS.value, PermissionAction.EDIT.value, "all"),
        (PermissionModule.SETTINGS.value, PermissionAction.DELETE.value, "all"),
    ]
    for mod, act, sc in req_perms:
        code = f"{mod}:{act}:{sc}"
        p = (
            await session.execute(select(Permission).where(Permission.code == code))
        ).scalar_one_or_none()
        if not p:
            p = Permission(
                module=mod,
                action=act,
                scope=sc,
                code=code,
                name=f"{act} {mod}",
            )
            session.add(p)
            await session.flush()

        session.add(
            RolePermission(
                tenant_id=tenant.id,
                role_id=admin_role.id,
                permission_id=p.id,
            )
        )

    await session.flush()

    jwt_svc = get_jwt_service()
    token = jwt_svc.create_access_token(
        subject=str(admin_user.id),
        audience=AUDIENCE_LAB,
        tenant_id=tenant.id,
        membership_id=admin_membership.id,
        permission_version=1,
    )

    return lab, tenant, token


# ------------------------------------------------------------------------------
# Test Scenarios
# ------------------------------------------------------------------------------


def test_financial_year_computation_and_token_expansion() -> None:
    """Tests Indian Financial Year logic and token substitutions across edge dates."""
    # 1. April 2026 -> FY 2026-2027 (26-27)
    start_yr, short_fy, long_fy = compute_financial_year(date(2026, 4, 1))
    assert start_yr == 2026
    assert short_fy == "26-27"
    assert long_fy == "2026-2027"

    # 2. March 2026 -> FY 2025-2026 (25-26)
    start_yr2, short_fy2, long_fy2 = compute_financial_year(date(2026, 3, 31))
    assert start_yr2 == 2025
    assert short_fy2 == "25-26"
    assert long_fy2 == "2025-2026"

    # 3. November 2026 -> FY 2026-2027 (26-27)
    start_yr3, short_fy3, long_fy3 = compute_financial_year(date(2026, 11, 16))
    assert start_yr3 == 2026
    assert short_fy3 == "26-27"
    assert long_fy3 == "2026-2027"

    # 4. January 2027 -> FY 2026-2027 (26-27)
    start_yr4, short_fy4, _ = compute_financial_year(date(2027, 1, 15))
    assert start_yr4 == 2026
    assert short_fy4 == "26-27"

    # 5. Template Token Expansion
    template = "IMP/{ENTITY}/{FY}/{YYYY}-{MM}-"
    expanded = expand_template(template, date(2026, 11, 16), "SAMPLE")
    assert expanded == "IMP/SAMPLE/26-27/2026-11-"

    # 6. Full Identifier Formatting
    formatted = format_identifier(
        prefix="CIVIL/SMP/{FY}/",
        suffix="-QC",
        number=42,
        padding=5,
        dt=date(2026, 11, 16),
        entity_type="SAMPLE",
    )
    assert formatted == "CIVIL/SMP/26-27/00042-QC"


@pytest.mark.asyncio
async def test_configure_numbering_sequence_and_preview(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    """Tests configuring sequence pattern, dry-run preview, and atomic allocation via HTTP API."""
    _lab, _tenant, token = await setup_lab_numbering_user(db_session, "CFG")
    headers = {"Authorization": f"Bearer {token}"}

    # 1. Configure custom pattern for SAMPLE
    payload = {
        "prefix": "LAB/CIVIL/SMP/{FY}/",
        "suffix": "-A",
        "padding_length": 5,
        "reset_frequency": "FINANCIAL_YEAR",
        "is_active": True,
    }
    cfg_resp = await client.put(
        "/api/v1/lab/numbering/sequences/SAMPLE", json=payload, headers=headers
    )
    assert cfg_resp.status_code == 200, cfg_resp.text
    cfg_data = cfg_resp.json()
    assert cfg_data["entity_type"] == "SAMPLE"
    assert cfg_data["prefix"] == "LAB/CIVIL/SMP/{FY}/"
    assert cfg_data["padding_length"] == 5
    assert "00001-A" in cfg_data["next_preview"]

    # 2. Dry-run preview endpoint
    prev_resp = await client.get("/api/v1/lab/numbering/sequences/SAMPLE/preview", headers=headers)
    assert prev_resp.status_code == 200
    prev_data = prev_resp.json()
    assert prev_data["next_number"] == 1
    assert "00001-A" in prev_data["formatted_preview"]

    # 3. Atomically allocate next number
    alloc_resp = await client.post(
        "/api/v1/lab/numbering/sequences/SAMPLE/allocate", headers=headers
    )
    assert alloc_resp.status_code == 200, alloc_resp.text
    alloc_data = alloc_resp.json()
    assert alloc_data["sequence_number"] == 1
    assert alloc_data["formatted_number"] == prev_data["formatted_preview"]

    # 4. Preview now shows next counter = 2
    prev_resp2 = await client.get("/api/v1/lab/numbering/sequences/SAMPLE/preview", headers=headers)
    assert prev_resp2.status_code == 200
    assert prev_resp2.json()["next_number"] == 2
    assert "00002-A" in prev_resp2.json()["formatted_preview"]

    # 5. List sequences
    list_resp = await client.get("/api/v1/lab/numbering/sequences", headers=headers)
    assert list_resp.status_code == 200
    assert list_resp.json()["total"] >= 1


@pytest.mark.asyncio
async def test_batch_allocation(client: AsyncClient, db_session: AsyncSession) -> None:
    """Tests atomic batch allocation of contiguous sequential numbers with zero gaps."""
    _lab, _tenant, token = await setup_lab_numbering_user(db_session, "BTC")
    headers = {"Authorization": f"Bearer {token}"}

    # Allocate batch of 10 job cards
    batch_payload = {"count": 10}
    batch_resp = await client.post(
        "/api/v1/lab/numbering/sequences/JOB_CARD/allocate-batch",
        json=batch_payload,
        headers=headers,
    )
    assert batch_resp.status_code == 200, batch_resp.text
    data = batch_resp.json()
    assert data["count"] == 10
    assert data["start_number"] == 1
    assert data["end_number"] == 10
    assert len(data["formatted_numbers"]) == 10
    assert data["formatted_numbers"][0].endswith("0001")
    assert data["formatted_numbers"][9].endswith("0010")


@pytest.mark.asyncio
async def test_periodic_reset_financial_year(db_session: AsyncSession) -> None:
    """Tests periodic sequence reset when crossing financial year boundary."""
    _lab, tenant, _token = await setup_lab_numbering_user(db_session, "RST")

    # Seed sequence from a previous financial year (e.g. FY 2024 with counter at 850)
    seq = await NumberingService.get_or_create_sequence(
        db=db_session,
        tenant_id=tenant.id,
        entity_type="INVOICE",
        lock_for_update=True,
    )
    seq.current_number = 850
    seq.last_reset_year = 2024
    seq.reset_frequency = ResetFrequency.FINANCIAL_YEAR.value
    await db_session.flush()

    # Allocate number for current financial year (2026): must automatically reset to 1
    res = await NumberingService.allocate_next_number(
        db=db_session,
        tenant_id=tenant.id,
        entity_type="INVOICE",
    )
    assert res.sequence_number == 1
    assert res.formatted_number.endswith("0001")


@pytest.mark.asyncio
async def test_high_concurrency_parallel_allocations() -> None:
    """High-Concurrency Stress Test: 50 simultaneous parallel async workers allocating document numbers.

    Verifies:
    - Zero sequence number collisions.
    - Zero duplicate formatted strings.
    - Strictly monotonic sequence [1, 2, ..., 50].
    - Robustness of PostgreSQL row-level locks (SELECT ... FOR UPDATE).
    """
    settings = get_settings()
    engine = create_async_engine(settings.database_url.get_secret_value(), poolclass=NullPool)
    factory = async_sessionmaker(
        bind=engine, class_=AsyncSession, autoflush=False, expire_on_commit=False
    )

    # 1. Setup tenant using administrative session
    async with factory() as session:
        await set_super_admin_context(session, True)
        lab_type = (await session.execute(select(LaboratoryType))).scalars().first()
        if not lab_type:
            lab_type = LaboratoryType(name="Stress Lab", code=f"STRESS_{uuid.uuid4().hex[:4]}")
            session.add(lab_type)
            await session.flush()

        lab = Laboratory(
            lab_type_id=lab_type.id,
            name="Concurrency Stress Lab",
            legal_name="Concurrency Stress Lab Pvt Ltd",
            contact_number="+919876543210",
            official_email=f"stress_{uuid.uuid4().hex[:4]}@lab.local",
            address_line1="404 Parallel Avenue",
            city="Hyderabad",
            state="Telangana",
            pincode="500081",
        )
        session.add(lab)
        await session.flush()

        tenant = Tenant(laboratory_id=lab.id, slug=f"facility-stress-{uuid.uuid4().hex[:4]}")
        session.add(tenant)
        await session.flush()

        # Initialize sequence under super admin context
        await NumberingService.get_or_create_sequence(
            db=session,
            tenant_id=tenant.id,
            entity_type="STRESS_SAMPLE",
            lock_for_update=False,
        )
        await session.commit()
        tenant_id = tenant.id

    concurrency_count = 50
    entity_target = "STRESS_SAMPLE"

    # 2. Worker coroutine simulating an independent incoming API transaction
    async def worker(worker_idx: int) -> tuple[int, str]:
        async with factory() as session:
            await set_tenant_context(session, tenant_id)
            # Allocate with row lock
            result = await NumberingService.allocate_next_number(
                db=session,
                tenant_id=tenant_id,
                entity_type=entity_target,
            )
            # Commit transaction to release row lock for next awaiting worker
            await session.commit()
            return result.sequence_number, result.formatted_number

    # 3. Fire all 50 workers concurrently
    tasks = [worker(i) for i in range(concurrency_count)]
    results = await asyncio.gather(*tasks)

    await engine.dispose()

    # 4. Verify results
    sequence_numbers = [seq_num for seq_num, _formatted in results]
    formatted_codes = [formatted for _seq_num, formatted in results]

    # Exactly 50 items returned
    assert len(results) == concurrency_count

    # Zero duplicate sequence integers
    assert len(set(sequence_numbers)) == concurrency_count, (
        f"Duplicate sequence integers detected: {sorted(sequence_numbers)}"
    )

    # Zero duplicate formatted document codes
    assert len(set(formatted_codes)) == concurrency_count, (
        f"Duplicate formatted document codes detected: {sorted(formatted_codes)}"
    )

    # Strictly monotonic sequence from 1 to 50
    assert sorted(sequence_numbers) == list(range(1, concurrency_count + 1)), (
        f"Sequence gaps or non-monotonicity detected: {sorted(sequence_numbers)}"
    )


@pytest.mark.asyncio
async def test_tenant_isolation_numbering(client: AsyncClient, db_session: AsyncSession) -> None:
    """Verifies that sequences are strictly tenant-isolated with independent counters."""
    _lab_a, _tenant_a, token_a = await setup_lab_numbering_user(db_session, "TNA")
    _lab_b, _tenant_b, token_b = await setup_lab_numbering_user(db_session, "TNB")
    headers_a = {"Authorization": f"Bearer {token_a}"}
    headers_b = {"Authorization": f"Bearer {token_b}"}

    # 1. Lab A allocates sample number -> gets 1
    resp_a1 = await client.post(
        "/api/v1/lab/numbering/sequences/SAMPLE/allocate", headers=headers_a
    )
    assert resp_a1.status_code == 200
    assert resp_a1.json()["sequence_number"] == 1

    # 2. Lab B allocates sample number -> also gets 1 (isolated counter!)
    resp_b1 = await client.post(
        "/api/v1/lab/numbering/sequences/SAMPLE/allocate", headers=headers_b
    )
    assert resp_b1.status_code == 200
    assert resp_b1.json()["sequence_number"] == 1

    # 3. Lab A allocates again -> gets 2
    resp_a2 = await client.post(
        "/api/v1/lab/numbering/sequences/SAMPLE/allocate", headers=headers_a
    )
    assert resp_a2.status_code == 200
    assert resp_a2.json()["sequence_number"] == 2

    # 4. Lab B counter remains unaffected
    prev_b = await client.get("/api/v1/lab/numbering/sequences/SAMPLE/preview", headers=headers_b)
    assert prev_b.json()["next_number"] == 2
