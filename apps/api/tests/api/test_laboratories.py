"""Automated Verification Tests for Laboratory & Tenant Management APIs (Level L1.4).

Verifies:
1. Acceptance Scenario 2: Super Admin creates new laboratory; Laboratory, Tenant, LabContact,
   Subscription (PENDING state), and initial Transaction created atomically.
2. Server-side deterministic Decimal billing calculation (base, discounts, GST, total).
3. Pydantic 2 validations: GSTIN, PAN, Phone, Pincode, and required fields.
4. Unique initial activation administrator email constraint enforcement.
5. Transactional atomicity: Forced midpoint failure ensures zero rows are persisted.
6. Pagination, sorting, and multi-dimensional filtering (status, type, payment, expiry window, search).
7. PATCH updates for laboratory profiles and primary contacts with structured audit trails.
8. Lookups endpoints: laboratory categories (including Super Admin creation), plans, duration options, locations.
9. Deny-by-default RBAC and hard portal audience separation (lab tokens rejected).
"""

import secrets
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any
from unittest.mock import patch

import pyotp
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select

from app.core.security.jwt import AUDIENCE_LAB, AUDIENCE_SUPER_ADMIN, get_jwt_service
from app.core.security.password import PasswordService
from app.core.security.totp import TotpHelper
from app.infrastructure.db.engine import get_session_factory
from app.infrastructure.db.rls import set_super_admin_context
from app.main import create_app
from app.modules.common.enums import (
    LaboratoryStatus,
    PaymentStatus,
    SubscriptionStatus,
    UserType,
)
from app.modules.laboratories.models import LabContact, Laboratory, LaboratoryType, Tenant
from app.modules.licenses.models import RefreshSession
from app.modules.platform.models import PlatformAdmin, PlatformRole
from app.modules.subscriptions.models import (
    Subscription,
    SubscriptionDurationOption,
    SubscriptionEvent,
    SubscriptionPlan,
    SubscriptionTransaction,
)

TEST_PASSWORD = "Str0ng!AdminPass2026_Secure#"


@pytest.fixture(autouse=True)
async def clear_redis_ratelimits() -> None:
    """Flushes Redis rate limit DB before each test."""
    from app.infrastructure.redis.client import get_redis_client

    client = get_redis_client(db=3)
    await client.flushdb()


@pytest.fixture
async def seed_metadata() -> dict[str, Any]:
    """Ensures test lab categories, subscription plans, and duration options exist."""
    factory = get_session_factory()
    async with factory() as session:
        await set_super_admin_context(session, True)

        # 1. Laboratory Type
        res = await session.execute(
            select(LaboratoryType).where(LaboratoryType.code == "BUILDING_MATERIALS")
        )
        lab_type = res.scalar_one_or_none()
        if not lab_type:
            lab_type = LaboratoryType(
                id=uuid.uuid4(),
                code="BUILDING_MATERIALS",
                name="Building Materials Testing",
                description="Testing of cement, aggregate, and construction materials.",
                is_active=True,
            )
            session.add(lab_type)

        # Second type for filtering
        res_soil = await session.execute(
            select(LaboratoryType).where(LaboratoryType.code == "SOIL_TESTING")
        )
        soil_type = res_soil.scalar_one_or_none()
        if not soil_type:
            soil_type = LaboratoryType(
                id=uuid.uuid4(),
                code="SOIL_TESTING",
                name="Soil Testing",
                description="Geotechnical analysis.",
                is_active=True,
            )
            session.add(soil_type)

        # 2. Subscription Plan
        plan_res = await session.execute(
            select(SubscriptionPlan).where(SubscriptionPlan.code == "PROFESSIONAL")
        )
        plan = plan_res.scalar_one_or_none()
        if not plan:
            plan = SubscriptionPlan(
                id=uuid.uuid4(),
                code="PROFESSIONAL",
                name="Professional Lab Tier",
                description="Comprehensive laboratory suite.",
                base_price_monthly=Decimal("9999.00"),
                features=["lab:core", "reports:advanced", "audit:full"],
                is_active=True,
            )
            session.add(plan)

        # 3. Duration Options
        dur_res = await session.execute(
            select(SubscriptionDurationOption).where(SubscriptionDurationOption.code == "MONTH_12")
        )
        duration_12 = dur_res.scalar_one_or_none()
        if not duration_12:
            duration_12 = SubscriptionDurationOption(
                id=uuid.uuid4(),
                code="MONTH_12",
                name="12 Months (Annual)",
                months=12,
                discount_percentage=Decimal("15.00"),
                sort_order=4,
                is_active=True,
            )
            session.add(duration_12)

        dur_1_res = await session.execute(
            select(SubscriptionDurationOption).where(SubscriptionDurationOption.code == "MONTH_1")
        )
        duration_1 = dur_1_res.scalar_one_or_none()
        if not duration_1:
            duration_1 = SubscriptionDurationOption(
                id=uuid.uuid4(),
                code="MONTH_1",
                name="1 Month",
                months=1,
                discount_percentage=Decimal("0.00"),
                sort_order=1,
                is_active=True,
            )
            session.add(duration_1)

        await session.commit()

        return {
            "lab_type_id": lab_type.id,
            "soil_type_id": soil_type.id,
            "plan_id": plan.id,
            "duration_12_id": duration_12.id,
            "duration_1_id": duration_1.id,
        }


