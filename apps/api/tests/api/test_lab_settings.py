"""Integration tests for Laboratory Profile, General Localization Settings, and Section Preferences (Level L3.9).

Verifies:
1. Retrieval and automatic initialization of default laboratory operational settings.
2. Timezone validation: accepts valid IANA timezones and rejects invalid names.
3. Localization validation: date formats, time formats, currency codes, and financial year start month.
4. Laboratory profile updates with GSTIN and PAN syntax validation.
5. NABL accreditation number and expiration date management.
6. Testing section operational preferences (numbering prefix, default test mappings).
7. Strict tenant isolation preventing cross-laboratory access or modification.
"""

import uuid
from collections.abc import AsyncGenerator
from datetime import UTC, datetime, timedelta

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


async def setup_lab_user(
    session: AsyncSession, prefix: str = "SET"
) -> tuple[Laboratory, Tenant, LaboratorySection, str]:
    """Provisions a laboratory, tenant, section, and manager user with full SETTINGS permissions."""
    await set_super_admin_context(session, True)

    lab_type = (await session.execute(select(LaboratoryType))).scalars().first()
    if not lab_type:
        lab_type = LaboratoryType(name="Operational Testing Lab", code=f"TYPE_{prefix[:4]}")
        session.add(lab_type)
        await session.flush()

    lab = Laboratory(
        lab_type_id=lab_type.id,
        name=f"Laboratory {prefix}",
        legal_name=f"Laboratory {prefix} Testing Pvt Ltd",
        contact_number="+919876543210",
        official_email=f"info_{prefix}_{uuid.uuid4().hex[:4]}@lab.local",
        address_line1="456 Tech Park Way",
        city="Bengaluru",
        state="Karnataka",
        pincode="560001",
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
        employee_id=f"EMP-ADM-{uuid.uuid4().hex[:4].upper()}",
        full_name=f"Settings Admin {prefix}",
        official_email=admin_email,
        mobile_number="+919876543210",
    )
    session.add(admin_profile)
    await session.flush()

    section = LaboratorySection(
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        name="Building Materials Section",
        code=f"BM_{prefix.upper()}",
        description="Physical and mechanical testing of concrete and aggregate",
        section_manager_id=admin_profile.id,
        is_active=True,
    )
    session.add(section)
    await session.flush()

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
        (PermissionModule.SETTINGS.value, PermissionAction.EDIT.value, "all"),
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

    return lab, tenant, section, token


# ------------------------------------------------------------------------------
# Test Scenarios
# ------------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_operational_settings_and_timezone_validation(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    """Verifies retrieval, initialization, and validation of timezone, formats, and financial year."""
    lab, tenant, _, token = await setup_lab_user(db_session, prefix="TZ")
    headers = {"Authorization": f"Bearer {token}"}

    # 1. Fetch settings -> automatically initializes with defaults
    resp = await client.get("/api/v1/lab/settings/general", headers=headers)
    assert resp.status_code == 200
    data = resp.json()
    assert data["tenant_id"] == str(tenant.id)
    assert data["laboratory_id"] == str(lab.id)
    assert data["timezone"] == "Asia/Kolkata"
    assert data["date_format"] == "YYYY-MM-DD"
    assert data["time_format"] == "24H"
    assert data["currency_code"] == "INR"
    assert data["financial_year_start_month"] == 4

    # 2. Update to valid settings (America/New_York, MM/DD/YYYY, 12H, USD, start month 1)
    valid_update = {
        "timezone": "America/New_York",
        "date_format": "MM/DD/YYYY",
        "time_format": "12H",
        "currency_code": "USD",
        "financial_year_start_month": 1,
        "digital_signature_enabled": True,
    }
    update_resp = await client.put(
        "/api/v1/lab/settings/general", json=valid_update, headers=headers
    )
    assert update_resp.status_code == 200
    updated = update_resp.json()
    assert updated["timezone"] == "America/New_York"
    assert updated["date_format"] == "MM/DD/YYYY"
    assert updated["time_format"] == "12H"
    assert updated["currency_code"] == "USD"
    assert updated["financial_year_start_month"] == 1
    assert updated["digital_signature_enabled"] is True

    # 3. Invalid timezone identifier -> Rejected with 422
    bad_tz = {"timezone": "Moon/Base_Alpha"}
    resp_bad_tz = await client.put("/api/v1/lab/settings/general", json=bad_tz, headers=headers)
    assert resp_bad_tz.status_code == 422
    assert "Invalid IANA timezone" in resp_bad_tz.text

    # 4. Invalid date format -> Rejected with 422
    bad_df = {"date_format": "YYYY.MM.DD"}
    resp_bad_df = await client.put("/api/v1/lab/settings/general", json=bad_df, headers=headers)
    assert resp_bad_df.status_code == 422
    assert "Unsupported date format" in resp_bad_df.text

    # 5. Invalid time format -> Rejected with 422
    bad_tf = {"time_format": "48H"}
    resp_bad_tf = await client.put("/api/v1/lab/settings/general", json=bad_tf, headers=headers)
    assert resp_bad_tf.status_code == 422
    assert "Unsupported time format" in resp_bad_tf.text

    # 6. Invalid financial year start month (e.g. 13) -> Rejected with 422
    bad_fy = {"financial_year_start_month": 13}
    resp_bad_fy = await client.put("/api/v1/lab/settings/general", json=bad_fy, headers=headers)
    assert resp_bad_fy.status_code == 422


