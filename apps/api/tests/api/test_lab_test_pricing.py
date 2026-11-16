"""Integration tests for Laboratory Test Catalogue Activation, Pricing Engine, and Customer Contracts (Level L3.10).

Verifies:
1. Activating a canonical master test for a laboratory with base standard price, minimum floor price, and SAC code.
2. Price boundary validation: standard_price must be >= minimum_price (floor price invariant).
3. Conflict rejection on duplicate test activation.
4. Contractual customer-specific pricing rule configuration with date windowing and floor price enforcement.
5. Dynamic price quotation resolution: resolving customer contract rates, date window filtering, and computing SAC/GST breakdowns.
6. Fallback to standard price when no valid contract rate applies.
7. Tenant isolation: cross-tenant access between distinct laboratories is blocked (404 Not Found).
"""

import uuid
from collections.abc import AsyncGenerator
from decimal import Decimal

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
from app.modules.platform.models import PlatformAdmin, PlatformRole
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
        full_name="Catalogue Super Admin",
        email=f"admin_{uuid.uuid4().hex[:8]}@imperium.local",
        password_hash=PasswordService.hash_password("Pass123!Safe"),
        mfa_secret=totp_helper.encrypt_secret(plain_secret),
        is_mfa_enabled=True,
        is_active=True,
    )
    session.add(admin)
    await session.flush()

    token = jwt_service.create_access_token(
        subject=str(admin.id),
        audience=AUDIENCE_SUPER_ADMIN,
        user_type=UserType.PLATFORM_ADMIN.value,
    )
    return admin, token


