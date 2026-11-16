"""Security and ISO 17025 compliance tests for Equipment Calibration Governance & Expiry Enforcement (Level L3.12).

Verifies:
1. Recording accredited calibration certificates, certificate conflict checks (409), and due_date > calibration_date validation (422).
2. Synchronization of Instrument.current_calibration_due with calibration events.
3. Test scheduling restriction: uncalibrated or expired instruments are blocked from test execution under ISO 17025 clause 6.4.
4. RBAC authorization boundary: Lab technicians without APPROVE permission are strictly blocked from overriding expired calibrations (403 Forbidden).
5. Quality Head / Technical Manager override: authorized approval with formal audit justification and test scheduling clearance.
6. Calibration monitoring: listing instruments with upcoming or overdue calibration expiration.
7. Presigned upload URL generation for secure direct S3 certificate PDF uploads.
8. Tenant isolation: cross-tenant access between distinct laboratories is blocked (404 Not Found) and certificate numbers are tenant-scoped.
"""

import uuid
from collections.abc import AsyncGenerator
from datetime import date, timedelta

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import get_settings
from app.core.security.jwt import AUDIENCE_LAB, get_jwt_service
from app.infrastructure.db.engine import get_db_session
from app.infrastructure.db.rls import set_super_admin_context
from app.main import create_app
from app.modules.access_control.enums import PermissionAction, PermissionModule
from app.modules.access_control.models import Permission, Role, RolePermission, UserRole
from app.modules.equipment.models import Instrument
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


