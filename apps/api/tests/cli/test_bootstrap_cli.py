"""Unit tests for Super Admin bootstrapping CLI command."""

import uuid

import pytest
from sqlalchemy import select

from app.infrastructure.db.engine import get_session_factory
from app.infrastructure.db.rls import set_super_admin_context
from app.modules.platform.models import PlatformAdmin
from app.modules.super_admin.cli import bootstrap_super_admin

STRONG_PASSWORD = "Bootstrap!Admin2026_Secure#"


@pytest.mark.asyncio
async def test_bootstrap_creates_super_admin() -> None:
    """Verifies that bootstrap_super_admin creates an admin with is_mfa_enabled=False."""
    unique_email = f"cli_{uuid.uuid4().hex[:8]}@imperium.local"
    full_name = "Bootstrap CLI Super Admin"

    factory = get_session_factory()
    async with factory() as session:
        admin = await bootstrap_super_admin(
            email=f"  {unique_email.upper()}  ",  # test normalization
            password=STRONG_PASSWORD,
            full_name=full_name,
            session=session,
        )
        assert admin is not None
        assert admin.email == unique_email.lower()
        assert admin.full_name == full_name
        assert admin.is_mfa_enabled is False  # Forces MFA enrollment upon first login
        assert admin.mfa_secret is None
        assert admin.is_active is True

        # Verify DB state
        await set_super_admin_context(session, True)
        res = await session.execute(select(PlatformAdmin).where(PlatformAdmin.id == admin.id))
        stored = res.scalar_one_or_none()
        assert stored is not None
        assert stored.email == unique_email.lower()


@pytest.mark.asyncio
async def test_bootstrap_rejects_weak_password() -> None:
    """Verifies that weak passwords are rejected during bootstrapping."""
    factory = get_session_factory()
    async with factory() as session:
        admin = await bootstrap_super_admin(
            email="weak_pass_test@imperium.local",
            password="short",
            session=session,
        )
        assert admin is None


@pytest.mark.asyncio
async def test_bootstrap_rejects_invalid_email() -> None:
    """Verifies that invalid emails are rejected during bootstrapping."""
    factory = get_session_factory()
    async with factory() as session:
        admin = await bootstrap_super_admin(
            email="not-an-email",
            password=STRONG_PASSWORD,
            session=session,
        )
        assert admin is None


@pytest.mark.asyncio
async def test_bootstrap_handles_existing_admin() -> None:
    """Verifies that running bootstrap with an existing email returns the existing record without duplicating."""
    unique_email = f"cli_dup_{uuid.uuid4().hex[:8]}@imperium.local"

    factory = get_session_factory()
    async with factory() as session:
        admin1 = await bootstrap_super_admin(
            email=unique_email,
            password=STRONG_PASSWORD,
            session=session,
        )
        assert admin1 is not None

        # Re-running with same email
        admin2 = await bootstrap_super_admin(
            email=unique_email,
            password=STRONG_PASSWORD,
            session=session,
        )
        assert admin2 is not None
        assert admin1.id == admin2.id
