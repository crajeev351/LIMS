"""CLI command implementation for initial Platform Super Admin bootstrapping."""

import getpass
import os
import sys
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.audit import record_audit_log
from app.common.email import normalize_email
from app.core.security.password import PasswordService, validate_password_strength
from app.infrastructure.db.engine import get_session_factory
from app.infrastructure.db.rls import set_super_admin_context
from app.modules.common.enums import ActorType
from app.modules.platform.models import PlatformAdmin, PlatformRole


async def bootstrap_super_admin(
    email: str | None = None,
    password: str | None = None,
    full_name: str | None = None,
    session: AsyncSession | None = None,
) -> PlatformAdmin | None:
    """Creates the initial platform super administrator.

    Security Rules:
    - Never accept weak passwords (enforces server-side password strength policy).
    - Email is canonicalized (trimmed and lower-cased).
    - MFA is explicitly NOT enabled (`is_mfa_enabled=False`, `mfa_secret=None`),
      mandating that the administrator must complete MFA enrollment at their first login.
    """
    # 1. Resolve email from args, env, or prompt
    resolved_email = (
        email
        or os.environ.get("SUPER_ADMIN_BOOTSTRAP_EMAIL")
        or (input("Super Admin Email: ") if sys.stdin.isatty() else None)
    )
    if not resolved_email:
        print("Error: Super Admin email is required.", file=sys.stderr)
        return None

    try:
        canonical_email = normalize_email(resolved_email)
    except ValueError as exc:
        print(f"Error: Invalid email address '{resolved_email}': {exc}", file=sys.stderr)
        return None

    # 2. Resolve password from args, env, or prompt
    resolved_password = (
        password
        or os.environ.get("SUPER_ADMIN_BOOTSTRAP_PASSWORD")
        or (getpass.getpass("Super Admin Password: ") if sys.stdin.isatty() else None)
    )
    if not resolved_password:
        print("Error: Super Admin password is required.", file=sys.stderr)
        return None

    # 3. Validate password strength against mandatory platform security rules
    pwd_validation = validate_password_strength(resolved_password)
    if not pwd_validation.is_valid:
        print("Error: Password does not meet security requirements:", file=sys.stderr)
        for err in pwd_validation.errors:
            print(f"  - {err}", file=sys.stderr)
        return None

    # 4. Resolve legal name
    resolved_name = (
        full_name
        or os.environ.get("SUPER_ADMIN_BOOTSTRAP_NAME")
        or (input("Super Admin Full Name [Initial Super Admin]: ") if sys.stdin.isatty() else None)
        or "Initial Super Admin"
    ).strip()

    # 5. Execute database persistence
    async def _execute(db: AsyncSession) -> PlatformAdmin | None:
        await set_super_admin_context(db, True)

        # Check for existing administrator with canonical email
        existing_res = await db.execute(
            select(PlatformAdmin).where(PlatformAdmin.email == canonical_email)
        )
        existing_admin = existing_res.scalar_one_or_none()
        if existing_admin:
            print(
                f"Platform admin with email '{canonical_email}' already exists (ID: {existing_admin.id}).",
                file=sys.stderr,
            )
            return existing_admin

        # Query or provision the default SUPER_ADMIN system role
        role_res = await db.execute(select(PlatformRole).where(PlatformRole.name == "SUPER_ADMIN"))
        super_role = role_res.scalar_one_or_none()
        if not super_role:
            super_role = PlatformRole(
                id=uuid.uuid4(),
                name="SUPER_ADMIN",
                description="Unrestricted SaaS platform super administrator.",
                permissions=["*"],
                is_system=True,
            )
            db.add(super_role)
            await db.flush()

        # Hash password using Argon2id
        password_hash = PasswordService.hash_password(resolved_password)

        new_admin = PlatformAdmin(
            id=uuid.uuid4(),
            role_id=super_role.id,
            full_name=resolved_name,
            email=canonical_email,
            password_hash=password_hash,
            mfa_secret=None,
            is_mfa_enabled=False,  # Enforces MFA enrollment at first login
            is_active=True,
        )
        db.add(new_admin)
        await db.flush()

        await record_audit_log(
            session=db,
            actor_type=ActorType.SYSTEM,
            actor_id=new_admin.id,
            action="ADMIN_BOOTSTRAPPED",
            entity_type="PlatformAdmin",
            entity_id=str(new_admin.id),
            details={"email": canonical_email, "role": "SUPER_ADMIN"},
        )
        await db.commit()

        print(
            f"Super Admin successfully created!\n"
            f"  ID: {new_admin.id}\n"
            f"  Email: {new_admin.email}\n"
            f"  Role: SUPER_ADMIN\n"
            f"  MFA: Enrollment required upon first login"
        )
        return new_admin

    if session:
        return await _execute(session)
    else:
        factory = get_session_factory()
        async with factory() as db:
            return await _execute(db)
