"""Part L9.5 Tests — Concurrency-Safe Financial Numbering, FY Rollover, Section Sequences & Financial Periods.

Verifies:
1. 200 concurrent gapless allocations yield strictly sequential numbers 1..200 with zero duplicates/gaps.
2. Transaction rollback leaves zero gaps in gapless sequence allocation.
3. FY rollover aligns cleanly with configured `financial_year_start_month` & laboratory timezone.
4. Optional section-specific sequence override falls back cleanly to tenant default when unset.
5. Financial period lifecycle: `generate-fy`, close workflow with closing summary, closed-period
   posting block (`ensure_date_in_open_period`), maker-checker & role-gated reopen + audit trail,
   and retention policy configuration hooks.
"""

from __future__ import annotations

import asyncio
import random
import uuid
from collections.abc import AsyncGenerator
from datetime import date

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.common.deps import get_db
from app.core.config import get_settings
from app.core.exceptions import ValidationError
from app.core.security.jwt import AUDIENCE_LAB, get_jwt_service
from app.infrastructure.db.engine import get_db_session
from app.infrastructure.db.rls import set_super_admin_context, set_tenant_context
from app.main import create_app
from app.modules.access_control.enums import PermissionAction, PermissionModule
from app.modules.access_control.models import Permission, Role, RolePermission, UserRole
from app.modules.billing.period_service import FinancialPeriodService
from app.modules.billing.seed_service import seed_billing_starters, seed_tenant_billing_defaults
from app.modules.configuration.models import ConfigurationAuditLog, LaboratoryOperationalSettings
from app.modules.configuration.numbering_schemas import NumberingEntityType
from app.modules.configuration.numbering_service import NumberingService
from app.modules.laboratories.models import Laboratory, LaboratoryType, Tenant
from app.modules.users.models import EmployeeProfile, LaboratorySection, User, UserTenantMembership

_RNG = random.Random(20261205)  # noqa: S311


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


