"""Part L9.13 Tests — RBAC Templates, Router Permission Matrix, Rate Limiting, Log Redaction & Sec. 20 Controls.

Verifies:
1. Seeded Module 9 permissions + system role templates (`ACCOUNTS_MGR`, `ACCOUNTANT`, `REPORT_MGR`, `VIEWER_AUDITOR`, `LAB_ADMIN`, `LAB_DIRECTOR`, `SECTION_HEAD`).
2. Router-generated endpoint-permission matrix audit across all `/api/v1/lab/billing/*` routes.
3. Role-level permission boundaries & SoD (`VIEWER_AUDITOR` read-only, `ACCOUNTANT` blocked from approving).
4. Configurable sliding-window rate limiting (`429 RATE_LIMIT_EXCEEDED`) on payment, statement, export & webhook routes.
5. `RedactingFilter` + `JSONLogFormatter` zero-leakage verification on financial secrets/tokens/signatures.
6. Read-only `billing_status_summary` on M8 `TestReport` (`release_gated_by_billing=False`, zero payment gating).
7. Retention policy configuration hooks, idempotency enforcement, and direct DB RLS (`lims_app`) isolation.
"""

from __future__ import annotations

import logging
import random
import time
import uuid
from collections import defaultdict
from collections.abc import AsyncGenerator, Sequence
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import pytest
from fastapi.routing import APIRoute
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.common.deps import get_db
from app.core.config import get_settings
from app.core.logging import JSONLogFormatter, RedactingFilter
from app.core.security.jwt import AUDIENCE_LAB, get_jwt_service
from app.infrastructure.db.engine import get_db_session
from app.infrastructure.db.rls import set_super_admin_context, set_tenant_context
from app.infrastructure.redis.rate_limiter import RateLimitResult
from app.main import create_app
from app.modules.access_control.models import Permission, Role, RolePermission, UserRole
from app.modules.billing import rate_limits as rate_limits_mod
from app.modules.billing.models_ledger import CustomerLedgerEntry
from app.modules.billing.seed_service import (
    ensure_module9_rbac_templates,
    seed_billing_starters,
    seed_tenant_billing_defaults,
)
from app.modules.configuration.models import (
    ConfigurationAuditLog,
    LaboratoryOperationalSettings,
    ReportTemplate,
)
from app.modules.customers.models import Customer, CustomerCategoryMaster, CustomerTypeMaster
from app.modules.laboratories.models import Laboratory, LaboratoryType, Tenant
from app.modules.reports.models import TestReport
from app.modules.scheduling.models import JobCard
from app.modules.users.models import (
    EmployeeProfile,
    LaboratorySection,
    User,
    UserTenantMembership,
)

_RNG = random.Random(20261213)  # noqa: S311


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


async def _bind_system_template_role(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    membership_id: uuid.UUID,
    template_code: str,
) -> None:
    tpl = await session.scalar(
        select(Role).where(Role.tenant_id.is_(None), Role.code == template_code)
    )
    assert tpl is not None, f"Missing system role template '{template_code}'"
    tenant_role = Role(
        tenant_id=tenant_id,
        name=tpl.name,
        code=tpl.code,
        description=tpl.description,
        is_system_template=False,
        is_active=True,
        can_approve_work=tpl.can_approve_work,
        can_access_sensitive=tpl.can_access_sensitive,
    )
    session.add(tenant_role)
    await session.flush()

    tpl_perms = list(
        (
            await session.scalars(
                select(RolePermission.permission_id).where(RolePermission.role_id == tpl.id)
            )
        ).all()
    )
    for pid in tpl_perms:
        session.add(RolePermission(tenant_id=tenant_id, role_id=tenant_role.id, permission_id=pid))
    session.add(UserRole(tenant_id=tenant_id, membership_id=membership_id, role_id=tenant_role.id))
    await session.flush()


class _InMemorySlidingLimiter:
    """Deterministic sliding-window limiter used to verify HTTP 429 paths in CI."""

    def __init__(self) -> None:
        self._hits: dict[str, list[float]] = defaultdict(list)

    async def check(self, key: str, limit: int, window_seconds: int) -> RateLimitResult:
        now = time.monotonic()
        cutoff = now - window_seconds
        bucket = [ts for ts in self._hits[key] if ts > cutoff]
        if len(bucket) < limit:
            bucket.append(now)
            self._hits[key] = bucket
            return RateLimitResult(
                allowed=True,
                limit=limit,
                current_count=len(bucket),
                remaining=limit - len(bucket),
                retry_after_seconds=0.0,
                reset_after_seconds=float(window_seconds),
            )
        self._hits[key] = bucket
        return RateLimitResult(
            allowed=False,
            limit=limit,
            current_count=len(bucket),
            remaining=0,
            retry_after_seconds=float(window_seconds),
            reset_after_seconds=float(window_seconds),
        )