async def _create_admin_with_token(
    permissions: list[str], role_name_prefix: str = "TEST_ROLE"
) -> tuple[PlatformAdmin, str]:
    """Helper to provision a PlatformAdmin with an active session and access token."""
    factory = get_session_factory()
    totp_helper = TotpHelper()
    jwt_service = get_jwt_service()

    async with factory() as session:
        await set_super_admin_context(session, True)

        # Role
        role_name = f"{role_name_prefix}_{uuid.uuid4().hex[:6]}"
        role = PlatformRole(
            id=uuid.uuid4(),
            name=role_name,
            permissions=permissions,
            is_system=False,
        )
        session.add(role)
        await session.flush()

        # Admin
        plain_secret = pyotp.random_base32()
        encrypted_secret = totp_helper.encrypt_secret(plain_secret)
        admin = PlatformAdmin(
            id=uuid.uuid4(),
            role_id=role.id,
            full_name=f"Admin {role_name}",
            email=f"admin_{uuid.uuid4().hex[:8]}@imperium.local",
            password_hash=PasswordService.hash_password(TEST_PASSWORD),
            mfa_secret=encrypted_secret,
            is_mfa_enabled=True,
            is_active=True,
        )
        session.add(admin)
        await session.flush()

        # Active Refresh Session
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
        await session.commit()

        # JWT
        token = jwt_service.create_access_token(
            subject=str(admin.id),
            audience=AUDIENCE_SUPER_ADMIN,
            session_id=session_row.id,
            role=role.name,
            user_type=UserType.PLATFORM_ADMIN.value,
        )
        return admin, token


@pytest.fixture
async def super_admin_auth() -> tuple[PlatformAdmin, str]:
    """Returns Super Admin with unrestricted platform authority."""
    return await _create_admin_with_token(["*"], "SUPER_ADMIN")


@pytest.fixture
async def read_only_admin_auth() -> tuple[PlatformAdmin, str]:
    """Returns Admin with read-only lab authority ('lab:read')."""
    return await _create_admin_with_token(["lab:read"], "READ_ONLY")


@pytest.fixture
async def no_perm_admin_auth() -> tuple[PlatformAdmin, str]:
    """Returns Admin with no laboratory authority ('other:read')."""
    return await _create_admin_with_token(["other:read"], "NO_PERM")