async def _provision_period_lab(
    session: AsyncSession, *, fy_start_month: int = 4
) -> dict[str, object]:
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
        name=f"Period Lab {tag}",
        legal_name=f"Period Lab {tag} LLP",
        contact_number=f"+91{_dyn_digits(10)}",
        official_email=f"period_{tag}@example.local",
        address_line1=f"{_RNG.randint(1, 900)} Commerce Ave",
        city="Pune",
        state="Maharashtra",
        pincode=_dyn_digits(6),
        state_code="27",
    )
    session.add(lab)
    await session.flush()

    tenant = Tenant(laboratory_id=lab.id, slug=f"period-{tag}", is_active=True)
    session.add(tenant)
    await session.flush()

    session.add(
        LaboratoryOperationalSettings(
            tenant_id=tenant.id,
            laboratory_id=lab.id,
            timezone="Asia/Kolkata",
            date_format="YYYY-MM-DD",
            currency_code="INR",
            financial_year_start_month=fy_start_month,
        )
    )
    await seed_tenant_billing_defaults(session, tenant.id, include_inactive_tax_samples=False)

    # User 1: ACCOUNTS_MGR (can configure/request close & approve close, CANNOT approve reopen)
    acct_email = f"acct_{tag}@example.local"
    acct_user = User(
        email=acct_email, normalized_email=acct_email, password_hash="hash", is_active=True
    )
    session.add(acct_user)
    await session.flush()
    acct_mem = UserTenantMembership(
        user_id=acct_user.id,
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        status="ACTIVE",
        is_initial_admin=False,
        permission_version=1,
    )
    session.add(acct_mem)
    await session.flush()
    session.add(
        EmployeeProfile(
            tenant_id=tenant.id,
            membership_id=acct_mem.id,
            employee_id=f"EMP-ACCT-{tag}",
            full_name=f"Accountant {tag}",
            official_email=acct_email,
            mobile_number=f"+91{_dyn_digits(10)}",
        )
    )
    await _grant_role(
        session,
        tenant_id=tenant.id,
        membership_id=acct_mem.id,
        role_code="ACCOUNTS_MGR",
        perm_pairs=[
            (PermissionModule.BILLING.value, PermissionAction.VIEW.value),
            (PermissionModule.BILLING.value, PermissionAction.CONFIGURE.value),
            (PermissionModule.BILLING.value, PermissionAction.APPROVE.value),
            (PermissionModule.SETTINGS.value, PermissionAction.VIEW.value),
            (PermissionModule.SETTINGS.value, PermissionAction.EDIT.value),
            (PermissionModule.SETTINGS.value, PermissionAction.CREATE.value),
        ],
    )

    # User 2: LAB_DIRECTOR (can approve maker-checker reopen)
    dir_email = f"dir_{tag}@example.local"
    dir_user = User(
        email=dir_email, normalized_email=dir_email, password_hash="hash", is_active=True
    )
    session.add(dir_user)
    await session.flush()
    dir_mem = UserTenantMembership(
        user_id=dir_user.id,
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        status="ACTIVE",
        is_initial_admin=True,
        permission_version=1,
    )
    session.add(dir_mem)
    await session.flush()
    session.add(
        EmployeeProfile(
            tenant_id=tenant.id,
            membership_id=dir_mem.id,
            employee_id=f"EMP-DIR-{tag}",
            full_name=f"Director {tag}",
            official_email=dir_email,
            mobile_number=f"+91{_dyn_digits(10)}",
        )
    )
    await _grant_role(
        session,
        tenant_id=tenant.id,
        membership_id=dir_mem.id,
        role_code="LAB_DIRECTOR",
        perm_pairs=[
            (PermissionModule.BILLING.value, PermissionAction.VIEW.value),
            (PermissionModule.BILLING.value, PermissionAction.CONFIGURE.value),
            (PermissionModule.BILLING.value, PermissionAction.APPROVE.value),
        ],
    )

    jwt_svc = get_jwt_service()
    acct_token = jwt_svc.create_access_token(
        subject=str(acct_user.id),
        audience=AUDIENCE_LAB,
        tenant_id=tenant.id,
        membership_id=acct_mem.id,
        permission_version=1,
    )
    dir_token = jwt_svc.create_access_token(
        subject=str(dir_user.id),
        audience=AUDIENCE_LAB,
        tenant_id=tenant.id,
        membership_id=dir_mem.id,
        permission_version=1,
    )
    await session.commit()

    return {
        "tag": tag,
        "lab": lab,
        "tenant": tenant,
        "acct_user": acct_user,
        "dir_user": dir_user,
        "acct_headers": {"Authorization": f"Bearer {acct_token}"},
        "dir_headers": {"Authorization": f"Bearer {dir_token}"},
    }


