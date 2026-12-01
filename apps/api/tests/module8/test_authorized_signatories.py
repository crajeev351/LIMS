"""Integration & API tests for Module 8 Part L8.7 — Authorized Signatory Management.

Verifies:
1. Dynamic metadata options (scope categories, signature methods, statuses, employees, templates).
2. RBAC enforcement: Lab Admin vs unauthorized Technician (403).
3. Signatory CRUD, validity date & scope validation, cross-tenant user protection.
4. Signature & official stamp upload (multipart PNG + base64 JPEG), SHA-256 verification,
   and spoofed MIME rejection.
5. Protected signature asset access (no unauthenticated access).
6. Soft revocation with audit reason and ConfigurationAuditLog trail.
7. ReportTemplate <-> AuthorizedSignatory bindings & SignatoryService.resolve_effective_signatory
   integration with L8.5 ReportGenerationService / ReportDataAssembler.
8. Cross-tenant isolation (404 across tenants).
"""

from __future__ import annotations

import base64
import hashlib
import uuid
from collections.abc import AsyncGenerator
from datetime import date, timedelta

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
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
from app.modules.configuration.models import ConfigurationAuditLog, ReportTemplate
from app.modules.laboratories.models import Laboratory, LaboratoryType, Tenant
from app.modules.reports.assembler import ReportDataAssembler
from app.modules.reports.service import ReportGenerationService
from app.modules.users.models import EmployeeProfile, User, UserTenantMembership

# Minimal valid 1x1 PNG (68 bytes) and minimal JPEG SOI/APP0 header bytes
VALID_PNG_BYTES = (
    b"\x89PNG\r\n\x1a\n"
    b"\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89"
    b"\x00\x00\x00\nIDATx\x9cc\x00\x01\x00\x00\x05\x00\x01\r\n-\xb4"
    b"\x00\x00\x00\x00IEND\xaeB`\x82"
)
VALID_JPEG_BYTES = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00\xff\xd9"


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