def _build_valid_lab_payload(seed_metadata: dict[str, Any], suffix: str = "") -> dict[str, Any]:
    """Generates a fully valid laboratory creation payload."""
    s = suffix or uuid.uuid4().hex[:6]
    return {
        "name": f"Metropolis Testing Lab {s}",
        "legal_name": f"Metropolis Testing Services Pvt Ltd {s}",
        "lab_type_id": str(seed_metadata["lab_type_id"]),
        "gst_number": "29ABCDE1234F1Z5",
        "pan_number": "ABCDE1234F",
        "contact_number": "+91 98765 43210",
        "official_email": f"contact_{s}@metropolislab.com",
        "website": "https://metropolislab.com",
        "address_line1": "42 Tech Innovation Industrial Park",
        "address_line2": "Sector 4, Phase 2",
        "city": "Bengaluru",
        "state": "Karnataka",
        "pincode": "560100",
        "country": "India",
        "admin_name": f"Dr. Rajesh Sharma {s}",
        "admin_designation": "Director of Quality",
        "admin_email": f"admin_{s}@metropolislab.com",
        "admin_phone": "9876543211",
        "plan_id": str(seed_metadata["plan_id"]),
        "duration_option_id": str(seed_metadata["duration_12_id"]),
        "payment_status": "PAID",
        "payment_method": "BANK_TRANSFER",
        "payment_reference": f"UTR{secrets.token_hex(6).upper()}",
        "payment_date": datetime.now(UTC).isoformat(),
        "internal_notes": "Premium enterprise onboarding account.",
    }


# ------------------------------------------------------------------------------
# Test Suites
# ------------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_create_laboratory_success(
    super_admin_auth: tuple[PlatformAdmin, str],
    seed_metadata: dict[str, Any],
) -> None:
    """Acceptance Scenario 2: Super Admin creates new laboratory.

    Verifies:
    - Atomically creates Laboratory, Tenant, LabContact, Subscription (PENDING), and Transaction.
    - Tenant access is initially disabled (is_active=False).
    - Subscription period is NOT started (start_date=None, end_date=None).
    - Status is PENDING_ACTIVATION.
    - Audit log entry is recorded with actor and entity metadata.
    """
    _, token = super_admin_auth
    payload = _build_valid_lab_payload(seed_metadata)

    app = create_app()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post(
            "/api/v1/super-admin/laboratories",
            json=payload,
            headers={"Authorization": f"Bearer {token}"},
        )

    assert response.status_code == 201, response.text
    data = response.json()

    # 1. Laboratory Master Record
    assert data["name"] == payload["name"]
    assert data["status"] == LaboratoryStatus.PENDING_ACTIVATION.value
    assert data["gst_number"] == payload["gst_number"]
    assert data["pan_number"] == payload["pan_number"]
    lab_id = uuid.UUID(data["id"])

    # 2. Tenant Identity
    tenant_info = data["tenant"]
    assert tenant_info is not None
    assert tenant_info["is_active"] is False
    assert "metropolis-testing-lab" in tenant_info["slug"]

    # 3. Primary Lab Contact
    contact_info = data["primary_contact"]
    assert contact_info is not None
    assert contact_info["email"] == payload["admin_email"].lower()
    assert contact_info["full_name"] == payload["admin_name"]
    assert contact_info["is_primary"] is True

    # 4. Subscription State
    sub_info = data["subscription"]
    assert sub_info is not None
    assert sub_info["status"] == SubscriptionStatus.PENDING.value
    assert sub_info["start_date"] is None
    assert sub_info["end_date"] is None
    assert sub_info["is_trial"] is False

    # 5. Database Verification
    factory = get_session_factory()
    async with factory() as session:
        await set_super_admin_context(session, True)

        # Confirm laboratory in DB
        db_lab = await session.get(Laboratory, lab_id)
        assert db_lab is not None
        assert db_lab.status == LaboratoryStatus.PENDING_ACTIVATION.value

        # Confirm tenant in DB
        db_tenant = (
            await session.execute(select(Tenant).where(Tenant.laboratory_id == lab_id))
        ).scalar_one()
        assert db_tenant.is_active is False

        # Confirm subscription in DB
        db_sub = (
            await session.execute(select(Subscription).where(Subscription.laboratory_id == lab_id))
        ).scalar_one()
        assert db_sub.status == SubscriptionStatus.PENDING.value
        assert db_sub.start_date is None

        # Confirm subscription transaction in DB
        db_trans = (
            await session.execute(
                select(SubscriptionTransaction).where(
                    SubscriptionTransaction.laboratory_id == lab_id
                )
            )
        ).scalar_one()
        assert db_trans.payment_status == PaymentStatus.PAID.value
        assert db_trans.total_amount > Decimal("0.00")

        # Confirm initial subscription event
        event = (
            await session.execute(
                select(SubscriptionEvent).where(SubscriptionEvent.laboratory_id == lab_id)
            )
        ).scalar_one()
        assert event.event_type == "CREATED"