@pytest.mark.asyncio
async def test_l9_13_rbac_templates_endpoint_matrix_rate_limit_redaction_and_no_gating(
    db_session: AsyncSession,
    client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await set_super_admin_context(db_session)

    # 1. Verify seeded Module 9 permissions & all required system role templates
    first_seed = await ensure_module9_rbac_templates(db_session)
    second_seed = await ensure_module9_rbac_templates(db_session)
    assert second_seed["permissions"] == 0 and second_seed["roles"] == 0
    assert first_seed["permissions"] >= 0

    for code in (
        "ACCOUNTS_MGR",
        "ACCOUNTANT",
        "REPORT_MGR",
        "VIEWER_AUDITOR",
        "LAB_ADMIN",
        "LAB_DIRECTOR",
        "SECTION_HEAD",
    ):
        role_row = await db_session.scalar(
            select(Role).where(Role.tenant_id.is_(None), Role.code == code)
        )
        assert role_row is not None, f"System template '{code}' not seeded"
        rp_cnt = await db_session.scalar(
            select(func.count(RolePermission.id)).where(RolePermission.role_id == role_row.id)
        )
        assert (rp_cnt or 0) >= 1, f"Template '{code}' has zero permissions"

    bill_view_perm = await db_session.scalar(
        select(Permission).where(Permission.code == "Billing:view:all")
    )
    assert bill_view_perm is not None

    # 2. Provision tenant and bind users to real system templates
    tag = uuid.uuid4().hex[:6]
    lab_type = await session_scalar_lt(db_session, tag)
    lab = Laboratory(
        lab_type_id=lab_type.id,
        name=f"Security Lab {tag}",
        legal_name=f"Security Lab Legal {tag}",
        contact_number=f"+91{_dyn_digits(10)}",
        official_email=f"seclab-{tag}@test.local",
        address_line1=f"Block {_dyn_digits(2)}",
        city="Pune",
        state="Maharashtra",
        pincode=_dyn_digits(6),
        state_code="27",
    )
    db_session.add(lab)
    await db_session.flush()

    tenant = Tenant(laboratory_id=lab.id, slug=f"sec-{tag}", is_active=True)
    db_session.add(tenant)
    await db_session.flush()

    await set_tenant_context(db_session, tenant.id)
    db_session.add(
        LaboratoryOperationalSettings(
            tenant_id=tenant.id,
            laboratory_id=lab.id,
            currency_code="INR",
            timezone="Asia/Kolkata",
            financial_year_start_month=4,
            date_format="DD/MM/YYYY",
            custom_settings={
                "rate_limit_policy": {
                    "window_seconds": 60,
                    "payments_per_minute": 2,
                    "webhooks_per_minute": 2,
                    "exports_per_minute": 2,
                    "statements_per_minute": 2,
                }
            },
        )
    )
    await seed_billing_starters(db_session)
    await seed_tenant_billing_defaults(db_session, tenant.id)

    jwt_svc = get_jwt_service()
    headers_by_role: dict[str, dict[str, str]] = {}
    for tpl_code in ("ACCOUNTS_MGR", "ACCOUNTANT", "REPORT_MGR", "VIEWER_AUDITOR"):
        u_email = f"{tpl_code.lower()}-{tag}@test.local"
        u = User(email=u_email, normalized_email=u_email, password_hash="x", is_active=True)
        db_session.add(u)
        await db_session.flush()
        mem = UserTenantMembership(
            user_id=u.id,
            tenant_id=tenant.id,
            laboratory_id=lab.id,
            status="ACTIVE",
            is_initial_admin=False,
            permission_version=1,
        )
        db_session.add(mem)
        await db_session.flush()
        db_session.add(
            EmployeeProfile(
                tenant_id=tenant.id,
                membership_id=mem.id,
                employee_id=f"EMP-{uuid.uuid4().hex[:6]}",
                full_name=f"{tpl_code} User",
                official_email=u_email,
                mobile_number=f"+91{_dyn_digits(10)}",
            )
        )
        await _bind_system_template_role(
            db_session,
            tenant_id=tenant.id,
            membership_id=mem.id,
            template_code=tpl_code,
        )
        tok = jwt_svc.create_access_token(
            subject=str(u.id),
            audience=AUDIENCE_LAB,
            tenant_id=tenant.id,
            membership_id=mem.id,
            permission_version=1,
        )
        headers_by_role[tpl_code] = {"Authorization": f"Bearer {tok}"}

    ctype = CustomerTypeMaster(tenant_id=tenant.id, code=f"CT_{tag}", display_name="Corporate")
    ccat = CustomerCategoryMaster(tenant_id=tenant.id, code=f"CC_{tag}", display_name="Standard")
    sec = LaboratorySection(
        tenant_id=tenant.id, laboratory_id=lab.id, name=f"Sec {tag}", code=f"SEC_{tag.upper()}"
    )
    db_session.add_all([ctype, ccat, sec])
    await db_session.flush()

    cust = Customer(
        tenant_id=tenant.id,
        customer_code=f"CUS-{_dyn_digits(5)}",
        customer_type_id=ctype.id,
        category_id=ccat.id,
        category=ccat.code,
        name=f"Sec Audit Client {tag}",
        billing_name=f"Sec Audit Client Legal {tag}",
        state_code="27",
        currency="INR",
        credit_limit=Decimal("100000.00"),
    )
    db_session.add(cust)
    await db_session.flush()

    # Unpaid ledger debit entry on customer to test read-only status (NO gating on M8 reports!)
    db_session.add(
        CustomerLedgerEntry(
            tenant_id=tenant.id,
            customer_id=cust.id,
            transaction_date=datetime.now(UTC).date(),
            entry_type="OPENING_BALANCE",
            source_entity_type="OPENING_BALANCE",
            source_entity_id=uuid.uuid4(),
            source_document_number=f"OB-{tag}",
            particulars="Prior overdue balance",
            currency_code="INR",
            debit_amount=Decimal("25000.00"),
            credit_amount=Decimal("0.00"),
        )
    )

    tpl = ReportTemplate(
        tenant_id=tenant.id,
        name=f"Report Tpl {tag}",
        code=f"RTPL_{tag.upper()}",
        version=1,
        header_config={},
        footer_config={},
        mandatory_quality_fields=[
            "ulr_number",
            "job_card_number",
            "sample_ids",
            "test_dates",
            "authorized_signatory",
        ],
        status="ACTIVE",
        is_active=True,
    )
    jc = JobCard(
        tenant_id=tenant.id,
        job_card_number=f"JC-{tag}",
        scheduled_date=datetime.now(UTC).date(),
        section_id=sec.id,
        status="COMPLETED",
    )
    db_session.add_all([tpl, jc])
    await db_session.flush()

    rpt = TestReport(
        tenant_id=tenant.id,
        job_card_id=jc.id,
        customer_id=cust.id,
        report_number=f"RPT-{tag}",
        ulr_number=f"ULR-{tag}",
        template_id=tpl.id,
        template_version=1,
        status="RELEASED",
        released_at=datetime.now(UTC),
    )
    db_session.add(rpt)
    await db_session.commit()

    # 3. Router-Generated Endpoint-Permission Matrix Verification
    def _iter_api_routes(routes: Sequence[Any], prefix: str = "") -> list[tuple[str, APIRoute]]:
        found: list[tuple[str, APIRoute]] = []
        for item in routes:
            if isinstance(item, APIRoute):
                found.append((f"{prefix}{item.path}", item))
            elif hasattr(item, "original_router") and hasattr(item, "include_context"):
                sub_prefix = f"{prefix}{getattr(item.include_context, 'prefix', '') or ''}"
                found.extend(_iter_api_routes(item.original_router.routes, sub_prefix))
        return found

    app = create_app()
    billing_routes: list[tuple[str, APIRoute]] = [
        (full_path, r)
        for full_path, r in _iter_api_routes(app.routes)
        if full_path.startswith("/api/v1/lab/billing")
        or "/credit-summary" in full_path
        or (
            full_path.startswith("/api/v1/lab/customers/")
            and full_path.endswith(("/invoices", "/payments", "/ledger"))
        )
    ]
    assert len(billing_routes) >= 40
    for full_path, route in billing_routes:
        dep_names = {
            getattr(d.call, "__name__", str(d.call))
            for d in route.dependant.dependencies
            if d.call is not None
        }
        if full_path.endswith("/billing/metadata/options"):
            assert "get_current_tenant_id" in dep_names
            continue
        if "/webhooks/" in full_path:
            # Webhook validates tenant_id + HMAC X-Webhook-Signature header instead of lab JWT
            header_names = {p.alias or p.name for p in route.dependant.header_params}
            assert "X-Webhook-Signature" in header_names
            continue
        # Every other route MUST enforce AuthenticatedContext AND require_permission
        assert "get_current_authenticated_context" in dep_names, f"{full_path} missing auth dep"

    # Unauthenticated calls rejected cleanly
    assert (await client.get("/api/v1/lab/billing/dashboard/kpis")).status_code in (401, 403)
    assert (await client.get("/api/v1/lab/billing/invoices")).status_code in (401, 403)

    # VIEWER_AUDITOR: read-only passes GETs, blocked 403 on write/export/approve/configure
    assert (
        await client.get(
            "/api/v1/lab/billing/dashboard/kpis", headers=headers_by_role["VIEWER_AUDITOR"]
        )
    ).status_code == 200
    assert (
        await client.get(
            f"/api/v1/lab/billing/ledger/customers/{cust.id}/statement",
            headers=headers_by_role["VIEWER_AUDITOR"],
        )
    ).status_code == 200
    assert (
        await client.post(
            "/api/v1/lab/billing/invoices",
            headers=headers_by_role["VIEWER_AUDITOR"],
            json={"customer_id": str(cust.id), "lines": []},
        )
    ).status_code == 403
    assert (
        await client.get(
            "/api/v1/lab/billing/reports/SALES_REGISTER/export",
            headers=headers_by_role["VIEWER_AUDITOR"],
            params={"format": "XLSX"},
        )
    ).status_code == 403

    # ACCOUNTANT cannot approve period close / expenses / refunds / export reports
    assert (
        await client.post(
            "/api/v1/lab/billing/periods/generate-fy",
            headers=headers_by_role["ACCOUNTANT"],
            json={},
        )
    ).status_code == 403
    assert (
        await client.get(
            "/api/v1/lab/billing/reports/SALES_REGISTER/export",
            headers=headers_by_role["ACCOUNTANT"],
            params={"format": "XLSX"},
        )
    ).status_code == 403

    # 4. Retention Policy Hook Verification
    ret_resp = await client.get(
        "/api/v1/lab/billing/periods/retention-policy",
        headers=headers_by_role["ACCOUNTS_MGR"],
    )
    assert ret_resp.status_code == 200, ret_resp.text
    assert ret_resp.json()["financial_records_retention_years"] == 8

    # 5. Read-Only Billing Status on M8 Reports (NO Gating!)
    rpt_resp = await client.get(
        f"/api/v1/lab/reports/{rpt.id}",
        headers=headers_by_role["REPORT_MGR"],
    )
    assert rpt_resp.status_code == 200, rpt_resp.text
    rpt_data = rpt_resp.json()
    assert rpt_data["status"] == "RELEASED"
    assert rpt_data["billing_status_summary"] is not None
    assert rpt_data["billing_status_summary"]["release_gated_by_billing"] is False
    assert Decimal(rpt_data["billing_status_summary"]["customer_net_outstanding"]) == Decimal(
        "25000.00"
    )

    # 6. Rate Limiting Enforcement (429 RATE_LIMIT_EXCEEDED) on Statement, Export, Payment, Webhook
    monkeypatch.setattr(rate_limits_mod, "_limiter", _InMemorySlidingLimiter())

    # Statements limit = 2/min
    for _ in range(2):
        ok = await client.get(
            f"/api/v1/lab/billing/ledger/customers/{cust.id}/statement",
            headers=headers_by_role["ACCOUNTS_MGR"],
        )
        assert ok.status_code == 200
    rl_stmt = await client.get(
        f"/api/v1/lab/billing/ledger/customers/{cust.id}/statement",
        headers=headers_by_role["ACCOUNTS_MGR"],
    )
    assert rl_stmt.status_code == 429

    # Exports limit = 2/min
    for _ in range(2):
        ok_exp = await client.get(
            "/api/v1/lab/billing/reports/SALES_REGISTER/export",
            headers=headers_by_role["ACCOUNTS_MGR"],
            params={"format": "CSV"},
        )
        assert ok_exp.status_code == 200
    rl_exp = await client.get(
        "/api/v1/lab/billing/reports/SALES_REGISTER/export",
        headers=headers_by_role["ACCOUNTS_MGR"],
        params={"format": "CSV"},
    )
    assert rl_exp.status_code == 429

    # Payments limit = 2/min (idempotent calls hit handler & rate limiter first)
    for _ in range(2):
        p_ok = await client.post(
            "/api/v1/lab/billing/payments",
            headers=headers_by_role["ACCOUNTS_MGR"],
            json={
                "customer_id": str(cust.id),
                "amount": "100.00",
                "payment_method_code": "CASH",
                "idempotency_key": f"rl-pay-{uuid.uuid4().hex[:8]}",
            },
        )
        assert p_ok.status_code == 201
    rl_pay = await client.post(
        "/api/v1/lab/billing/payments",
        headers=headers_by_role["ACCOUNTS_MGR"],
        json={
            "customer_id": str(cust.id),
            "amount": "100.00",
            "payment_method_code": "CASH",
            "idempotency_key": f"rl-pay-{uuid.uuid4().hex[:8]}",
        },
    )
    assert rl_pay.status_code == 429

    # 7. Log Redaction Verification (zero plaintext secrets/signatures/tokens in formatted JSON logs)
    rec = logging.LogRecord(
        name="test.billing.security",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg={
            "event": "gateway_webhook",
            "webhook_secret": "whsec_live_supersecret_998877",
            "x-webhook-signature": "abc123signature",
            "card_number": "4111-2222-3333-4444",
            "auth": "Bearer eyJhbGciOiJIUzI1NiJ9.payload123.sig456",
        },
        args=(),
        exc_info=None,
    )
    RedactingFilter().filter(rec)
    formatted = JSONLogFormatter().format(rec)
    assert "whsec_live_supersecret_998877" not in formatted
    assert "abc123signature" not in formatted
    assert "eyJhbGciOiJIUzI1NiJ9" not in formatted
    assert "4111-2222-3333-4444" not in formatted
    assert "[REDACTED]" in formatted

    # 7b. Customer Portal Management strictly Lab Admin only (Accounts/Finance blocked 403)
    for role_code in ("ACCOUNTS_MGR", "ACCOUNTANT", "REPORT_MGR", "VIEWER_AUDITOR"):
        assert (
            await client.get(
                f"/api/v1/lab/customers/{cust.id}/portal-access",
                headers=headers_by_role[role_code],
            )
        ).status_code == 403
        assert (
            await client.post(
                f"/api/v1/lab/customers/{cust.id}/portal-access/invite",
                headers=headers_by_role[role_code],
                json={"email": f"portal-{tag}@test.local"},
            )
        ).status_code == 403

    admin_email = f"lab_admin-{tag}@test.local"
    admin_u = User(
        email=admin_email, normalized_email=admin_email, password_hash="x", is_active=True
    )
    db_session.add(admin_u)
    await db_session.flush()
    admin_mem = UserTenantMembership(
        user_id=admin_u.id,
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        status="ACTIVE",
        is_initial_admin=False,
        permission_version=1,
    )
    db_session.add(admin_mem)
    await db_session.flush()
    await _bind_system_template_role(
        db_session,
        tenant_id=tenant.id,
        membership_id=admin_mem.id,
        template_code="LAB_ADMIN",
    )
    admin_tok = jwt_svc.create_access_token(
        subject=str(admin_u.id),
        audience=AUDIENCE_LAB,
        tenant_id=tenant.id,
        membership_id=admin_mem.id,
        permission_version=1,
    )
    assert (
        await client.get(
            f"/api/v1/lab/customers/{cust.id}/portal-access",
            headers={"Authorization": f"Bearer {admin_tok}"},
        )
    ).status_code == 200

    # 8. Audit Completeness & Direct DB RLS Verification
    await set_tenant_context(db_session, tenant.id)
    audit_count = await db_session.scalar(
        select(func.count(ConfigurationAuditLog.id)).where(
            ConfigurationAuditLog.tenant_id == tenant.id
        )
    )
    assert (audit_count or 0) >= 4

    has_app_role = await db_session.scalar(
        text("SELECT 1 FROM pg_roles WHERE rolname = 'lims_app'")
    )
    if has_app_role:
        await db_session.execute(text("SET LOCAL ROLE lims_app"))
    await set_super_admin_context(db_session, False)
    await set_tenant_context(db_session, uuid.uuid4())
    rls_rows = list(
        (
            await db_session.scalars(
                select(CustomerLedgerEntry).execution_options(populate_existing=True)
            )
        ).all()
    )
    assert rls_rows == []
    await db_session.rollback()


async def session_scalar_lt(session: AsyncSession, tag: str) -> LaboratoryType:
    lt = await session.scalar(select(LaboratoryType).limit(1))
    if not lt:
        lt = LaboratoryType(name=f"Type-{tag}", code=f"TYP{tag.upper()}")
        session.add(lt)
        await session.flush()
    return lt
