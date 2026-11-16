"""Integration tests for Report Template Definitions, Anti-Tamper Quality Invariants, and Versioning (Level L3.8).

Verifies:
1. Anti-Tampering Invariant: Rejection of any report template omitting NABL/regulatory mandatory quality fields.
2. Canonical quality field normalization via accepted aliases.
3. Super Admin creates and versions canonical platform master report templates.
4. Laboratory tenants can read platform master templates but cannot modify or delete them (403 Forbidden).
5. Laboratory tenants can fork platform master templates into tenant-scoped custom templates.
6. Laboratory tenants can create, update, version, and delete their own custom report templates.
7. Cross-tenant isolation prevents unauthorized access between distinct laboratories.
"""

import secrets
import uuid
from collections.abc import AsyncGenerator
from datetime import UTC, datetime, timedelta

import pyotp
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import get_settings
from app.core.security.jwt import AUDIENCE_LAB, AUDIENCE_SUPER_ADMIN, get_jwt_service
from app.core.security.password import PasswordService
from app.core.security.totp import TotpHelper
from app.infrastructure.db.engine import get_db_session
from app.infrastructure.db.rls import set_super_admin_context
from app.main import create_app
from app.modules.access_control.enums import PermissionAction, PermissionModule
from app.modules.access_control.models import Permission, Role, RolePermission, UserRole
from app.modules.common.enums import UserType
from app.modules.laboratories.models import Laboratory, LaboratoryType, Tenant
from app.modules.licenses.models import RefreshSession
from app.modules.platform.models import PlatformAdmin, PlatformRole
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
    """Test client bound to db session fixture."""
    app = create_app()
    app.dependency_overrides[get_db_session] = lambda: db_session

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac


async def setup_super_admin(session: AsyncSession) -> tuple[PlatformAdmin, str]:
    """Provisions a test super admin and returns admin entity and bearer token."""
    await set_super_admin_context(session, True)
    jwt_service = get_jwt_service()
    totp_helper = TotpHelper()

    role = PlatformRole(
        id=uuid.uuid4(),
        name=f"TEST_SUPER_ADMIN_{uuid.uuid4().hex[:6]}",
        permissions=["*"],
        is_system=False,
    )
    session.add(role)
    await session.flush()

    plain_secret = pyotp.random_base32()
    admin = PlatformAdmin(
        id=uuid.uuid4(),
        role_id=role.id,
        full_name="Report Template Admin",
        email=f"admin_{uuid.uuid4().hex[:8]}@imperium.local",
        password_hash=PasswordService.hash_password("Pass123!Safe"),
        mfa_secret=totp_helper.encrypt_secret(plain_secret),
        is_mfa_enabled=True,
        is_active=True,
    )
    session.add(admin)
    await session.flush()

    refresh_raw = secrets.token_hex(64)
    session_row = RefreshSession(
        id=uuid.uuid4(),
        user_type=UserType.PLATFORM_ADMIN.value,
        user_id=admin.id,
        token_hash=jwt_service.hash_refresh_token(refresh_raw),
        expires_at=datetime.now(UTC) + timedelta(days=7),
        is_revoked=False,
    )
    session.add(session_row)
    await session.flush()

    token = jwt_service.create_access_token(
        subject=str(admin.id),
        audience=AUDIENCE_SUPER_ADMIN,
        user_type=UserType.PLATFORM_ADMIN.value,
    )
    return admin, token