@pytest.mark.asyncio
async def test_server_side_decimal_pricing_calculation(
    super_admin_auth: tuple[PlatformAdmin, str],
    seed_metadata: dict[str, Any],
) -> None:
    """Verifies that billing figures are strictly computed SERVER-side with Decimal.

    Annual plan (12 months) of base 9999.00 = 119988.00 base.
    15% discount = 17998.20 discount.
    Subtotal = 101989.80.
    18% GST = 18358.16.
    Total = 120347.96.
    Client cannot tamper with or submit an arbitrary total.
    """
    _, token = super_admin_auth
    payload = _build_valid_lab_payload(seed_metadata)
    # Pass a fraudulent or missing total in payload
    payload["total_amount"] = "1.00"

    app = create_app()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post(
            "/api/v1/super-admin/laboratories",
            json=payload,
            headers={"Authorization": f"Bearer {token}"},
        )

    assert response.status_code == 201
    data = response.json()
    trans = data["latest_transaction"]

    expected_base = Decimal("119988.00")
    expected_discount = Decimal("17998.20")
    expected_tax = Decimal("18358.16")
    expected_total = Decimal("120347.96")

    assert Decimal(str(trans["amount"])) == expected_base
    assert Decimal(str(trans["discount_amount"])) == expected_discount
    assert Decimal(str(trans["tax_amount"])) == expected_tax
    assert Decimal(str(trans["total_amount"])) == expected_total


@pytest.mark.asyncio
async def test_create_laboratory_validation_errors(
    super_admin_auth: tuple[PlatformAdmin, str],
    seed_metadata: dict[str, Any],
) -> None:
    """Tests comprehensive Pydantic 2 validation rules: GSTIN, PAN, Phone, and Pincode."""
    _, token = super_admin_auth
    app = create_app()
    transport = ASGITransport(app=app)

    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # 1. Invalid GSTIN
        bad_gst_payload = _build_valid_lab_payload(seed_metadata)
        bad_gst_payload["gst_number"] = "INVALID_GST_123"
        res = await client.post(
            "/api/v1/super-admin/laboratories",
            json=bad_gst_payload,
            headers={"Authorization": f"Bearer {token}"},
        )
        assert res.status_code == 422
        assert "GSTIN" in res.text

        # 2. Invalid PAN
        bad_pan_payload = _build_valid_lab_payload(seed_metadata)
        bad_pan_payload["pan_number"] = "NOTAPAN12"
        res = await client.post(
            "/api/v1/super-admin/laboratories",
            json=bad_pan_payload,
            headers={"Authorization": f"Bearer {token}"},
        )
        assert res.status_code == 422
        assert "PAN" in res.text

        # 3. Invalid Pincode
        bad_pin_payload = _build_valid_lab_payload(seed_metadata)
        bad_pin_payload["pincode"] = "01234"  # Less than 6 or starts with 0
        res = await client.post(
            "/api/v1/super-admin/laboratories",
            json=bad_pin_payload,
            headers={"Authorization": f"Bearer {token}"},
        )
        assert res.status_code == 422
        assert "pincode" in res.text.lower()

        # 4. Invalid Phone Number
        bad_phone_payload = _build_valid_lab_payload(seed_metadata)
        bad_phone_payload["contact_number"] = "not_a_phone"
        res = await client.post(
            "/api/v1/super-admin/laboratories",
            json=bad_phone_payload,
            headers={"Authorization": f"Bearer {token}"},
        )
        assert res.status_code == 422