async def setup_lab_user(
    session: AsyncSession, prefix: str = "PRC"
) -> tuple[Laboratory, Tenant, LaboratorySection, str]:
    """Provisions a laboratory, tenant, section, and manager user with full SETTINGS permissions."""
    await set_super_admin_context(session, True)

    lab_type = (await session.execute(select(LaboratoryType))).scalars().first()
    if not lab_type:
        lab_type = LaboratoryType(name="Pricing Testing Lab", code=f"TYPE_{prefix[:4]}")
        session.add(lab_type)
        await session.flush()

    lab = Laboratory(
        lab_type_id=lab_type.id,
        name=f"Laboratory {prefix}",
        legal_name=f"Laboratory {prefix} Testing Pvt Ltd",
        contact_number="+919876543210",
        official_email=f"info_{prefix}_{uuid.uuid4().hex[:4]}@lab.local",
        address_line1="789 Industrial Estate",
        city="Chennai",
        state="Tamil Nadu",
        pincode="600001",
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
        full_name=f"Pricing Admin {prefix}",
        official_email=admin_email,
        mobile_number="+919876543210",
    )
    session.add(admin_profile)
    await session.flush()

    section = LaboratorySection(
        tenant_id=tenant.id,
        laboratory_id=lab.id,
        name="Geotechnical Testing Section",
        code=f"GEO_{prefix.upper()}",
        description="Soil mechanics and foundation engineering tests",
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

    return lab, tenant, section, token


# ------------------------------------------------------------------------------
# Test Scenarios
# ------------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_enable_master_test_and_price_invariants(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    """Verifies activating a master test, base pricing, and standard >= minimum floor price invariant."""
    _, super_token = await setup_super_admin(db_session)
    lab, tenant, section, lab_token = await setup_lab_user(db_session, prefix="ENB")

    super_headers = {"Authorization": f"Bearer {super_token}"}
    lab_headers = {"Authorization": f"Bearer {lab_token}"}

    # 1. Create a platform master test
    mt_code = f"TEST_CBR_{uuid.uuid4().hex[:6].upper()}"
    mt_resp = await client.post(
        "/api/v1/super-admin/master-tests",
        json={
            "code": mt_code,
            "name": "California Bearing Ratio (CBR) Test",
            "discipline": "CIVIL",
            "sub_discipline": "Soil Mechanics",
        },
        headers=super_headers,
    )
    assert mt_resp.status_code == 201
    master_test = mt_resp.json()

    # 2. Rejection: standard_price < minimum_price -> 422 Unprocessable Content
    invalid_price_payload = {
        "master_test_id": master_test["id"],
        "section_id": str(section.id),
        "standard_price": "800.00",
        "minimum_price": "1000.00",
        "sac_code": "998346",
        "gst_rate_percent": "18.00",
        "turnaround_days": 4,
    }
    resp_inv = await client.post(
        "/api/v1/lab/catalogue/tests", json=invalid_price_payload, headers=lab_headers
    )
    assert resp_inv.status_code == 422
    assert "Standard base price" in resp_inv.text
    assert "cannot be lower than" in resp_inv.text

    # 3. Successful activation with standard_price >= minimum_price
    valid_payload = {
        "master_test_id": master_test["id"],
        "section_id": str(section.id),
        "standard_price": "1500.00",
        "minimum_price": "1000.00",
        "sac_code": "998346",
        "gst_rate_percent": "18.00",
        "is_accredited": True,
        "turnaround_days": 3,
        "is_enabled": True,
    }
    resp_act = await client.post(
        "/api/v1/lab/catalogue/tests", json=valid_payload, headers=lab_headers
    )
    assert resp_act.status_code == 201
    enabled_data = resp_act.json()
    assert enabled_data["master_test_id"] == master_test["id"]
    assert enabled_data["master_test_code"] == mt_code
    assert Decimal(enabled_data["standard_price"]) == Decimal("1500.00")
    assert Decimal(enabled_data["minimum_price"]) == Decimal("1000.00")
    assert enabled_data["sac_code"] == "998346"
    assert enabled_data["turnaround_days"] == 3

    # 4. Conflict: Attempting to activate the same test again -> 409 Conflict
    resp_dup = await client.post(
        "/api/v1/lab/catalogue/tests", json=valid_payload, headers=lab_headers
    )
    assert resp_dup.status_code == 409

    # 5. Update enabled test parameters
    update_payload = {
        "standard_price": "1650.00",
        "turnaround_days": 2,
    }
    resp_upd = await client.put(
        f"/api/v1/lab/catalogue/tests/{enabled_data['id']}",
        json=update_payload,
        headers=lab_headers,
    )
    assert resp_upd.status_code == 200
    assert Decimal(resp_upd.json()["standard_price"]) == Decimal("1650.00")
    assert resp_upd.json()["turnaround_days"] == 2


@pytest.mark.asyncio
async def test_contractual_pricing_rules_and_floor_enforcement(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    """Verifies customer-specific rate overrides, date windowing, and floor price restriction."""
    _, super_token = await setup_super_admin(db_session)
    _, tenant, section, lab_token = await setup_lab_user(db_session, prefix="RUL")

    super_headers = {"Authorization": f"Bearer {super_token}"}
    lab_headers = {"Authorization": f"Bearer {lab_token}"}

    # 1. Create and enable master test
    mt_resp = await client.post(
        "/api/v1/super-admin/master-tests",
        json={
            "code": f"TEST_ATB_{uuid.uuid4().hex[:6].upper()}",
            "name": "Atterberg Limits Soil Test",
            "discipline": "CIVIL",
        },
        headers=super_headers,
    )
    master_test = mt_resp.json()

    en_resp = await client.post(
        "/api/v1/lab/catalogue/tests",
        json={
            "master_test_id": master_test["id"],
            "section_id": str(section.id),
            "standard_price": "2000.00",
            "minimum_price": "1400.00",
        },
        headers=lab_headers,
    )
    enabled_test = en_resp.json()

    # 2. Reject contractual rate below minimum floor price (1200 < 1400) -> 422
    customer_a = str(uuid.uuid4())
    bad_rule = {
        "customer_id": customer_a,
        "rate": "1200.00",
        "effective_from": "2026-01-01",
    }
    resp_bad_rate = await client.post(
        f"/api/v1/lab/catalogue/tests/{enabled_test['id']}/pricing-rules",
        json=bad_rule,
        headers=lab_headers,
    )
    assert resp_bad_rate.status_code == 422
    assert "below the test minimum floor price" in resp_bad_rate.text

    # 3. Reject inverted contract dates (effective_to < effective_from) -> 422
    bad_dates = {
        "customer_id": customer_a,
        "rate": "1600.00",
        "effective_from": "2026-12-01",
        "effective_to": "2026-06-01",
    }
    resp_bad_dates = await client.post(
        f"/api/v1/lab/catalogue/tests/{enabled_test['id']}/pricing-rules",
        json=bad_dates,
        headers=lab_headers,
    )
    assert resp_bad_dates.status_code == 422
    assert "cannot precede" in resp_bad_dates.text

    # 4. Create valid contractual override rule
    valid_rule = {
        "customer_id": customer_a,
        "rate": "1500.00",
        "effective_from": "2026-01-01",
        "effective_to": "2026-12-31",
    }
    resp_rule = await client.post(
        f"/api/v1/lab/catalogue/tests/{enabled_test['id']}/pricing-rules",
        json=valid_rule,
        headers=lab_headers,
    )
    assert resp_rule.status_code == 201
    rule_data = resp_rule.json()
    assert rule_data["customer_id"] == customer_a
    assert Decimal(rule_data["rate"]) == Decimal("1500.00")

    # 5. List pricing rules
    list_rules_resp = await client.get(
        f"/api/v1/lab/catalogue/tests/{enabled_test['id']}/pricing-rules",
        headers=lab_headers,
    )
    assert list_rules_resp.status_code == 200
    assert len(list_rules_resp.json()) == 1


@pytest.mark.asyncio
async def test_dynamic_price_quote_calculation_and_tax_engine(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    """Verifies dynamic price resolution: contract rate vs standard rate, quantity, and GST computation."""
    _, super_token = await setup_super_admin(db_session)
    lab, tenant, section, lab_token = await setup_lab_user(db_session, prefix="QTE")

    super_headers = {"Authorization": f"Bearer {super_token}"}
    lab_headers = {"Authorization": f"Bearer {lab_token}"}

    # 1. Create master test and enable it in lab (Standard: 2000.00, Min: 1200.00, GST: 18%)
    mt_code = f"TEST_PERM_{uuid.uuid4().hex[:6].upper()}"
    mt_resp = await client.post(
        "/api/v1/super-admin/master-tests",
        json={
            "code": mt_code,
            "name": "Soil Permeability Test",
            "discipline": "CIVIL",
        },
        headers=super_headers,
    )
    master_test = mt_resp.json()

    en_resp = await client.post(
        "/api/v1/lab/catalogue/tests",
        json={
            "master_test_id": master_test["id"],
            "section_id": str(section.id),
            "standard_price": "2000.00",
            "minimum_price": "1200.00",
            "sac_code": "998346",
            "gst_rate_percent": "18.00",
        },
        headers=lab_headers,
    )
    enabled_test = en_resp.json()

    # 2. Configure contractual rate of 1500.00 for VIP Customer throughout 2026
    vip_customer_id = str(uuid.uuid4())
    await client.post(
        f"/api/v1/lab/catalogue/tests/{enabled_test['id']}/pricing-rules",
        json={
            "customer_id": vip_customer_id,
            "rate": "1500.00",
            "effective_from": "2026-01-01",
            "effective_to": "2026-12-31",
        },
        headers=lab_headers,
    )

    # 3. Calculate quote for general customer (No contract): Resolves STANDARD_RATE
    # Qty = 2 @ 2000.00 = 4000.00, GST 18% = 720.00, Total = 4720.00
    gen_quote_payload = {
        "master_test_id": master_test["id"],
        "customer_id": None,
        "execution_date": "2026-06-15",
        "quantity": 2,
    }
    resp_gen = await client.post(
        "/api/v1/lab/catalogue/calculate-quote", json=gen_quote_payload, headers=lab_headers
    )
    assert resp_gen.status_code == 200
    gen_quote = resp_gen.json()
    assert gen_quote["pricing_source"] == "STANDARD_RATE"
    assert Decimal(gen_quote["unit_rate"]) == Decimal("2000.00")
    assert Decimal(gen_quote["subtotal"]) == Decimal("4000.00")
    assert Decimal(gen_quote["gst_amount"]) == Decimal("720.00")
    assert Decimal(gen_quote["total_price"]) == Decimal("4720.00")
    assert gen_quote["sac_code"] == "998346"

    # 4. Calculate quote for VIP Customer within contract date: Resolves CONTRACT_RATE
    # Qty = 3 @ 1500.00 = 4500.00, GST 18% = 810.00, Total = 5310.00
    vip_quote_payload = {
        "master_test_id": master_test["id"],
        "customer_id": vip_customer_id,
        "execution_date": "2026-06-15",
        "quantity": 3,
    }
    resp_vip = await client.post(
        "/api/v1/lab/catalogue/calculate-quote", json=vip_quote_payload, headers=lab_headers
    )
    assert resp_vip.status_code == 200
    vip_quote = resp_vip.json()
    assert vip_quote["pricing_source"] == "CONTRACT_RATE"
    assert Decimal(vip_quote["unit_rate"]) == Decimal("1500.00")
    assert Decimal(vip_quote["subtotal"]) == Decimal("4500.00")
    assert Decimal(vip_quote["gst_amount"]) == Decimal("810.00")
    assert Decimal(vip_quote["total_price"]) == Decimal("5310.00")

    # 5. Calculate quote for VIP Customer outside contract date (e.g. 2027): Falls back to STANDARD_RATE
    expired_quote_payload = {
        "master_test_id": master_test["id"],
        "customer_id": vip_customer_id,
        "execution_date": "2027-01-15",
        "quantity": 1,
    }
    resp_exp = await client.post(
        "/api/v1/lab/catalogue/calculate-quote", json=expired_quote_payload, headers=lab_headers
    )
    assert resp_exp.status_code == 200
    assert resp_exp.json()["pricing_source"] == "STANDARD_RATE"
    assert Decimal(resp_exp.json()["unit_rate"]) == Decimal("2000.00")

    # 6. Tenant isolation: Lab B cannot view or modify Lab A's enabled test -> 404 Not Found
    _, _, _, lab_b_token = await setup_lab_user(db_session, prefix="ISOL")
    b_headers = {"Authorization": f"Bearer {lab_b_token}"}

    resp_b_get = await client.get(
        f"/api/v1/lab/catalogue/tests/{enabled_test['id']}", headers=b_headers
    )
    assert resp_b_get.status_code == 404

    resp_b_put = await client.put(
        f"/api/v1/lab/catalogue/tests/{enabled_test['id']}",
        json={"standard_price": "9999.00"},
        headers=b_headers,
    )
    assert resp_b_put.status_code == 404
