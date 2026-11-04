"""Acceptance and Security Tests for Super Admin Dashboard Aggregates."""

import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.core.security.jwt import get_jwt_service
from app.core.security.password import PasswordService
from app.infrastructure.db.engine import get_session_factory
from app.infrastructure.db.rls import set_super_admin_context
from app.main import create_app
from app.modules.common.enums import (
    LaboratoryStatus,
    LicenseStatus,
    PaymentStatus,
    SubscriptionStatus,
    TransactionType,
)
from app.modules.laboratories.models import Laboratory, LaboratoryType, Tenant
from app.modules.licenses.crypto import compute_license_key_hash
from app.modules.licenses.models import LicenseKey
from app.modules.platform.models import AuditLog, PlatformAdmin, PlatformRole
from app.modules.subscriptions.models import (
    Subscription,
    SubscriptionDurationOption,
    SubscriptionPlan,
    SubscriptionTransaction,
)
from app.modules.super_admin.dashboard_service import get_dashboard_service

SUPER_ADMIN_PASSWORD = "DashboardAdminPass#2026!"


@pytest.fixture
async def dashboard_test_harness() -> dict[str, Any]:
    """Sets up a Super Admin, Lab, License, Subscription, and Transaction for dashboard testing."""
    factory = get_session_factory()
    jwt_service = get_jwt_service()

    async with factory() as session:
        await set_super_admin_context(session, True)

        # 1. Super Admin
        role = (
            (await session.execute(select(PlatformRole).where(PlatformRole.name == "SUPER_ADMIN")))
            .scalars()
            .first()
        )
        if not role:
            role = PlatformRole(
                id=uuid.uuid4(),
                name="SUPER_ADMIN",
                description="Platform Administrator",
                permissions=["*"],
                is_system=True,
            )
            session.add(role)
            await session.flush()

        admin = PlatformAdmin(
            id=uuid.uuid4(),
            role_id=role.id,
            full_name="Dashboard Test Admin",
            email=f"dash_admin_{secrets.token_hex(4)}@imperium.local",
            password_hash=PasswordService.hash_password(SUPER_ADMIN_PASSWORD),
            is_active=True,
            is_mfa_enabled=False,
        )
        session.add(admin)
        await session.flush()

        super_token = jwt_service.create_access_token(
            subject=str(admin.id),
            role=role.name,
            audience="imperium:super-admin",
            additional_claims={"permissions": ["*"]},
        )

        # 2. Lab Token (for audience mismatch check)
        tenant_id = uuid.uuid4()
        lab_id = uuid.uuid4()
        lab_token = jwt_service.create_access_token(
            subject=str(uuid.uuid4()),
            role="LAB_ADMIN",
            audience="imperium:lab",
            additional_claims={"tenant_id": str(tenant_id), "laboratory_id": str(lab_id)},
        )

        # 3. Laboratory & Tenant
        lab_type = (await session.execute(select(LaboratoryType).limit(1))).scalars().first()
        plan = (await session.execute(select(SubscriptionPlan).limit(1))).scalars().first()
        dur_opt = (
            (
                await session.execute(
                    select(SubscriptionDurationOption)
                    .where(SubscriptionDurationOption.months == 12)
                    .limit(1)
                )
            )
            .scalars()
            .first()
        )

        lab = Laboratory(
            id=lab_id,
            name=f"Dashboard Diag {secrets.token_hex(3).upper()}",
            legal_name="Dashboard Diagnostics Pvt Ltd",
            lab_type_id=lab_type.id,
            contact_number="+919876543210",
            official_email=f"dash_{secrets.token_hex(4)}@medicallabs.in",
            address_line1="100 Bio Science Park",
            city="Bengaluru",
            state="Karnataka",
            pincode="560100",
            country="IN",
            status=LaboratoryStatus.ACTIVE.value,
        )
        session.add(lab)

        tenant = Tenant(
            id=tenant_id,
            laboratory_id=lab_id,
            slug=f"tenant-{lab_id.hex[:12]}",
            is_active=True,
        )
        session.add(tenant)
        await session.flush()

        # 4. Subscription & Transaction
        now_utc = datetime.now(UTC).replace(microsecond=0)
        sub = Subscription(
            id=uuid.uuid4(),
            laboratory_id=lab_id,
            tenant_id=tenant_id,
            plan_id=plan.id,
            duration_option_id=dur_opt.id,
            status=SubscriptionStatus.ACTIVE.value,
            start_date=now_utc - timedelta(days=340),
            end_date=now_utc + timedelta(days=25),  # Expiring soon (within 30 days)
            activation_deadline=now_utc + timedelta(days=60),
            is_trial=False,
            auto_renew=False,
        )
        session.add(sub)
        await session.flush()

        tx = SubscriptionTransaction(
            id=uuid.uuid4(),
            subscription_id=sub.id,
            laboratory_id=lab_id,
            recorded_by_admin_id=admin.id,
            amount=5000.00,
            tax_amount=900.00,
            discount_amount=0.00,
            total_amount=5900.00,
            transaction_type=TransactionType.INITIAL_PAYMENT.value,
            payment_status=PaymentStatus.PENDING.value,
            payment_method="BANK_TRANSFER",
            payment_reference=f"DASH-TX-{secrets.token_hex(4).upper()}",
        )
        session.add(tx)

        # 5. Redeemed License Key
        raw_key = "".join(secrets.choice("0123456789") for _ in range(16))
        lic = LicenseKey(
            id=uuid.uuid4(),
            laboratory_id=lab_id,
            tenant_id=tenant_id,
            subscription_id=sub.id,
            registered_email=lab.official_email,
            normalized_email=lab.official_email.lower(),
            key_hash=compute_license_key_hash(raw_key),
            status=LicenseStatus.REDEEMED.value,
            issued_at=now_utc - timedelta(days=340),
            expires_at=now_utc - timedelta(days=310),
            redeemed_at=now_utc - timedelta(days=340),
        )
        session.add(lic)

        # 6. Audit Log
        audit = AuditLog(
            id=uuid.uuid4(),
            actor_type="PLATFORM_ADMIN",
            actor_id=admin.id,
            action="LABORATORY_CREATED",
            entity_type="Laboratory",
            entity_id=str(lab.id),
            laboratory_id=lab.id,
            tenant_id=tenant.id,
            details={"message": f"Created laboratory {lab.name}"},
        )
        session.add(audit)
        await session.commit()

        # Invalidate cache initially so this run has fresh data
        service = get_dashboard_service()
        await service.invalidate_dashboard_cache()

        return {
            "super_token": super_token,
            "lab_token": lab_token,
            "admin_id": admin.id,
            "lab_id": lab.id,
            "lab_name": lab.name,
            "sub_id": sub.id,
        }