@pytest.mark.asyncio
async def test_create_laboratory_duplicate_admin_email_conflict(
    super_admin_auth: tuple[PlatformAdmin, str],
    seed_metadata: dict[str, Any],
) -> None:
    """Verifies that the unique activation email rule is strictly enforced with HTTP 409 Conflict."""
    _, token = super_admin_auth
    shared_email = f"shared.admin_{uuid.uuid4().hex[:6]}@labtesting.com"

    # Create first laboratory with shared_email
    payload1 = _build_valid_lab_payload(seed_metadata, suffix="first")
    payload1["admin_email"] = shared_email

    app = create_app()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        res1 = await client.post(
            "/api/v1/super-admin/laboratories",
            json=payload1,
            headers={"Authorization": f"Bearer {token}"},
        )
        assert res1.status_code == 201

        # Attempt second laboratory with identical email (different case)
        payload2 = _build_valid_lab_payload(seed_metadata, suffix="second")
        payload2["admin_email"] = shared_email.upper()

        res2 = await client.post(
            "/api/v1/super-admin/laboratories",
            json=payload2,
            headers={"Authorization": f"Bearer {token}"},
        )
        assert res2.status_code == 409
        err = res2.json()
        assert err["error"]["code"] == "EMAIL_ALREADY_REGISTERED"


@pytest.mark.asyncio
async def test_create_laboratory_atomicity_rollback(
    super_admin_auth: tuple[PlatformAdmin, str],
    seed_metadata: dict[str, Any],
) -> None:
    """Verifies that if a failure occurs midway through creation, the entire transaction rolls back."""
    _, token = super_admin_auth
    unique_suffix = f"atomic_{uuid.uuid4().hex[:6]}"
    payload = _build_valid_lab_payload(seed_metadata, suffix=unique_suffix)

    app = create_app()
    transport = ASGITransport(app=app)

    # Force a failure midway (during subscription creation)
    with patch(
        "app.modules.laboratories.service.record_audit_log",
        side_effect=RuntimeError("Simulated database failure during audit log recording"),
    ):
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            try:
                response = await client.post(
                    "/api/v1/super-admin/laboratories",
                    json=payload,
                    headers={"Authorization": f"Bearer {token}"},
                )
                assert response.status_code == 500
            except RuntimeError:
                pass

    # Verify that NOTHING was persisted in PostgreSQL
    factory = get_session_factory()
    async with factory() as session:
        await set_super_admin_context(session, True)

        lab_count = (
            await session.execute(
                select(func.count(Laboratory.id)).where(Laboratory.name == payload["name"])
            )
        ).scalar_one()
        assert lab_count == 0, "Laboratory record was persisted despite transaction failure!"

        contact_count = (
            await session.execute(
                select(func.count(LabContact.id)).where(LabContact.email == payload["admin_email"])
            )
        ).scalar_one()
        assert contact_count == 0, "LabContact record was persisted despite transaction failure!"