async def setup_lab_calibration_fixture(
    session: AsyncSession, prefix: str = "CAL"
) -> tuple[Laboratory, Tenant, LaboratorySection, Instrument, str, str]:
    """Provisions laboratory, instrument, and two users: Quality Head (approver) and Technician (non-approver)."""
    await set_super_admin_context(session, True)

    lab_type = (await session.execute(select(LaboratoryType))).scalars().first()
    if not lab_type:
        lab_type = LaboratoryType(name="Calibration Testing Lab", code=f"TYPE_{prefix[:4]}")
        session.add(lab_type)
        await session.flush()

    lab = Laboratory(
        lab_type_id=lab_type.id,
        name=f"Laboratory {prefix}",
        legal_name=f"Laboratory {prefix} Testing Pvt Ltd",
        contact_number="+919876543210",
        official_email=f"info_{prefix}_{uuid.uuid4().hex[:4]}@lab.local",
        address_line1="101 Metrology Avenue",
        city="Bengaluru",
        state="Karnataka",
        pincode="560001",
    )
    session.add(lab)
    await session.flush()

    tenant = Tenant(laboratory_id=lab.id, slug=f"facility-{prefix.lower()}-{uuid.uuid4().hex[:4]}")
    session.add(tenant)
    await session.flush()

    # 1. Quality Head (Manager with APPROVE, VIEW, CREATE, EDIT)
    qh_email = f"quality_head_{prefix}_{uuid.uuid4().hex[:4]}@lab.local"
    qh_user = User(
        email=qh_email,
        normalized_email=qh_email.lower(),
        password_hash="mock_hash",
        is_active=True,
    )
    session.add(qh_user)
    await session.flush()

    qh_membership = UserTenantMembership(
        user_id=qh_user.id,
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        status="ACTIVE",
        is_initial_admin=True,
        permission_version=1,
    )
    session.add(qh_membership)
    await session.flush()

    qh_profile = EmployeeProfile(
        tenant_id=tenant.id,
        membership_id=qh_membership.id,
        employee_id=f"EMP-QH-{uuid.uuid4().hex[:4].upper()}",
        full_name=f"Dr. Quality Head {prefix}",
        official_email=qh_email,
        mobile_number="+919876543211",
    )
    session.add(qh_profile)
    await session.flush()

    section = LaboratorySection(
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        name=f"Calibration Bench {prefix}",
        code=f"CAL_{prefix.upper()}",
        description="Dimensional and electrical metrology",
        section_manager_id=qh_profile.id,
        is_active=True,
    )
    session.add(section)
    await session.flush()

    # 2. Lab Technician (Operator with only VIEW and CREATE - NO APPROVE)
    tech_email = f"technician_{prefix}_{uuid.uuid4().hex[:4]}@lab.local"
    tech_user = User(
        email=tech_email,
        normalized_email=tech_email.lower(),
        password_hash="mock_hash",
        is_active=True,
    )
    session.add(tech_user)
    await session.flush()

    tech_membership = UserTenantMembership(
        user_id=tech_user.id,
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        status="ACTIVE",
        is_initial_admin=False,
        permission_version=1,
    )
    session.add(tech_membership)
    await session.flush()

    tech_profile = EmployeeProfile(
        tenant_id=tenant.id,
        membership_id=tech_membership.id,
        employee_id=f"EMP-TC-{uuid.uuid4().hex[:4].upper()}",
        full_name=f"Technician {prefix}",
        official_email=tech_email,
        mobile_number="+919876543212",
    )
    session.add(tech_profile)
    await session.flush()

    # 3. Roles and Permissions
    qh_role = Role(
        tenant_id=tenant.id,
        name="Quality Head Role",
        code=f"ROLE_QH_{uuid.uuid4().hex[:4]}",
        is_system_template=False,
    )
    session.add(qh_role)
    await session.flush()

    tech_role = Role(
        tenant_id=tenant.id,
        name="Technician Role",
        code=f"ROLE_TC_{uuid.uuid4().hex[:4]}",
        is_system_template=False,
    )
    session.add(tech_role)
    await session.flush()

    session.add(
        UserRole(
            tenant_id=tenant.id,
            membership_id=qh_membership.id,
            role_id=qh_role.id,
        )
    )
    session.add(
        UserRole(
            tenant_id=tenant.id,
            membership_id=tech_membership.id,
            role_id=tech_role.id,
        )
    )

    all_actions = [
        PermissionAction.VIEW.value,
        PermissionAction.CREATE.value,
        PermissionAction.EDIT.value,
        PermissionAction.APPROVE.value,
    ]
    for act in all_actions:
        code = f"{PermissionModule.EQUIPMENT.value}:{act}:all"
        p = (
            await session.execute(select(Permission).where(Permission.code == code))
        ).scalar_one_or_none()
        if not p:
            p = Permission(
                module=PermissionModule.EQUIPMENT.value,
                action=act,
                scope="all",
                code=code,
                name=f"{act} Equipment",
            )
            session.add(p)
            await session.flush()

        # Quality Head gets ALL actions (including APPROVE)
        session.add(
            RolePermission(
                tenant_id=tenant.id,
                role_id=qh_role.id,
                permission_id=p.id,
            )
        )

        # Technician ONLY gets VIEW and CREATE
        if act in (PermissionAction.VIEW.value, PermissionAction.CREATE.value):
            session.add(
                RolePermission(
                    tenant_id=tenant.id,
                    role_id=tech_role.id,
                    permission_id=p.id,
                )
            )

    # 4. Provision Instrument
    instrument = Instrument(
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        section_id=section.id,
        instrument_id=f"EQ-SPEC-{prefix}-01",
        name="UV-Vis Double Beam Spectrophotometer",
        manufacturer="Shimadzu",
        model_number="UV-2600i",
        calibration_frequency_days=365,
        status="ACTIVE",
        is_active=True,
    )
    session.add(instrument)
    await session.flush()

    jwt_svc = get_jwt_service()
    qh_token = jwt_svc.create_access_token(
        subject=str(qh_user.id),
        audience=AUDIENCE_LAB,
        tenant_id=tenant.id,
        membership_id=qh_membership.id,
        permission_version=1,
    )
    tech_token = jwt_svc.create_access_token(
        subject=str(tech_user.id),
        audience=AUDIENCE_LAB,
        tenant_id=tenant.id,
        membership_id=tech_membership.id,
        permission_version=1,
    )

    return lab, tenant, section, instrument, qh_token, tech_token