async def setup_lab_user(
    session: AsyncSession, prefix: str = "RPT"
) -> tuple[Laboratory, Tenant, str]:
    """Provisions laboratory, tenant, employee profile, settings permissions, and JWT token."""
    await set_super_admin_context(session, True)

    lab_type = (await session.execute(select(LaboratoryType))).scalars().first()
    if not lab_type:
        lab_type = LaboratoryType(name="Report Testing Lab", code=f"TYPE_{prefix[:4]}")
        session.add(lab_type)
        await session.flush()

    lab = Laboratory(
        lab_type_id=lab_type.id,
        name=f"Laboratory {prefix}",
        legal_name=f"Laboratory {prefix} Ltd",
        contact_number="+919876543210",
        official_email=f"facility_{prefix}_{uuid.uuid4().hex[:4]}@facility.local",
        address_line1="123 Science Way",
        city="Pune",
        state="Maharashtra",
        pincode="411001",
    )
    session.add(lab)
    await session.flush()

    tenant = Tenant(laboratory_id=lab.id, slug=f"facility-{prefix.lower()}-{uuid.uuid4().hex[:4]}")
    session.add(tenant)
    await session.flush()

    lab.tenant_id = tenant.id
    await session.flush()

    admin_email = f"admin_{prefix}_{uuid.uuid4().hex[:4]}@facility.local"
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
        employee_id=f"EMP-ADM-{uuid.uuid4().hex[:4].upper()}",
        full_name=f"Admin {prefix}",
        official_email=admin_email,
        mobile_number="+919876543210",
    )
    session.add(admin_profile)

    admin_role = Role(
        tenant_id=tenant.id,
        name="Lab Admin",
        code=f"LAB_ADMIN_{uuid.uuid4().hex[:4]}",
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


@pytest.mark.asyncio
async def test_mandatory_quality_field_invariant(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    """Verifies that templates omitting mandatory regulatory quality fields are rejected (anti-tamper invariant)."""
    _, super_token = await setup_super_admin(db_session)
    headers = {"Authorization": f"Bearer {super_token}"}

    # 1. Attempt to create template omitting ULR -> Rejected with 422
    payload_missing_ulr = {
        "code": f"RPT_INV_{uuid.uuid4().hex[:6].upper()}",
        "name": "Invalid Template Missing ULR",
        "layout_type": "STANDARD_PORTRAIT",
        "mandatory_quality_fields": [
            "JOB_CARD_NO",
            "SAMPLE_ID",
            "TEST_DATE",
            "AUTHORIZED_SIGNATORY",
        ],
    }
    resp = await client.post(
        "/api/v1/super-admin/report-templates", json=payload_missing_ulr, headers=headers
    )
    assert resp.status_code == 422
    assert "Mandatory quality field invariant violated" in resp.text
    assert "ULR" in resp.text

    # 2. Attempt to create template omitting AUTHORIZED_SIGNATORY -> Rejected with 422
    payload_missing_signatory = {
        "code": f"RPT_INV_{uuid.uuid4().hex[:6].upper()}",
        "name": "Invalid Template Missing Signatory",
        "layout_type": "STANDARD_PORTRAIT",
        "mandatory_quality_fields": [
            "ULR",
            "JOB_CARD_NO",
            "SAMPLE_ID",
            "TEST_DATE",
        ],
    }
    resp = await client.post(
        "/api/v1/super-admin/report-templates", json=payload_missing_signatory, headers=headers
    )
    assert resp.status_code == 422
    assert "Mandatory quality field invariant violated" in resp.text
    assert "AUTHORIZED_SIGNATORY" in resp.text

    # 3. Create template with aliases (ulr, job_card, sample_code, testing_date, signatory) -> Normalizes cleanly
    code = f"RPT_NORM_{uuid.uuid4().hex[:6].upper()}"
    payload_aliases = {
        "code": code,
        "name": "Normalized Alias Quality Template",
        "layout_type": "STANDARD_PORTRAIT",
        "mandatory_quality_fields": [
            "ulr",
            "job_card_no",
            "sample_id",
            "date_of_testing",
            "approver",
            "CUSTOM_ACCREDITATION_SCOPE",
        ],
    }
    resp = await client.post(
        "/api/v1/super-admin/report-templates", json=payload_aliases, headers=headers
    )
    assert resp.status_code == 201
    created = resp.json()
    assert "ULR" in created["mandatory_quality_fields"]
    assert "JOB_CARD_NO" in created["mandatory_quality_fields"]
    assert "SAMPLE_ID" in created["mandatory_quality_fields"]
    assert "TEST_DATE" in created["mandatory_quality_fields"]
    assert "AUTHORIZED_SIGNATORY" in created["mandatory_quality_fields"]
    assert "CUSTOM_ACCREDITATION_SCOPE" in created["mandatory_quality_fields"]

    # 4. Attempt to update template and strip mandatory fields -> Rejected with 422
    update_strip = {"mandatory_quality_fields": ["ULR", "SAMPLE_ID"]}
    resp_update = await client.put(
        f"/api/v1/super-admin/report-templates/{created['id']}",
        json=update_strip,
        headers=headers,
    )
    assert resp_update.status_code == 422
    assert "Mandatory quality field invariant violated" in resp_update.text


@pytest.mark.asyncio
async def test_super_admin_report_template_lifecycle_and_versioning(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    """Verifies Super Admin creation, versioning, and lab read-only immutability of platform master templates."""
    _, super_token = await setup_super_admin(db_session)
    _, _, lab_token = await setup_lab_user(db_session, prefix="SAL")
    super_headers = {"Authorization": f"Bearer {super_token}"}
    lab_headers = {"Authorization": f"Bearer {lab_token}"}

    # 1. Super Admin registers platform master template (version 1)
    code = f"RPT_MASTER_{uuid.uuid4().hex[:6].upper()}"
    create_payload = {
        "code": code,
        "name": "NABL Standard Concrete Test Report",
        "layout_type": "STANDARD_PORTRAIT",
        "header_config": {
            "show_logo": True,
            "logo_position": "LEFT",
            "show_nabl_logo": True,
            "nabl_logo_position": "RIGHT",
            "lab_name": "Imperium Canonical Laboratory",
        },
        "footer_config": {
            "show_qr_code": True,
            "qr_code_position": "LEFT",
            "show_signatures": True,
            "signatories_count": 2,
            "show_pagination": True,
            "disclaimer_text": "This test report relates only to the specific specimen tested.",
        },
    }
    resp = await client.post(
        "/api/v1/super-admin/report-templates", json=create_payload, headers=super_headers
    )
    assert resp.status_code == 201
    tpl_v1 = resp.json()
    assert tpl_v1["version"] == 1
    assert tpl_v1["tenant_id"] is None
    assert tpl_v1["layout_type"] == "STANDARD_PORTRAIT"

    # 2. Super Admin bumps revision to version 2
    version_payload = {
        "name": "NABL Standard Concrete Test Report (2026 Layout)",
        "layout_type": "COMPACT_LANDSCAPE",
        "footer_config": {
            "show_qr_code": True,
            "qr_code_position": "CENTER",
            "show_signatures": True,
            "signatories_count": 3,
            "show_pagination": True,
            "disclaimer_text": "Revised disclaimer complying with ISO 17025:2025 Clause 7.8.",
        },
    }
    resp_v2 = await client.post(
        f"/api/v1/super-admin/report-templates/{tpl_v1['id']}/versions",
        json=version_payload,
        headers=super_headers,
    )
    assert resp_v2.status_code == 201
    tpl_v2 = resp_v2.json()
    assert tpl_v2["version"] == 2
    assert tpl_v2["code"] == code
    assert tpl_v2["layout_type"] == "COMPACT_LANDSCAPE"
    assert tpl_v2["footer_config"]["signatories_count"] == 3

    # 3. Lab tenant can list and read platform master templates
    list_resp = await client.get("/api/v1/lab/report-templates", headers=lab_headers)
    assert list_resp.status_code == 200
    items = list_resp.json()["items"]
    found_v1 = next((item for item in items if item["id"] == tpl_v1["id"]), None)
    found_v2 = next((item for item in items if item["id"] == tpl_v2["id"]), None)
    assert found_v1 is not None
    assert found_v2 is not None

    # 4. Lab tenant CANNOT modify platform master template -> 403 Forbidden
    mod_resp = await client.put(
        f"/api/v1/lab/report-templates/{tpl_v1['id']}",
        json={"name": "Hacked Name"},
        headers=lab_headers,
    )
    assert mod_resp.status_code == 403

    # 5. Lab tenant CANNOT directly bump platform master version -> 403 Forbidden
    bump_resp = await client.post(
        f"/api/v1/lab/report-templates/{tpl_v1['id']}/versions",
        json={"name": "Illegal Bump"},
        headers=lab_headers,
    )
    assert bump_resp.status_code == 403

    # 6. Lab tenant CANNOT delete platform master template -> 403 Forbidden
    del_resp = await client.delete(
        f"/api/v1/lab/report-templates/{tpl_v1['id']}",
        headers=lab_headers,
    )
    assert del_resp.status_code == 403


@pytest.mark.asyncio
async def test_lab_report_template_customization_and_tenant_isolation(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    """Verifies Lab template creation, forking from master, revision versioning, and multi-tenant isolation."""
    _, super_token = await setup_super_admin(db_session)
    _, tenant_a, lab_a_token = await setup_lab_user(db_session, prefix="LA")
    _, _tenant_b, lab_b_token = await setup_lab_user(db_session, prefix="LB")

    super_headers = {"Authorization": f"Bearer {super_token}"}
    lab_a_headers = {"Authorization": f"Bearer {lab_a_token}"}
    lab_b_headers = {"Authorization": f"Bearer {lab_b_token}"}

    # 1. Super admin creates platform master template
    master_code = f"RPT_MASTER_FORK_{uuid.uuid4().hex[:6].upper()}"
    master_resp = await client.post(
        "/api/v1/super-admin/report-templates",
        json={"code": master_code, "name": "Canonical Soil Test Report"},
        headers=super_headers,
    )
    assert master_resp.status_code == 201
    master_tpl = master_resp.json()

    # 2. Lab A forks the platform master template
    fork_resp = await client.post(
        f"/api/v1/lab/report-templates/{master_tpl['id']}/fork",
        headers=lab_a_headers,
    )
    assert fork_resp.status_code == 201
    forked_tpl = fork_resp.json()
    assert forked_tpl["tenant_id"] == str(tenant_a.id)
    assert forked_tpl["code"] == master_code
    assert forked_tpl["version"] == 1
    assert "Customized" in forked_tpl["name"]

    # 3. Lab A updates their forked template
    update_resp = await client.put(
        f"/api/v1/lab/report-templates/{forked_tpl['id']}",
        json={"name": "Lab A Customized Soil Mechanics Certificate"},
        headers=lab_a_headers,
    )
    assert update_resp.status_code == 200
    assert update_resp.json()["name"] == "Lab A Customized Soil Mechanics Certificate"

    # 4. Lab A creates a new revision version (v2) of their custom template
    v2_resp = await client.post(
        f"/api/v1/lab/report-templates/{forked_tpl['id']}/versions",
        json={"name": "Lab A Soil Certificate 2026 Revision"},
        headers=lab_a_headers,
    )
    assert v2_resp.status_code == 201
    v2_tpl = v2_resp.json()
    assert v2_tpl["tenant_id"] == str(tenant_a.id)
    assert v2_tpl["version"] == 2
    assert v2_tpl["code"] == master_code

    # 5. Multi-Tenant Isolation: Lab B CANNOT access, update, or delete Lab A's custom template
    b_get = await client.get(
        f"/api/v1/lab/report-templates/{forked_tpl['id']}", headers=lab_b_headers
    )
    assert b_get.status_code == 404

    b_update = await client.put(
        f"/api/v1/lab/report-templates/{forked_tpl['id']}",
        json={"name": "Tampered By Lab B"},
        headers=lab_b_headers,
    )
    assert b_update.status_code in (403, 404)

    b_delete = await client.delete(
        f"/api/v1/lab/report-templates/{forked_tpl['id']}", headers=lab_b_headers
    )
    assert b_delete.status_code in (403, 404)

    # 6. Lab A deletes their v2 template cleanly
    del_resp = await client.delete(
        f"/api/v1/lab/report-templates/{v2_tpl['id']}", headers=lab_a_headers
    )
    assert del_resp.status_code == 204