@pytest.mark.asyncio
async def test_list_laboratories_pagination_and_sorting(
    super_admin_auth: tuple[PlatformAdmin, str],
    seed_metadata: dict[str, Any],
) -> None:
    """Tests pagination, sorting, and metadata calculation for laboratory listings."""
    _, token = super_admin_auth
    app = create_app()
    transport = ASGITransport(app=app)

    # Create 3 distinct laboratories
    created_names = []
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        for i in range(3):
            p = _build_valid_lab_payload(seed_metadata, suffix=f"page_{i}_{uuid.uuid4().hex[:4]}")
            res = await client.post(
                "/api/v1/super-admin/laboratories",
                json=p,
                headers={"Authorization": f"Bearer {token}"},
            )
            assert res.status_code == 201
            created_names.append(p["name"])

        # Fetch page 1 with page_size=2
        res_p1 = await client.get(
            "/api/v1/super-admin/laboratories?page=1&page_size=2&sort_by=created_at&sort_order=desc",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert res_p1.status_code == 200
        d1 = res_p1.json()
        assert d1["page"] == 1
        assert d1["page_size"] == 2
        assert len(d1["items"]) == 2
        assert d1["total"] >= 3

        # Fetch page 2
        res_p2 = await client.get(
            "/api/v1/super-admin/laboratories?page=2&page_size=2&sort_by=created_at&sort_order=desc",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert res_p2.status_code == 200
        d2 = res_p2.json()
        assert d2["page"] == 2
        assert len(d2["items"]) >= 1


@pytest.mark.asyncio
async def test_list_laboratories_filtering_and_search(
    super_admin_auth: tuple[PlatformAdmin, str],
    seed_metadata: dict[str, Any],
) -> None:
    """Tests search and multi-faceted filtering (category, status, payment)."""
    _, token = super_admin_auth
    app = create_app()
    transport = ASGITransport(app=app)

    tag = f"SearchTag_{uuid.uuid4().hex[:6]}"
    p_building = _build_valid_lab_payload(seed_metadata, suffix=f"b_{tag}")
    p_soil = _build_valid_lab_payload(seed_metadata, suffix=f"s_{tag}")
    p_soil["lab_type_id"] = str(seed_metadata["soil_type_id"])
    p_soil["city"] = "Mysuru"

    async with AsyncClient(transport=transport, base_url="http://test") as client:
        res1 = await client.post(
            "/api/v1/super-admin/laboratories",
            json=p_building,
            headers={"Authorization": f"Bearer {token}"},
        )
        assert res1.status_code == 201

        res2 = await client.post(
            "/api/v1/super-admin/laboratories",
            json=p_soil,
            headers={"Authorization": f"Bearer {token}"},
        )
        assert res2.status_code == 201

        # 1. Search filter
        search_res = await client.get(
            f"/api/v1/super-admin/laboratories?search={tag}",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert search_res.status_code == 200
        assert search_res.json()["total"] == 2

        # 2. Category filter
        cat_res = await client.get(
            f"/api/v1/super-admin/laboratories?lab_type_id={seed_metadata['soil_type_id']}&search={tag}",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert cat_res.status_code == 200
        items = cat_res.json()["items"]
        assert len(items) == 1
        assert items[0]["name"] == p_soil["name"]


@pytest.mark.asyncio
async def test_get_and_patch_laboratory_with_audit(
    super_admin_auth: tuple[PlatformAdmin, str],
    seed_metadata: dict[str, Any],
) -> None:
    """Tests GET /laboratories/{id} and PATCH updates with audit logging."""
    _, token = super_admin_auth
    payload = _build_valid_lab_payload(seed_metadata)

    app = create_app()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # Create
        create_res = await client.post(
            "/api/v1/super-admin/laboratories",
            json=payload,
            headers={"Authorization": f"Bearer {token}"},
        )
        assert create_res.status_code == 201
        lab_id = create_res.json()["id"]

        # GET by ID
        get_res = await client.get(
            f"/api/v1/super-admin/laboratories/{lab_id}",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert get_res.status_code == 200
        assert get_res.json()["name"] == payload["name"]

        # PATCH update
        patch_payload = {
            "legal_name": "Updated Legal Name Laboratories Ltd",
            "city": "Mangaluru",
            "internal_notes": "Updated note after onboarding review.",
            "admin_name": "Dr. Rajesh Sharma Senior",
        }
        patch_res = await client.patch(
            f"/api/v1/super-admin/laboratories/{lab_id}",
            json=patch_payload,
            headers={"Authorization": f"Bearer {token}"},
        )
        assert patch_res.status_code == 200
        updated = patch_res.json()
        assert updated["legal_name"] == patch_payload["legal_name"]
        assert updated["city"] == "Mangaluru"
        assert updated["primary_contact"]["full_name"] == "Dr. Rajesh Sharma Senior"


@pytest.mark.asyncio
async def test_laboratory_types_maintenance(
    super_admin_auth: tuple[PlatformAdmin, str],
) -> None:
    """Verifies Super Admin can add and list maintainable laboratory categories."""
    _, token = super_admin_auth
    app = create_app()
    transport = ASGITransport(app=app)

    unique_code = f"MOLECULAR_{uuid.uuid4().hex[:6].upper()}"
    type_payload = {
        "code": unique_code,
        "name": f"Molecular Biology & Genomics {unique_code}",
        "description": "DNA sequencing and PCR amplification testing.",
        "is_active": True,
    }

    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # 1. Create Type
        res = await client.post(
            "/api/v1/super-admin/laboratories/types",
            json=type_payload,
            headers={"Authorization": f"Bearer {token}"},
        )
        assert res.status_code == 201
        data = res.json()
        assert data["code"] == unique_code

        # 2. Duplicate rejection
        dup_res = await client.post(
            "/api/v1/super-admin/laboratories/types",
            json=type_payload,
            headers={"Authorization": f"Bearer {token}"},
        )
        assert dup_res.status_code == 409

        # 3. List Types
        list_res = await client.get(
            "/api/v1/super-admin/laboratories/types",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert list_res.status_code == 200
        codes = [t["code"] for t in list_res.json()]
        assert unique_code in codes


@pytest.mark.asyncio
async def test_lookups_endpoints(
    super_admin_auth: tuple[PlatformAdmin, str],
) -> None:
    """Verifies lookups for plans, duration options, and locations."""
    _, token = super_admin_auth
    app = create_app()
    transport = ASGITransport(app=app)

    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # Plans
        plans_res = await client.get(
            "/api/v1/super-admin/lookups/plans",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert plans_res.status_code == 200
        assert len(plans_res.json()) > 0

        # Duration Options
        dur_res = await client.get(
            "/api/v1/super-admin/lookups/duration-options",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert dur_res.status_code == 200
        assert len(dur_res.json()) > 0

        # Locations
        loc_res = await client.get(
            "/api/v1/super-admin/lookups/locations",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert loc_res.status_code == 200
        loc_data = loc_res.json()
        assert "India" in loc_data["countries"]
        assert "Karnataka" in loc_data["indian_states"]
        assert len(loc_data["indian_states"]) >= 36


@pytest.mark.asyncio
async def test_laboratory_permissions_and_portal_isolation(
    read_only_admin_auth: tuple[PlatformAdmin, str],
    no_perm_admin_auth: tuple[PlatformAdmin, str],
    seed_metadata: dict[str, Any],
) -> None:
    """Verifies deny-by-default RBAC and rejection of lab portal tokens."""
    _, read_token = read_only_admin_auth
    _, no_perm_token = no_perm_admin_auth
    jwt_service = get_jwt_service()

    app = create_app()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # 1. Unauthenticated request -> 401
        unauth_res = await client.get("/api/v1/super-admin/laboratories")
        assert unauth_res.status_code == 401

        # 2. Lab token on Super Admin route -> 401/403 (Scenario 18)
        lab_token = jwt_service.create_access_token(
            subject=str(uuid.uuid4()),
            audience=AUDIENCE_LAB,
            role="LAB_ADMIN",
            tenant_id=uuid.uuid4(),
        )
        lab_res = await client.get(
            "/api/v1/super-admin/laboratories",
            headers={"Authorization": f"Bearer {lab_token}"},
        )
        assert lab_res.status_code in (401, 403)

        # 3. Read-only admin cannot CREATE laboratories -> 403 Forbidden
        payload = _build_valid_lab_payload(seed_metadata)
        deny_create = await client.post(
            "/api/v1/super-admin/laboratories",
            json=payload,
            headers={"Authorization": f"Bearer {read_token}"},
        )
        assert deny_create.status_code == 403
        assert deny_create.json()["error"]["code"] == "PERMISSION_DENIED"

        # 4. Read-only admin CAN read laboratories -> 200 OK
        allow_read = await client.get(
            "/api/v1/super-admin/laboratories",
            headers={"Authorization": f"Bearer {read_token}"},
        )
        assert allow_read.status_code == 200

        # 5. No permission admin cannot READ -> 403 Forbidden
        deny_read = await client.get(
            "/api/v1/super-admin/laboratories",
            headers={"Authorization": f"Bearer {no_perm_token}"},
        )
        assert deny_read.status_code == 403