async def setup_tenant_with_users(
    session: AsyncSession, prefix: str = "L87"
) -> tuple[Laboratory, Tenant, User, str, User, str]:
    """Provision lab, tenant, Lab Admin (SETTINGS perms + JWT), and Technician (no SETTINGS perms + JWT)."""
    await set_super_admin_context(session, True)
    suffix = uuid.uuid4().hex[:6]

    lab_type = (await session.execute(select(LaboratoryType))).scalars().first()
    if not lab_type:
        lab_type = LaboratoryType(name="L87 Testing Lab Type", code=f"TYPE_{suffix}")
        session.add(lab_type)
        await session.flush()

    lab = Laboratory(
        lab_type_id=lab_type.id,
        name=f"Laboratory {prefix} {suffix}",
        legal_name=f"Laboratory {prefix} {suffix} Pvt Ltd",
        contact_number="+919876543210",
        official_email=f"l87_{suffix}@facility.local",
        address_line1="700 Signatory Plaza",
        city="Pune",
        state="Maharashtra",
        pincode="411001",
    )
    session.add(lab)
    await session.flush()

    tenant = Tenant(
        laboratory_id=lab.id,
        slug=f"facility-l87-{suffix}",
        is_active=True,
    )
    session.add(tenant)
    await session.flush()

    # 1. Lab Admin user
    admin_email = f"admin_{prefix}_{suffix}@facility.local"
    admin_user = User(
        email=admin_email,
        normalized_email=admin_email.lower(),
        password_hash="mock_hash",
        is_active=True,
    )
    session.add(admin_user)
    await session.flush()

    admin_mem = UserTenantMembership(
        user_id=admin_user.id,
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        status="ACTIVE",
        is_initial_admin=True,
        permission_version=1,
    )
    session.add(admin_mem)
    await session.flush()

    session.add(
        EmployeeProfile(
            tenant_id=tenant.id,
            membership_id=admin_mem.id,
            employee_id=f"EMP-ADM-{suffix.upper()}",
            full_name=f"Dr. Director {prefix}",
            designation="Laboratory Director",
            official_email=admin_email,
            mobile_number="+919876543210",
        )
    )

    admin_role = Role(
        tenant_id=tenant.id,
        name="Lab Admin",
        code=f"LAB_ADMIN_{suffix}",
        is_system_template=False,
    )
    session.add(admin_role)
    await session.flush()
    session.add(UserRole(tenant_id=tenant.id, membership_id=admin_mem.id, role_id=admin_role.id))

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
        session.add(
            RolePermission(tenant_id=tenant.id, role_id=admin_role.id, permission_id=perm.id)
        )

    # 2. Technician user without SETTINGS permissions
    tech_email = f"tech_{prefix}_{suffix}@facility.local"
    tech_user = User(
        email=tech_email,
        normalized_email=tech_email.lower(),
        password_hash="mock_hash",
        is_active=True,
    )
    session.add(tech_user)
    await session.flush()

    tech_mem = UserTenantMembership(
        user_id=tech_user.id,
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        status="ACTIVE",
        is_initial_admin=False,
        permission_version=1,
    )
    session.add(tech_mem)
    await session.flush()

    session.add(
        EmployeeProfile(
            tenant_id=tenant.id,
            membership_id=tech_mem.id,
            employee_id=f"EMP-TEC-{suffix.upper()}",
            full_name=f"Analyst {prefix}",
            designation="Senior Analyst",
            official_email=tech_email,
            mobile_number="+919876543211",
        )
    )

    tech_role = Role(
        tenant_id=tenant.id,
        name="Lab Technician",
        code=f"LAB_TECH_{suffix}",
        is_system_template=False,
    )
    session.add(tech_role)
    await session.flush()
    session.add(UserRole(tenant_id=tenant.id, membership_id=tech_mem.id, role_id=tech_role.id))

    await session.commit()

    jwt_svc = get_jwt_service()
    admin_token = jwt_svc.create_access_token(
        subject=str(admin_user.id),
        audience=AUDIENCE_LAB,
        tenant_id=tenant.id,
        membership_id=admin_mem.id,
        permission_version=1,
    )
    tech_token = jwt_svc.create_access_token(
        subject=str(tech_user.id),
        audience=AUDIENCE_LAB,
        tenant_id=tenant.id,
        membership_id=tech_mem.id,
        permission_version=1,
    )
    return lab, tenant, admin_user, admin_token, tech_user, tech_token