@pytest.mark.asyncio
async def test_200_concurrent_gapless_allocations_and_rollback_safety(
    db_session: AsyncSession,
) -> None:
    ctx = await _provision_period_lab(db_session)
    tenant: Tenant = ctx["tenant"]  # type: ignore[assignment]
    settings = get_settings()
    engine = create_async_engine(
        settings.database_url.get_secret_value(), pool_size=25, max_overflow=30
    )
    factory = async_sessionmaker(
        bind=engine, class_=AsyncSession, autoflush=False, expire_on_commit=False
    )

    try:
        # 1. Verify rollback leaves ZERO gaps on gapless tax invoice numbering
        async with factory() as rollback_sess:
            await set_tenant_context(rollback_sess, tenant.id)
            rolled_alloc = await NumberingService.allocate_next_number(
                rollback_sess, tenant.id, NumberingEntityType.INVOICE.value
            )
            assert rolled_alloc.sequence_number == 1
            await rollback_sess.rollback()

        # First committed allocation must ALSO get sequence_number == 1 (zero gap!)
        async with factory() as verify_sess:
            await set_tenant_context(verify_sess, tenant.id)
            first_real = await NumberingService.allocate_next_number(
                verify_sess, tenant.id, NumberingEntityType.INVOICE.value
            )
            assert first_real.sequence_number == 1
            await verify_sess.commit()

        # 2. Fire 200 concurrent allocations bounded by a semaphore so pool stays healthy
        sem = asyncio.Semaphore(20)

        async def _worker() -> int:
            async with sem, factory() as worker_sess:
                await set_tenant_context(worker_sess, tenant.id)
                res = await NumberingService.allocate_next_number(
                    worker_sess, tenant.id, NumberingEntityType.INVOICE.value
                )
                await worker_sess.commit()
                return res.sequence_number

        nums = await asyncio.gather(*[_worker() for _ in range(200)])
        assert len(nums) == 200
        assert len(set(nums)) == 200
        assert sorted(nums) == list(range(2, 202))
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_fy_rollover_and_optional_section_sequences(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    # Configure lab with custom FY start month = 7 (July-June fiscal year)
    ctx = await _provision_period_lab(db_session, fy_start_month=7)
    tenant: Tenant = ctx["tenant"]  # type: ignore[assignment]
    lab: Laboratory = ctx["lab"]  # type: ignore[assignment]
    acct_headers = ctx["acct_headers"]  # type: ignore[assignment]
    tag = ctx["tag"]

    await set_super_admin_context(db_session, True)
    sec_mech = LaboratorySection(
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        name=f"Mechanical {tag}",
        code=f"MECH_{tag}",
    )
    sec_chem = LaboratorySection(
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        name=f"Chemical {tag}",
        code=f"CHEM_{tag}",
    )
    db_session.add_all([sec_mech, sec_chem])
    await db_session.commit()

    # Configure optional section-specific QUOTATION sequence for sec_mech via API
    cfg_resp = await client.put(
        f"/api/v1/lab/numbering/sequences/QUOTATION?section_id={sec_mech.id}",
        headers=acct_headers,
        json={
            "prefix": "MECH/QT/{FY}/",
            "padding_length": 4,
            "reset_frequency": "FINANCIAL_YEAR",
            "is_gapless": False,
        },
    )
    assert cfg_resp.status_code == 200, cfg_resp.text
    assert cfg_resp.json()["section_id"] == str(sec_mech.id)

    # June 30, 2026 belongs to FY 2025-26 when fy_start_month == 7
    await set_tenant_context(db_session, tenant.id)
    pre_roll = await NumberingService.allocate_next_number(
        db_session,
        tenant.id,
        NumberingEntityType.QUOTATION.value,
        section_id=sec_mech.id,
        as_of_date=date(2026, 6, 30),
    )
    assert pre_roll.formatted_number == "MECH/QT/25-26/0001"

    # July 1, 2026 rolls over into FY 2026-27 and resets counter to 0001
    post_roll = await NumberingService.allocate_next_number(
        db_session,
        tenant.id,
        NumberingEntityType.QUOTATION.value,
        section_id=sec_mech.id,
        as_of_date=date(2026, 7, 1),
    )
    assert post_roll.formatted_number == "MECH/QT/26-27/0001"

    # Unconfigured sec_chem cleanly falls back to tenant default QUOTATION sequence
    fallback_alloc = await NumberingService.allocate_next_number(
        db_session,
        tenant.id,
        NumberingEntityType.QUOTATION.value,
        section_id=sec_chem.id,
        as_of_date=date(2026, 7, 1),
    )
    assert fallback_alloc.formatted_number == "QT/26-27/0001"


@pytest.mark.asyncio
async def test_financial_periods_close_posting_block_reopen_and_retention(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    ctx = await _provision_period_lab(db_session, fy_start_month=4)
    tenant: Tenant = ctx["tenant"]  # type: ignore[assignment]
    acct_headers = ctx["acct_headers"]  # type: ignore[assignment]
    dir_headers = ctx["dir_headers"]  # type: ignore[assignment]

    # 1. Generate 12 monthly FY periods cleanly
    gen_resp = await client.post(
        "/api/v1/lab/billing/periods/generate-fy",
        headers=acct_headers,
        json={"anchor_date": "2026-05-15"},
    )
    assert gen_resp.status_code == 201, gen_resp.text
    periods = gen_resp.json()
    assert len(periods) == 12
    may_period = next(p for p in periods if p["period_code"] == "2026-05")
    assert may_period["financial_year_label"] == "2026-2027"
    assert may_period["status"] == "OPEN"

    # Posting check passes while OPEN
    await set_tenant_context(db_session, tenant.id)
    await FinancialPeriodService.ensure_date_in_open_period(
        db_session, tenant.id, date(2026, 5, 20), "INVOICE"
    )

    # 2. Request period close -> transitions to CLOSING_PENDING_APPROVAL with summary
    req_close = await client.post(
        f"/api/v1/lab/billing/periods/{may_period['id']}/request-close",
        headers=acct_headers,
        json={"reason": "Month-end books reconciled"},
    )
    assert req_close.status_code == 200, req_close.text
    assert req_close.json()["status"] == "CLOSING_PENDING_APPROVAL"
    assert req_close.json()["closing_summary_json"]["period_code"] == "2026-05"

    # Decide close -> CLOSED
    dec_close = await client.post(
        f"/api/v1/lab/billing/periods/{may_period['id']}/decide-close",
        headers=acct_headers,
        json={"decision": "APPROVED", "remarks": "Closing finalized"},
    )
    assert dec_close.status_code == 200, dec_close.text
    assert dec_close.json()["status"] == "CLOSED"

    # Posting inside CLOSED period is strictly blocked
    with pytest.raises(ValidationError, match="CLOSED"):
        await FinancialPeriodService.ensure_date_in_open_period(
            db_session, tenant.id, date(2026, 5, 20), "INVOICE"
        )

    # 3. Request reopen -> maker-checker + role gates enforced!
    req_reopen = await client.post(
        f"/api/v1/lab/billing/periods/{may_period['id']}/request-reopen",
        headers=acct_headers,
        json={"reason": "Late customer credit adjustment required"},
    )
    assert req_reopen.status_code == 200, req_reopen.text

    # Same user (requester) trying to self-approve reopen -> 403 Forbidden
    self_approve = await client.post(
        f"/api/v1/lab/billing/periods/{may_period['id']}/decide-reopen",
        headers=acct_headers,
        json={"decision": "APPROVED", "remarks": "Self approve attempt"},
    )
    assert self_approve.status_code == 403, self_approve.text

    # Distinct LAB_DIRECTOR approves reopen -> status returns to OPEN with audit trail
    dir_approve = await client.post(
        f"/api/v1/lab/billing/periods/{may_period['id']}/decide-reopen",
        headers=dir_headers,
        json={"decision": "APPROVED", "remarks": "Director authorized adjustment window"},
    )
    assert dir_approve.status_code == 200, dir_approve.text
    reopened_body = dir_approve.json()
    assert reopened_body["status"] == "OPEN"
    assert reopened_body["reopened_at"] is not None
    assert reopened_body["reopen_reason"] == "Late customer credit adjustment required"

    # Posting succeeds again once reopened
    await FinancialPeriodService.ensure_date_in_open_period(
        db_session, tenant.id, date(2026, 5, 20), "INVOICE"
    )

    # Audit log recorded reopen
    audit = await db_session.scalar(
        select(ConfigurationAuditLog).where(
            ConfigurationAuditLog.tenant_id == tenant.id,
            ConfigurationAuditLog.entity_type == "FINANCIAL_PERIOD",
            ConfigurationAuditLog.entity_id == uuid.UUID(may_period["id"]),
            ConfigurationAuditLog.action == "REOPEN_APPROVED",
        )
    )
    assert audit is not None

    # 4. Retention & backup policy configuration hooks
    get_ret = await client.get(
        "/api/v1/lab/billing/periods/retention-policy",
        headers=acct_headers,
    )
    assert get_ret.status_code == 200
    put_ret = await client.put(
        "/api/v1/lab/billing/periods/retention-policy",
        headers=acct_headers,
        json={
            "financial_records_retention_years": 10,
            "audit_log_retention_years": 12,
            "backup_frequency_hours": 12,
            "archive_before_purge": True,
            "auto_close_grace_days": 3,
        },
    )
    assert put_ret.status_code == 200
    assert put_ret.json()["financial_records_retention_years"] == 10