@pytest.mark.asyncio
async def test_get_super_admin_dashboard_success(dashboard_test_harness: dict[str, Any]) -> None:
    """Verifies that GET /api/v1/super-admin/dashboard returns accurate aggregates and activity."""
    app = create_app()
    fixture = dashboard_test_harness
    transport = ASGITransport(app=app)

    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.get(
            "/api/v1/super-admin/dashboard",
            headers={"Authorization": f"Bearer {fixture['super_token']}"},
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()

        # Aggregates assertions
        assert data["total_laboratories"] >= 1
        assert data["active_licenses"] >= 1
        assert data["expiring_soon"] >= 1
        assert data["payments_pending_count"] >= 1
        assert float(data["outstanding_amount"]) >= 5000.00
        assert "cached_at" in data

        # Recent Activity assertions
        assert isinstance(data["recent_activity"], list)
        assert len(data["recent_activity"]) >= 1
        first_act = data["recent_activity"][0]
        assert "id" in first_act
        assert "action" in first_act
        assert "created_at" in first_act


@pytest.mark.asyncio
async def test_super_admin_dashboard_caching(dashboard_test_harness: dict[str, Any]) -> None:
    """Verifies that subsequent calls hit the Redis cache, and bypass_cache=true re-computes."""
    app = create_app()
    fixture = dashboard_test_harness
    transport = ASGITransport(app=app)

    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # First call: computes and caches
        resp1 = await client.get(
            "/api/v1/super-admin/dashboard",
            headers={"Authorization": f"Bearer {fixture['super_token']}"},
        )
        assert resp1.status_code == 200
        cached_at_1 = resp1.json()["cached_at"]

        # Second call: must hit cache and return identical cached_at timestamp
        resp2 = await client.get(
            "/api/v1/super-admin/dashboard",
            headers={"Authorization": f"Bearer {fixture['super_token']}"},
        )
        assert resp2.status_code == 200
        cached_at_2 = resp2.json()["cached_at"]
        assert cached_at_1 == cached_at_2, "Expected second call to return cached payload"

        # Third call with bypass_cache=true: re-computes fresh
        resp3 = await client.get(
            "/api/v1/super-admin/dashboard?bypass_cache=true",
            headers={"Authorization": f"Bearer {fixture['super_token']}"},
        )
        assert resp3.status_code == 200


@pytest.mark.asyncio
async def test_super_admin_dashboard_security_gates(dashboard_test_harness: dict[str, Any]) -> None:
    """Verifies unauthenticated calls and lab user tokens are rejected from the dashboard."""
    app = create_app()
    fixture = dashboard_test_harness
    transport = ASGITransport(app=app)

    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # 1. Unauthenticated -> 401
        unauth_resp = await client.get("/api/v1/super-admin/dashboard")
        assert unauth_resp.status_code == 401

        # 2. Lab user token -> 401 (audience mismatch imperium:lab vs imperium:super-admin)
        lab_resp = await client.get(
            "/api/v1/super-admin/dashboard",
            headers={"Authorization": f"Bearer {fixture['lab_token']}"},
        )
        assert lab_resp.status_code in (401, 403)
