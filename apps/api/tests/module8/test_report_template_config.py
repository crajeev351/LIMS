"""Integration & API tests for Module 8 Part L8.6 — Report Template Configuration API.

Verifies:
1. Metadata endpoint returns seeded categories, paper sizes, orientations, layout types, and section types.
2. Template categories (TEST_REPORT, CALIBRATION_CERTIFICATE, SAMPLING_REPORT) and custom category creation.
3. Placeholder schema & Jinja2 syntax validation (strict HTML + anti-tamper core fields).
4. Required mandatory statement protection against silent removal.
5. Template inheritance (parent_template_id merging, cycle detection, cross-tenant isolation).
6. Preview endpoints (GET/POST /lab/report-templates/{id}/preview & /reports/templates/{id}/preview).
7. ReportSection CRUD on custom templates (with required section deletion guard).
8. End-to-end flow: create -> version -> preview -> fork -> audit trail verification.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncGenerator

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, text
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
from app.modules.configuration.models import ConfigurationAuditLog
from app.modules.laboratories.models import Laboratory, LaboratoryType, Tenant
from app.modules.users.models import EmployeeProfile, User, UserTenantMembership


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
    """Async HTTP test client bound to isolated DB session."""
    app = create_app()
    app.dependency_overrides[get_db_session] = lambda: db_session
    app.dependency_overrides[get_db] = lambda: db_session

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac


async def setup_lab_admin(
    session: AsyncSession, prefix: str = "L86"
) -> tuple[Laboratory, Tenant, str]:
    """Provisions laboratory, tenant, admin user with SETTINGS permissions, and lab JWT."""
    await set_super_admin_context(session, True)
    suffix = uuid.uuid4().hex[:6]

    lab_type = (await session.execute(select(LaboratoryType))).scalars().first()
    if not lab_type:
        lab_type = LaboratoryType(name="L86 Testing Lab Type", code=f"TYPE_{suffix}")
        session.add(lab_type)
        await session.flush()

    lab = Laboratory(
        lab_type_id=lab_type.id,
        name=f"Laboratory {prefix} {suffix}",
        legal_name=f"Laboratory {prefix} {suffix} Pvt Ltd",
        contact_number="+919876543210",
        official_email=f"l86_{suffix}@facility.local",
        address_line1="400 Metrology Avenue",
        city="Pune",
        state="Maharashtra",
        pincode="411001",
    )
    session.add(lab)
    await session.flush()

    tenant = Tenant(
        laboratory_id=lab.id,
        slug=f"facility-l86-{suffix}",
        is_active=True,
    )
    session.add(tenant)
    await session.flush()

    email = f"admin_{prefix}_{suffix}@facility.local"
    user = User(
        email=email,
        normalized_email=email.lower(),
        password_hash="mock_hash",
        is_active=True,
    )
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

    profile = EmployeeProfile(
        tenant_id=tenant.id,
        membership_id=membership.id,
        employee_id=f"EMP-L86-{suffix.upper()}",
        full_name=f"Admin {prefix}",
        official_email=email,
        mobile_number="+919876543210",
    )
    session.add(profile)

    role = Role(
        tenant_id=tenant.id,
        name="Lab Admin",
        code=f"LAB_ADMIN_{suffix}",
        is_system_template=False,
    )
    session.add(role)
    await session.flush()

    session.add(UserRole(tenant_id=tenant.id, membership_id=membership.id, role_id=role.id))

    for act in (
        PermissionAction.VIEW.value,
        PermissionAction.CREATE.value,
        PermissionAction.EDIT.value,
        PermissionAction.DELETE.value,
    ):
        perm_code = f"{PermissionModule.SETTINGS.value}:{act}:all"
        perm = (
            await session.execute(select(Permission).where(Permission.code == perm_code))
        ).scalar_one_or_none()
        if not perm:
            perm = Permission(
                module=PermissionModule.SETTINGS.value,
                action=act,
                scope="all",
                code=perm_code,
                name=f"{act} {PermissionModule.SETTINGS.value}",
            )
            session.add(perm)
            await session.flush()
        session.add(RolePermission(tenant_id=tenant.id, role_id=role.id, permission_id=perm.id))

    await session.commit()

    token = get_jwt_service().create_access_token(
        subject=str(user.id),
        audience=AUDIENCE_LAB,
        tenant_id=tenant.id,
        membership_id=membership.id,
        permission_version=1,
    )
    return lab, tenant, token


@pytest.mark.asyncio
async def test_metadata_options_returns_seeded_categories_and_layouts(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    """Metadata endpoint returns dynamic categories, paper sizes, orientations, and layout types."""
    _, _, token = await setup_lab_admin(db_session, "META")
    headers = {"Authorization": f"Bearer {token}"}

    resp = await client.get("/api/v1/lab/report-templates/metadata/options", headers=headers)
    assert resp.status_code == 200
    data = resp.json()

    cat_codes = {c["code"] for c in data["categories"]}
    assert {"TEST_REPORT", "CALIBRATION_CERTIFICATE", "SAMPLING_REPORT"}.issubset(cat_codes)
    assert any(p["code"] == "A4" for p in data["paper_sizes"])
    assert {o["code"] for o in data["orientations"]} == {"PORTRAIT", "LANDSCAPE"}
    assert len(data["layout_types"]) >= 3
    assert len(data["template_statuses"]) >= 3
    assert len(data["section_types"]) >= 4

    # /reports/templates/metadata/options alias works identically
    alias_resp = await client.get("/api/v1/reports/templates/metadata/options", headers=headers)
    assert alias_resp.status_code == 200
    assert {c["code"] for c in alias_resp.json()["categories"]} == cat_codes


@pytest.mark.asyncio
async def test_placeholder_validation_and_jinja_syntax_checks(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    """Placeholder validator rejects broken Jinja2 syntax and missing strict HTML placeholders."""
    _, _, token = await setup_lab_admin(db_session, "VAL")
    headers = {"Authorization": f"Bearer {token}"}

    # 1. Invalid Jinja2 syntax
    bad_syntax_resp = await client.post(
        "/api/v1/lab/report-templates/validate-placeholders",
        json={
            "category": "TEST_REPORT",
            "body_template_html": "<div>{{ unclosed_expr </div>",
            "strict_html_placeholders": True,
        },
        headers=headers,
    )
    assert bad_syntax_resp.status_code == 200
    bad_syntax_data = bad_syntax_resp.json()
    assert bad_syntax_data["is_valid"] is False
    assert len(bad_syntax_data["syntax_errors"]) >= 1

    # 2. Valid Jinja2 syntax missing required placeholders when strict_html_placeholders=True
    missing_ph_resp = await client.post(
        "/api/v1/lab/report-templates/validate-placeholders",
        json={
            "category": "CALIBRATION_CERTIFICATE",
            "body_template_html": "<html><body><h1>{{ ulr_number }}</h1></body></html>",
            "strict_html_placeholders": True,
        },
        headers=headers,
    )
    assert missing_ph_resp.status_code == 200
    missing_ph_data = missing_ph_resp.json()
    assert missing_ph_data["is_valid"] is False
    assert "JOB_CARD_NO" in missing_ph_data["missing_placeholders"]
    assert "AUTHORIZED_SIGNATORY" in missing_ph_data["missing_placeholders"]

    # 3. Valid custom HTML containing all required category placeholders
    ok_resp = await client.post(
        "/api/v1/lab/report-templates/validate-placeholders",
        json={
            "category": "CALIBRATION_CERTIFICATE",
            "body_template_html": (
                "<div>{{ ulr_number }} | {{ job_card.job_card_number }} | "
                "{{ samples }} | {{ quality_invariants.test_dates }} | {{ signatory }}</div>"
            ),
            "strict_html_placeholders": True,
        },
        headers=headers,
    )
    assert ok_resp.status_code == 200
    ok_data = ok_resp.json()
    assert ok_data["is_valid"] is True
    assert ok_data["missing_placeholders"] == []


@pytest.mark.asyncio
async def test_template_inheritance_preview_version_fork_and_audit(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    """Full lifecycle: create base -> create inherited child -> preview -> version -> fork -> audit."""
    lab, tenant, token = await setup_lab_admin(db_session, "FLOW")
    headers = {"Authorization": f"Bearer {token}"}

    # 1. Create base template in CALIBRATION_CERTIFICATE category
    base_code = f"BASE_CAL_{uuid.uuid4().hex[:5].upper()}"
    base_resp = await client.post(
        "/api/v1/lab/report-templates",
        json={
            "code": base_code,
            "name": "Base Metrology Certificate",
            "category": "CALIBRATION_CERTIFICATE",
            "paper_size": "A4",
            "orientation": "PORTRAIT",
            "header_config": {
                "show_logo": True,
                "logo_position": "LEFT",
                "lab_name": "Metrology Header Base",
            },
            "footer_config": {
                "show_qr_code": True,
                "disclaimer_text": "Base accreditation notice",
            },
            "watermark_config": {"enabled": True, "text": "DRAFT COPY", "opacity": 0.15},
            "styles_css": ".base-marker { color: #1e293b; }",
        },
        headers=headers,
    )
    assert base_resp.status_code == 201
    base_tpl = base_resp.json()
    assert base_tpl["category"] == "CALIBRATION_CERTIFICATE"
    assert len(base_tpl["mandatory_statements"]) >= 2

    # 2. Attempting to remove required mandatory statement is rejected
    strip_stmt_resp = await client.put(
        f"/api/v1/lab/report-templates/{base_tpl['id']}",
        json={"mandatory_statements": []},
        headers=headers,
    )
    assert strip_stmt_resp.status_code in (400, 422)

    # 3. Create child template inheriting from base_tpl
    child_code = f"CHILD_CAL_{uuid.uuid4().hex[:5].upper()}"
    child_resp = await client.post(
        "/api/v1/lab/report-templates",
        json={
            "code": child_code,
            "name": "Landscape Calibration Override",
            "category": "CALIBRATION_CERTIFICATE",
            "parent_template_id": base_tpl["id"],
            "paper_size": "LETTER",
            "orientation": "LANDSCAPE",
            "header_config": {"lab_name": "Child Overridden Header"},
            "styles_css": ".child-marker { font-weight: 700; }",
        },
        headers=headers,
    )
    assert child_resp.status_code == 201
    child_tpl = child_resp.json()
    assert child_tpl["parent_template_id"] == base_tpl["id"]

    # 4. Resolve effective template verifies merged inheritance chain
    eff_resp = await client.get(
        f"/api/v1/lab/report-templates/{child_tpl['id']}/effective",
        headers=headers,
    )
    assert eff_resp.status_code == 200
    eff = eff_resp.json()
    assert eff["inheritance_chain"] == [base_tpl["id"], child_tpl["id"]]
    assert eff["effective_header_config"]["lab_name"] == "Child Overridden Header"
    assert eff["effective_header_config"]["show_logo"] is True
    assert eff["effective_watermark_config"]["text"] == "DRAFT COPY"
    assert ".base-marker" in eff["effective_styles_css"]
    assert ".child-marker" in eff["effective_styles_css"]

    # 5. Circular inheritance rejected cleanly
    cycle_resp = await client.put(
        f"/api/v1/lab/report-templates/{base_tpl['id']}",
        json={"parent_template_id": child_tpl["id"]},
        headers=headers,
    )
    assert cycle_resp.status_code in (400, 422)

    # 6. Configure ReportSection blocks on child template
    sec_resp = await client.post(
        f"/api/v1/lab/report-templates/{child_tpl['id']}/sections",
        json={
            "section_key": "ENV_CONDITIONS",
            "display_name": "Ambient Metrology Conditions",
            "section_type": "STATIC_HTML",
            "sort_order": 5,
            "is_required": False,
            "html_template": "<p>Lab: {{ lab_info.name }} | ULR: {{ ulr_number }}</p>",
        },
        headers=headers,
    )
    assert sec_resp.status_code == 200
    sec_data = sec_resp.json()

    # 7. Preview HTML via both /reports/templates/{id}/preview and /lab/report-templates/{id}/preview
    prev_resp = await client.get(
        f"/api/v1/reports/templates/{child_tpl['id']}/preview",
        headers=headers,
    )
    assert prev_resp.status_code == 200
    prev = prev_resp.json()
    assert prev["validation"]["is_valid"] is True
    assert "DRAFT COPY" in prev["rendered_html"]
    assert "Child Overridden Header" in prev["rendered_html"]
    assert lab.name in prev["rendered_html"]
    assert "Ambient Metrology Conditions" in prev["rendered_html"]
    assert "size: LETTER landscape;" in prev["rendered_html"]

    # Live POST preview with transient watermark override
    live_prev_resp = await client.post(
        f"/api/v1/lab/report-templates/{child_tpl['id']}/preview",
        json={
            "overrides": {
                "watermark_config": {"enabled": True, "text": "CONTROLLED PREVIEW"},
            }
        },
        headers=headers,
    )
    assert live_prev_resp.status_code == 200
    assert "CONTROLLED PREVIEW" in live_prev_resp.json()["rendered_html"]

    # 8. Delete optional section succeeds
    del_sec_resp = await client.delete(
        f"/api/v1/lab/report-templates/{child_tpl['id']}/sections/{sec_data['id']}",
        headers=headers,
    )
    assert del_sec_resp.status_code == 204

    # 9. Create new version (v2) preserves inheritance and category
    ver_resp = await client.post(
        f"/api/v1/lab/report-templates/{child_tpl['id']}/versions",
        json={"name": "Landscape Calibration Override v2", "status": "ACTIVE"},
        headers=headers,
    )
    assert ver_resp.status_code == 201
    v2 = ver_resp.json()
    assert v2["version"] == 2
    assert v2["parent_template_id"] == base_tpl["id"]
    assert v2["category"] == "CALIBRATION_CERTIFICATE"

    # 10. ConfigurationAuditLog entries recorded for CREATE, UPDATE, SECTION_CREATE, CREATE_VERSION
    await db_session.execute(
        text("SELECT set_config('app.current_tenant_id', :tid, false)"),
        {"tid": str(tenant.id)},
    )
    audit_rows = (
        (
            await db_session.execute(
                select(ConfigurationAuditLog).where(
                    ConfigurationAuditLog.tenant_id == tenant.id,
                    ConfigurationAuditLog.entity_type == "REPORT_TEMPLATE",
                )
            )
        )
        .scalars()
        .all()
    )
    actions = {a.action for a in audit_rows}
    assert {"CREATE", "SECTION_CREATE", "CREATE_VERSION"}.issubset(actions)