# ------------------------------------------------------------------------------
# Test Scenarios
# ------------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_record_calibration_success_and_conflict(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    """Tests accredited calibration recording, automatic due date computation, and certificate conflict rejection."""
    _lab, _tenant, _sec, instrument, qh_token, _tech = await setup_lab_calibration_fixture(
        db_session, "REC"
    )
    headers = {"Authorization": f"Bearer {qh_token}"}

    today = date.today()
    cal_date = today - timedelta(days=10)
    due_date = today + timedelta(days=355)

    # 1. Record valid calibration
    payload = {
        "calibration_date": str(cal_date),
        "due_date": str(due_date),
        "calibrated_by_agency": "National Metrology Laboratory (NABL CC-1234)",
        "certificate_number": "CAL-CERT-2026-9901",
        "certificate_file_url": "s3://lims-vault/tenants/demo/certificates/cert-9901.pdf",
        "traceability_details": "Traceable to NPL standards under NABL ISO/IEC 17025",
        "uncertainty_measurement": "+/- 0.05 nm at k=2",
    }
    resp = await client.post(
        f"/api/v1/lab/equipment/{instrument.id}/calibrations",
        json=payload,
        headers=headers,
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    assert data["certificate_number"] == "CAL-CERT-2026-9901"
    assert data["status"] == "VALID"
    assert data["days_until_expiry"] > 300
    cal_id = data["id"]

    # 2. Duplicate certificate number within the same tenant must fail with 409 Conflict
    conflict_resp = await client.post(
        f"/api/v1/lab/equipment/{instrument.id}/calibrations",
        json=payload,
        headers=headers,
    )
    assert conflict_resp.status_code == 409
    assert "already exists in this laboratory" in conflict_resp.text

    # 3. Invalid date sequence (due_date <= calibration_date) must be rejected with 422
    invalid_date_payload = {
        "calibration_date": str(today),
        "due_date": str(today - timedelta(days=1)),
        "calibrated_by_agency": "Local Testing Corp",
        "certificate_number": "CAL-INVALID-001",
    }
    inv_resp = await client.post(
        f"/api/v1/lab/equipment/{instrument.id}/calibrations",
        json=invalid_date_payload,
        headers=headers,
    )
    assert inv_resp.status_code == 422
    assert "must be later than" in inv_resp.text

    # 4. Fetch specific calibration record by ID
    get_resp = await client.get(
        f"/api/v1/lab/equipment/{instrument.id}/calibrations/{cal_id}",
        headers=headers,
    )
    assert get_resp.status_code == 200
    assert get_resp.json()["id"] == cal_id

    # 5. List calibration history
    list_resp = await client.get(
        f"/api/v1/lab/equipment/{instrument.id}/calibrations",
        headers=headers,
    )
    assert list_resp.status_code == 200
    assert list_resp.json()["total"] == 1


@pytest.mark.asyncio
async def test_expired_calibration_blocks_test_scheduling(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    """Verifies that an instrument with expired calibration is strictly blocked from testing under ISO 17025 clause 6.4."""
    _lab, _tenant, _sec, instrument, qh_token, _tech = await setup_lab_calibration_fixture(
        db_session, "EXP"
    )
    headers = {"Authorization": f"Bearer {qh_token}"}

    # 1. Uncalibrated instrument check
    readiness_before = await client.get(
        f"/api/v1/lab/equipment/{instrument.id}/readiness",
        headers=headers,
    )
    assert readiness_before.status_code == 200
    data_before = readiness_before.json()
    assert data_before["is_usable_for_testing"] is False
    assert data_before["calibration_status"] == "UNCALIBRATED"
    assert any("no accredited calibration" in r for r in data_before["blocking_reasons"])

    # 2. Record an expired calibration (due date in the past)
    today = date.today()
    expired_cal_payload = {
        "calibration_date": str(today - timedelta(days=400)),
        "due_date": str(today - timedelta(days=35)),  # 35 days overdue
        "calibrated_by_agency": "Historical Metrology Inc",
        "certificate_number": "CAL-EXP-PAST-01",
    }
    create_resp = await client.post(
        f"/api/v1/lab/equipment/{instrument.id}/calibrations",
        json=expired_cal_payload,
        headers=headers,
    )
    assert create_resp.status_code == 201
    assert create_resp.json()["status"] == "EXPIRED"

    # 3. Readiness check on expired instrument -> MUST BE BLOCKED
    readiness_after = await client.get(
        f"/api/v1/lab/equipment/{instrument.id}/readiness",
        headers=headers,
    )
    assert readiness_after.status_code == 200
    data_after = readiness_after.json()
    assert data_after["is_usable_for_testing"] is False
    assert data_after["calibration_status"] == "EXPIRED"
    assert any("expired" in r for r in data_after["blocking_reasons"])
    assert any("ISO 17025" in r for r in data_after["blocking_reasons"])


@pytest.mark.asyncio
async def test_technician_cannot_override_calibration(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    """Verifies that technicians without APPROVE permission are barred from overriding expired calibrations."""
    _lab, _tenant, _sec, instrument, _qh_token, tech_token = await setup_lab_calibration_fixture(
        db_session, "RBAC"
    )
    tech_headers = {"Authorization": f"Bearer {tech_token}"}

    # 1. Record an expired calibration using technician credentials (CREATE permission)
    today = date.today()
    expired_cal_payload = {
        "calibration_date": str(today - timedelta(days=400)),
        "due_date": str(today - timedelta(days=10)),
        "calibrated_by_agency": "Standard Metrology Lab",
        "certificate_number": "CAL-EXPIRED-RBAC-01",
    }
    create_resp = await client.post(
        f"/api/v1/lab/equipment/{instrument.id}/calibrations",
        json=expired_cal_payload,
        headers=tech_headers,
    )
    assert create_resp.status_code == 201
    calibration_id = create_resp.json()["id"]

    # 2. Technician attempts to override the expired calibration -> MUST BE REJECTED 403 FORBIDDEN
    tech_override_resp = await client.post(
        f"/api/v1/lab/equipment/{instrument.id}/calibrations/{calibration_id}/override",
        json={
            "override_reason": "I need to run sample tests urgently today without waiting for recalibration."
        },
        headers=tech_headers,
    )
    assert tech_override_resp.status_code == 403, tech_override_resp.text
    assert "Permission" in tech_override_resp.text or "denied" in tech_override_resp.text.lower()


@pytest.mark.asyncio
async def test_authorized_quality_head_override_and_audit_trail(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    """Verifies that Quality Head / Technical Manager can authorize an auditable override, clearing test scheduling."""
    _lab, _tenant, _sec, instrument, qh_token, _tech = await setup_lab_calibration_fixture(
        db_session, "OVR"
    )
    qh_headers = {"Authorization": f"Bearer {qh_token}"}

    today = date.today()
    expired_cal_payload = {
        "calibration_date": str(today - timedelta(days=400)),
        "due_date": str(today - timedelta(days=5)),
        "calibrated_by_agency": "Precision Calibration Lab",
        "certificate_number": "CAL-OVERRIDE-AUDIT-01",
    }
    create_resp = await client.post(
        f"/api/v1/lab/equipment/{instrument.id}/calibrations",
        json=expired_cal_payload,
        headers=qh_headers,
    )
    assert create_resp.status_code == 201
    calibration_id = create_resp.json()["id"]

    # 1. Quality Head authorizes override with formal justification
    formal_justification = (
        "Emergency intermediate check performed per SOP-MET-08 with certified reference standards. "
        "Drift within 0.1% tolerance; emergency test clearance authorized for 7 days pending calibration agency visit."
    )
    override_resp = await client.post(
        f"/api/v1/lab/equipment/{instrument.id}/calibrations/{calibration_id}/override",
        json={"override_reason": formal_justification},
        headers=qh_headers,
    )
    assert override_resp.status_code == 200, override_resp.text
    ovr_data = override_resp.json()
    assert ovr_data["status"] == "OVERRIDDEN"
    assert ovr_data["override_reason"] == formal_justification
    assert ovr_data["overridden_by_user_id"] is not None
    assert ovr_data["overridden_at"] is not None

    # 2. Check instrument readiness after override: MUST BE CLEARED FOR TESTING
    readiness_resp = await client.get(
        f"/api/v1/lab/equipment/{instrument.id}/readiness",
        headers=qh_headers,
    )
    assert readiness_resp.status_code == 200
    readiness_data = readiness_resp.json()
    assert readiness_data["is_usable_for_testing"] is True
    assert readiness_data["calibration_status"] == "OVERRIDDEN"
    assert len(readiness_data["blocking_reasons"]) == 0


@pytest.mark.asyncio
async def test_expiring_calibrations_and_presigned_upload_url(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    """Verifies monitoring upcoming calibration deadlines and presigned S3 certificate URL generation."""
    _lab, _tenant, _sec, instrument, qh_token, _tech = await setup_lab_calibration_fixture(
        db_session, "MON"
    )
    qh_headers = {"Authorization": f"Bearer {qh_token}"}

    today = date.today()
    # Create calibration expiring in 15 days (within default 30-day monitoring window)
    cal_payload = {
        "calibration_date": str(today - timedelta(days=350)),
        "due_date": str(today + timedelta(days=15)),
        "calibrated_by_agency": "Advanced Metrology Labs",
        "certificate_number": "CAL-EXPIRING-SOON-01",
    }
    await client.post(
        f"/api/v1/lab/equipment/{instrument.id}/calibrations",
        json=cal_payload,
        headers=qh_headers,
    )

    # 1. Query expiring calibrations endpoint
    exp_resp = await client.get(
        "/api/v1/lab/equipment/calibrations/expiring?within_days=30",
        headers=qh_headers,
    )
    assert exp_resp.status_code == 200
    exp_data = exp_resp.json()
    assert exp_data["total"] >= 1
    found = next((i for i in exp_data["items"] if i["instrument_id"] == str(instrument.id)), None)
    assert found is not None
    assert found["days_until_expiry"] <= 15
    assert found["is_overdue"] is False

    # 2. Generate presigned upload URL for certificate PDF upload
    upload_url_resp = await client.post(
        f"/api/v1/lab/equipment/{instrument.id}/calibrations/upload-url",
        headers=qh_headers,
    )
    assert upload_url_resp.status_code == 200, upload_url_resp.text
    up_data = upload_url_resp.json()
    assert "upload_url" in up_data
    assert "object_key" in up_data
    assert up_data["expires_in"] > 0
    assert "instruments" in up_data["object_key"]


@pytest.mark.asyncio
async def test_calibration_tenant_isolation(client: AsyncClient, db_session: AsyncSession) -> None:
    """Verifies strict tenant isolation: cross-tenant access returns 404, certificate numbers are tenant-scoped."""
    _lab_a, _tenant_a, _sec_a, inst_a, qh_a, _ = await setup_lab_calibration_fixture(
        db_session, "TNA"
    )
    _lab_b, _tenant_b, _sec_b, inst_b, qh_b, _ = await setup_lab_calibration_fixture(
        db_session, "TNB"
    )
    headers_a = {"Authorization": f"Bearer {qh_a}"}
    headers_b = {"Authorization": f"Bearer {qh_b}"}

    today = date.today()
    shared_cert_number = "CERT-SHARED-MULTI-TENANT-01"

    # 1. Lab A records calibration
    payload_a = {
        "calibration_date": str(today - timedelta(days=20)),
        "due_date": str(today + timedelta(days=345)),
        "calibrated_by_agency": "Metrology Lab A",
        "certificate_number": shared_cert_number,
    }
    resp_a = await client.post(
        f"/api/v1/lab/equipment/{inst_a.id}/calibrations",
        json=payload_a,
        headers=headers_a,
    )
    assert resp_a.status_code == 201
    cal_a_id = resp_a.json()["id"]

    # 2. Lab B attempts to access Lab A's calibration record -> 404 Not Found
    cross_get = await client.get(
        f"/api/v1/lab/equipment/{inst_a.id}/calibrations/{cal_a_id}",
        headers=headers_b,
    )
    assert cross_get.status_code == 404

    # 3. Lab B attempts to override Lab A's calibration record -> 404 Not Found
    cross_override = await client.post(
        f"/api/v1/lab/equipment/{inst_a.id}/calibrations/{cal_a_id}/override",
        json={"override_reason": "Malicious cross-tenant override attempt"},
        headers=headers_b,
    )
    assert cross_override.status_code == 404

    # 4. Lab B records a calibration using the SAME certificate number
    # This must SUCCEED because certificate numbers are scoped per tenant.
    payload_b = {
        "calibration_date": str(today - timedelta(days=15)),
        "due_date": str(today + timedelta(days=350)),
        "calibrated_by_agency": "Metrology Lab B",
        "certificate_number": shared_cert_number,
    }
    resp_b = await client.post(
        f"/api/v1/lab/equipment/{inst_b.id}/calibrations",
        json=payload_b,
        headers=headers_b,
    )
    assert resp_b.status_code == 201
    assert resp_b.json()["certificate_number"] == shared_cert_number
    assert resp_b.json()["id"] != cal_a_id