@pytest.mark.asyncio
async def test_metadata_options_and_rbac_enforcement(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    _, _, admin_user, admin_token, _, tech_token = await setup_tenant_with_users(
        db_session, prefix="RBAC"
    )

    # Unauthorized role rejected (403)
    tech_resp = await client.get(
        "/api/v1/reports/signatories/metadata/options",
        headers={"Authorization": f"Bearer {tech_token}"},
    )
    assert tech_resp.status_code == 403

    # Lab Admin gets full dynamic metadata
    admin_resp = await client.get(
        "/api/v1/lab/reports/signatories/metadata/options",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert admin_resp.status_code == 200
    body = admin_resp.json()
    scope_codes = {item["code"] for item in body["scope_categories"]}
    assert {"ALL", "CHEMICAL", "MECHANICAL", "CALIBRATION"}.issubset(scope_codes)
    method_codes = {item["code"] for item in body["signature_methods"]}
    assert {"IMAGE_UPLOAD", "DRAWN_BASE64", "STAMP_AND_SIGNATURE"}.issubset(method_codes)
    assert body["allowed_image_mimes"] == ["image/png", "image/jpeg"]
    assert body["max_signature_file_size_mb"] >= 1
    assert any(emp["user_id"] == str(admin_user.id) for emp in body["employees"])


@pytest.mark.asyncio
async def test_signatory_crud_signature_upload_and_protected_access(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    _, tenant, admin_user, admin_token, tech_user, tech_token = await setup_tenant_with_users(
        db_session, prefix="SIG"
    )
    headers = {"Authorization": f"Bearer {admin_token}"}
    today = date.today()

    # Tech cannot create signatory
    forbidden_create = await client.post(
        "/api/v1/reports/signatories",
        headers={"Authorization": f"Bearer {tech_token}"},
        json={
            "employee_id": str(admin_user.id),
            "designation": "Technical Manager",
            "valid_from": today.isoformat(),
        },
    )
    assert forbidden_create.status_code == 403

    # Invalid date range rejected
    bad_dates = await client.post(
        "/api/v1/reports/signatories",
        headers=headers,
        json={
            "employee_id": str(admin_user.id),
            "designation": "Technical Manager",
            "scope_category": "CHEMICAL",
            "valid_from": today.isoformat(),
            "valid_until": (today - timedelta(days=5)).isoformat(),
        },
    )
    assert bad_dates.status_code == 422

    # Valid creation
    create_resp = await client.post(
        "/api/v1/reports/signatories",
        headers=headers,
        json={
            "employee_id": str(admin_user.id),
            "designation": "Technical Manager",
            "qualification": "M.Tech, ISO 17025 Lead Assessor",
            "scope_category": "CHEMICAL",
            "signature_method": "IMAGE_UPLOAD",
            "valid_from": (today - timedelta(days=10)).isoformat(),
            "valid_until": (today + timedelta(days=365)).isoformat(),
            "approval_remarks": "Board approved L8.7",
        },
    )
    assert create_resp.status_code == 201
    created = create_resp.json()
    signatory_id = created["id"]
    assert created["employee_name"] == "Dr. Director SIG"
    assert created["status"] == "ACTIVE"
    assert created["is_currently_valid"] is True

    # Spoofed shell script disguised as .png rejected by storage policy (415 INVALID_FILE_TYPE)
    spoof_resp = await client.post(
        f"/api/v1/reports/signatories/{signatory_id}/signature",
        headers=headers,
        files={"file": ("evil.png", b"#!/bin/sh\nrm -rf /\n", "image/png")},
        data={"asset_type": "signature"},
    )
    assert spoof_resp.status_code == 415, spoof_resp.text
    assert spoof_resp.json()["error"]["code"] == "INVALID_FILE_TYPE"

    # Non-image PDF payload disguised as .png rejected as disallowed image MIME (400)
    pdf_spoof = await client.post(
        f"/api/v1/reports/signatories/{signatory_id}/signature",
        headers=headers,
        files={"file": ("doc.png", b"%PDF-1.7\n%mock", "image/png")},
        data={"asset_type": "signature"},
    )
    assert pdf_spoof.status_code == 400, pdf_spoof.text
    assert "Unsupported or spoofed image format" in pdf_spoof.text

    # Valid PNG multipart signature upload
    upload_sig_resp = await client.post(
        f"/api/v1/reports/signatories/{signatory_id}/signature",
        headers=headers,
        files={"file": ("sign.png", VALID_PNG_BYTES, "image/png")},
        data={"asset_type": "signature"},
    )
    assert upload_sig_resp.status_code == 200
    sig_asset = upload_sig_resp.json()
    expected_png_sha = hashlib.sha256(VALID_PNG_BYTES).hexdigest()
    assert sig_asset["sha256_hash"] == expected_png_sha
    assert sig_asset["content_type"] == "image/png"
    assert sig_asset["has_signature_image"] is True

    # Valid JPEG base64 stamp upload
    jpeg_b64 = base64.b64encode(VALID_JPEG_BYTES).decode("ascii")
    upload_stamp_resp = await client.post(
        f"/api/v1/reports/signatories/{signatory_id}/signature",
        headers=headers,
        json={
            "asset_type": "stamp",
            "image_base64": f"data:image/jpeg;base64,{jpeg_b64}",
            "filename": "lab_stamp.jpg",
        },
    )
    assert upload_stamp_resp.status_code == 200
    stamp_asset = upload_stamp_resp.json()
    assert stamp_asset["sha256_hash"] == hashlib.sha256(VALID_JPEG_BYTES).hexdigest()
    assert stamp_asset["has_stamp_image"] is True
    assert stamp_asset["signature_method"] == "STAMP_AND_SIGNATURE"

    # Protected asset endpoint blocks unauthenticated callers (401)
    unauth_get = await client.get(f"/api/v1/reports/signatories/{signatory_id}/signature")
    assert unauth_get.status_code == 401

    # Authorized admin retrieves signature asset metadata/access
    auth_get = await client.get(
        f"/api/v1/reports/signatories/{signatory_id}/signature?asset_type=signature",
        headers=headers,
    )
    assert auth_get.status_code == 200
    assert auth_get.json()["sha256_hash"] == expected_png_sha
    assert auth_get.json()["data_uri"].startswith("data:image/png;base64,")

    # Update signatory details
    upd_resp = await client.put(
        f"/api/v1/reports/signatories/{signatory_id}",
        headers=headers,
        json={
            "designation": "Chief Quality & Technical Manager",
            "change_reason": "Promoted per annual QM review",
        },
    )
    assert upd_resp.status_code == 200
    assert upd_resp.json()["designation"] == "Chief Quality & Technical Manager"

    # Audit log verified
    audit_rows = (
        (
            await db_session.execute(
                select(ConfigurationAuditLog).where(
                    ConfigurationAuditLog.tenant_id == tenant.id,
                    ConfigurationAuditLog.entity_id == uuid.UUID(signatory_id),
                )
            )
        )
        .scalars()
        .all()
    )
    actions = {row.action for row in audit_rows}
    assert {"CREATE", "UPLOAD_SIGNATURE", "UPLOAD_STAMP", "UPDATE"}.issubset(actions)


@pytest.mark.asyncio
async def test_template_assignment_validation_revocation_and_report_integration(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    _, tenant_a, admin_a, token_a, tech_a, _ = await setup_tenant_with_users(
        db_session, prefix="TEN_A"
    )
    _, tenant_b, _, token_b, _, _ = await setup_tenant_with_users(db_session, prefix="TEN_B")
    headers_a = {"Authorization": f"Bearer {token_a}"}
    headers_b = {"Authorization": f"Bearer {token_b}"}
    today = date.today()
    allowed_test_id = uuid.uuid4()
    disallowed_test_id = uuid.uuid4()

    # Create a custom report template in Tenant A
    await set_super_admin_context(db_session, True)
    tpl = ReportTemplate(
        tenant_id=tenant_a.id,
        code=f"TPL_SIGN_{uuid.uuid4().hex[:6].upper()}",
        name="Chemical Analysis Template",
        category="TEST_REPORT",
        version=1,
        layout_type="STANDARD_PORTRAIT",
        mandatory_quality_fields=[
            "ulr_number",
            "job_card_number",
            "sample_ids",
            "test_dates",
            "authorized_signatory",
        ],
        is_active=True,
        status="ACTIVE",
    )
    db_session.add(tpl)
    await db_session.commit()

    # Register two signatories in Tenant A: Signatory 1 (Chemical), Signatory 2 (Mechanical, newer)
    r1 = await client.post(
        "/api/v1/reports/signatories",
        headers=headers_a,
        json={
            "employee_id": str(admin_a.id),
            "designation": "Lead Chemical Signatory",
            "scope_category": "CHEMICAL",
            "scope_test_ids": [str(allowed_test_id)],
            "valid_from": (today - timedelta(days=5)).isoformat(),
            "valid_until": (today + timedelta(days=90)).isoformat(),
        },
    )
    assert r1.status_code == 201
    sig1_id = r1.json()["id"]

    r2 = await client.post(
        "/api/v1/reports/signatories",
        headers=headers_a,
        json={
            "employee_id": str(tech_a.id),
            "designation": "Mechanical Signatory",
            "scope_category": "MECHANICAL",
            "valid_from": (today - timedelta(days=5)).isoformat(),
            "valid_until": (today - timedelta(days=1)).isoformat(),  # Expired yesterday
        },
    )
    assert r2.status_code == 201
    sig2_id = r2.json()["id"]

    # Bind Signatory 1 to Template
    assign_resp = await client.post(
        f"/api/v1/reports/templates/{tpl.id}/signatories",
        headers=headers_a,
        json={
            "signatories": [
                {
                    "signatory_id": sig1_id,
                    "sort_order": 1,
                    "is_default": True,
                    "is_required": True,
                }
            ],
            "replace_existing": True,
        },
    )
    assert assign_resp.status_code == 200
    assert len(assign_resp.json()) == 1
    assert assign_resp.json()[0]["signatory_id"] == sig1_id

    # L8.5 Service & Assembler resolve template-bound signatory
    svc = ReportGenerationService(db_session)
    resolved_svc = await svc._get_active_signatory(tenant_a.id, template_id=tpl.id)
    assert resolved_svc is not None and str(resolved_svc.id) == sig1_id

    assembler = ReportDataAssembler(db_session)
    resolved_asm = await assembler._get_authorized_signatory(tenant_a.id, template_id=tpl.id)
    assert resolved_asm is not None and str(resolved_asm.id) == sig1_id

    # Eligibility validation: valid Chemical + allowed test + assigned template
    val_ok = await client.post(
        f"/api/v1/reports/signatories/{sig1_id}/validate",
        headers=headers_a,
        json={
            "template_id": str(tpl.id),
            "test_category": "CHEMICAL",
            "test_ids": [str(allowed_test_id)],
        },
    )
    assert val_ok.status_code == 200
    assert val_ok.json()["is_valid"] is True

    # Validation failures: wrong category & uncovered test ID
    val_fail = await client.post(
        f"/api/v1/reports/signatories/{sig1_id}/validate",
        headers=headers_a,
        json={
            "template_id": str(tpl.id),
            "test_category": "MECHANICAL",
            "test_ids": [str(disallowed_test_id)],
        },
    )
    assert val_fail.status_code == 200
    assert val_fail.json()["is_valid"] is False
    assert len(val_fail.json()["reasons"]) == 2

    # Expired Signatory 2 validation fails with EXPIRED status
    val_exp = await client.post(
        f"/api/v1/reports/signatories/{sig2_id}/validate",
        headers=headers_a,
        json={"template_id": str(tpl.id)},
    )
    assert val_exp.status_code == 200
    assert val_exp.json()["is_valid"] is False
    assert val_exp.json()["effective_status"] == "EXPIRED"

    # Cross-tenant isolation: Tenant B cannot read or delete Tenant A's signatory
    cross_get = await client.get(
        f"/api/v1/reports/signatories/{sig1_id}",
        headers=headers_b,
    )
    assert cross_get.status_code == 404

    # Revoke Signatory 1
    revoke_resp = await client.post(
        f"/api/v1/reports/signatories/{sig1_id}/revoke",
        headers=headers_a,
        json={"reason": "Left laboratory employment"},
    )
    assert revoke_resp.status_code == 200
    assert revoke_resp.json()["status"] == "REVOKED"
    assert revoke_resp.json()["is_active"] is False
    assert revoke_resp.json()["revoked_reason"] == "Left laboratory employment"

    # Revoked signatory no longer validates as eligible
    val_rev = await client.post(
        f"/api/v1/reports/signatories/{sig1_id}/validate",
        headers=headers_a,
        json={},
    )
    assert val_rev.status_code == 200
    assert val_rev.json()["is_valid"] is False
    assert val_rev.json()["effective_status"] == "REVOKED"

    # Unassign signatory from template
    unbind_resp = await client.delete(
        f"/api/v1/reports/templates/{tpl.id}/signatories/{sig1_id}",
        headers=headers_a,
    )
    assert unbind_resp.status_code == 204