@pytest.mark.asyncio
async def test_laboratory_profile_and_nabl_accreditation(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    """Verifies updating laboratory profile details, GSTIN/PAN syntax, and NABL accreditation validity."""
    _, tenant, _, token = await setup_lab_user(db_session, prefix="PRF")
    headers = {"Authorization": f"Bearer {token}"}

    # 1. Update laboratory profile with valid GSTIN and PAN
    profile_payload = {
        "name": "Apex Advanced Materials Testing Lab",
        "legal_name": "Apex Materials Testing India Pvt Ltd",
        "gst_number": "27AAAAA0000A1Z5",
        "pan_number": "AAAAA0000A",
        "contact_number": "+919123456789",
        "city": "Navi Mumbai",
        "state": "Maharashtra",
        "pincode": "400703",
    }
    resp = await client.put("/api/v1/lab/settings/profile", json=profile_payload, headers=headers)
    assert resp.status_code == 200
    p_data = resp.json()
    assert p_data["name"] == "Apex Advanced Materials Testing Lab"
    assert p_data["gst_number"] == "27AAAAA0000A1Z5"
    assert p_data["pan_number"] == "AAAAA0000A"
    assert p_data["city"] == "Navi Mumbai"

    # 2. Reject invalid GSTIN syntax
    bad_gst = {"gst_number": "27INVALIDGSTIN1"}
    resp_bad_gst = await client.put("/api/v1/lab/settings/profile", json=bad_gst, headers=headers)
    assert resp_bad_gst.status_code == 422
    assert "Invalid Indian GSTIN" in resp_bad_gst.text

    # 3. Reject invalid PAN syntax
    bad_pan = {"pan_number": "1234567890"}
    resp_bad_pan = await client.put("/api/v1/lab/settings/profile", json=bad_pan, headers=headers)
    assert resp_bad_pan.status_code == 422
    assert "Invalid Indian PAN" in resp_bad_pan.text

    # 4. Update NABL accreditation information
    expiry_date = (datetime.now(UTC) + timedelta(days=730)).date().isoformat()
    nabl_payload = {
        "nabl_accreditation_number": "TC-8899",
        "nabl_valid_until": expiry_date,
        "report_header_html": "<header><h1>Apex Advanced Materials Testing Lab</h1></header>",
        "report_footer_html": "<footer><p>ISO/IEC 17025:2017 Accredited Laboratory</p></footer>",
    }
    resp_nabl = await client.put("/api/v1/lab/settings/general", json=nabl_payload, headers=headers)
    assert resp_nabl.status_code == 200
    nabl_data = resp_nabl.json()
    assert nabl_data["nabl_accreditation_number"] == "TC-8899"
    assert nabl_data["nabl_valid_until"] == expiry_date

    # 5. Consolidated settings endpoint returns profile and operational settings
    full_resp = await client.get("/api/v1/lab/settings", headers=headers)
    assert full_resp.status_code == 200
    full_data = full_resp.json()
    assert full_data["profile"]["name"] == "Apex Advanced Materials Testing Lab"
    assert full_data["operational_settings"]["nabl_accreditation_number"] == "TC-8899"


@pytest.mark.asyncio
async def test_section_operational_settings_and_tenant_isolation(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    """Verifies testing section settings management and tenant isolation."""
    _, tenant_a, section_a, token_a = await setup_lab_user(db_session, prefix="SEC_A")
    _, tenant_b, section_b, token_b = await setup_lab_user(db_session, prefix="SEC_B")

    headers_a = {"Authorization": f"Bearer {token_a}"}
    headers_b = {"Authorization": f"Bearer {token_b}"}

    # 1. Update Section A operational settings and numbering prefix
    test_id_1 = str(uuid.uuid4())
    test_id_2 = str(uuid.uuid4())
    update_sec = {
        "numbering_prefix": "BM-CONC-",
        "operational_settings": {
            "curing_tank_temperature_celsius": 27.0,
            "humidity_percent_minimum": 90,
            "sample_retention_days": 30,
        },
        "default_test_ids": [test_id_1, test_id_2],
    }
    resp_sec = await client.put(
        f"/api/v1/lab/settings/sections/{section_a.id}",
        json=update_sec,
        headers=headers_a,
    )
    assert resp_sec.status_code == 200
    sec_data = resp_sec.json()
    assert sec_data["numbering_prefix"] == "BM-CONC-"
    assert sec_data["operational_settings"]["curing_tank_temperature_celsius"] == 27.0
    assert test_id_1 in sec_data["default_test_ids"]

    # 2. List sections for Lab A
    list_resp = await client.get("/api/v1/lab/settings/sections", headers=headers_a)
    assert list_resp.status_code == 200
    sections = list_resp.json()
    assert len(sections) >= 1
    found = next((s for s in sections if s["id"] == str(section_a.id)), None)
    assert found is not None
    assert found["numbering_prefix"] == "BM-CONC-"

    # 3. Cross-Tenant Isolation: Lab B cannot read Lab A's section settings -> 404 Not Found
    resp_iso_get = await client.get(
        f"/api/v1/lab/settings/sections/{section_a.id}",
        headers=headers_b,
    )
    assert resp_iso_get.status_code == 404

    # 4. Cross-Tenant Isolation: Lab B cannot update Lab A's section settings -> 404 Not Found
    resp_iso_put = await client.put(
        f"/api/v1/lab/settings/sections/{section_a.id}",
        json={"numbering_prefix": "HACK-"},
        headers=headers_b,
    )
    assert resp_iso_put.status_code == 404
