"""FastAPI Dependencies for Multi-Tenant User Authentication and Context Resolution."""

import uuid
from typing import NamedTuple

from fastapi import Depends, Header, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.exceptions import ForbiddenError, UnauthorizedError
from app.core.security.jwt import AUDIENCE_LAB, get_jwt_service
from app.infrastructure.db.engine import get_db_session
from app.infrastructure.db.rls import (
    reset_super_admin_context,
    set_super_admin_context,
    switch_super_admin_to_tenant,
)
from app.modules.common.enums import MembershipStatus
from app.modules.users.models import User, UserTenantMembership


class AuthenticatedContext(NamedTuple):
    """Holds authenticated user identity and active tenant membership."""

    user: User
    membership: UserTenantMembership
    session_id: uuid.UUID | None

    @property
    def tenant_id(self) -> uuid.UUID:
        return self.membership.tenant_id

    @property
    def user_id(self) -> uuid.UUID:
        return self.user.id


async def get_current_authenticated_context(
    request: Request,
    authorization: str | None = Header(None, alias="Authorization"),
    db: AsyncSession = Depends(get_db_session),
) -> AuthenticatedContext:
    """Authenticates the incoming Bearer token, enforces tenant boundary, and sets RLS context.

    Security Invariants:
    1. Validates JWT signature and asserts 'imperium:lab' audience.
    2. Resolves global user and tenant-specific membership.
    3. Rejects stale tokens whose 'pv' (permission_version) is older than DB version.
    4. Binds transaction-scoped PostgreSQL RLS using membership.tenant_id.
    5. Sets request.state.tenant_id, user_id, membership_id.
    """
    if not authorization or not authorization.startswith("Bearer "):
        raise UnauthorizedError(
            "Authentication credentials required. Please provide a Bearer token."
        )

    token = authorization.split("Bearer ", 1)[1].strip()
    if not token:
        raise UnauthorizedError("Bearer token cannot be empty.")

    jwt_service = get_jwt_service()

    try:
        payload = jwt_service.decode_access_token(
            token=token,
            expected_audience=AUDIENCE_LAB,
        )
    except ValueError as exc:
        raise UnauthorizedError(f"Authentication failed: {exc}") from exc

    try:
        user_id = uuid.UUID(payload["sub"])
    except (ValueError, KeyError) as exc:
        raise UnauthorizedError("Malformed subject identifier in token payload.") from exc

    raw_mid = payload.get("mid")
    raw_sid = payload.get("sid")
    raw_pv = payload.get("pv")

    membership_id = uuid.UUID(raw_mid) if raw_mid else None
    session_id = uuid.UUID(raw_sid) if raw_sid else None
    token_pv = int(raw_pv) if raw_pv is not None else None

    # Query with super-admin bypass to find user and membership across tenants
    await set_super_admin_context(db, True)
    switched_to_tenant = False
    try:
        user: User | None = None
        membership: UserTenantMembership | None = None

        if membership_id:
            row = (
                await db.execute(
                    select(User, UserTenantMembership)
                    .join(UserTenantMembership, UserTenantMembership.user_id == User.id)
                    .where(
                        User.id == user_id,
                        UserTenantMembership.id == membership_id,
                    )
                    .options(selectinload(UserTenantMembership.profile))
                )
            ).first()
            if row is not None:
                user, membership = row[0], row[1]

        if user is None:
            user = (await db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()

        if not user or not user.is_active:
            raise UnauthorizedError("User identity not found or deactivated.")

        if membership is None and not membership_id:
            # Fallback to single active membership if mid wasn't in token
            memberships = (
                (
                    await db.execute(
                        select(UserTenantMembership)
                        .where(
                            UserTenantMembership.user_id == user.id,
                            UserTenantMembership.status == MembershipStatus.ACTIVE.value,
                        )
                        .options(selectinload(UserTenantMembership.profile))
                    )
                )
                .scalars()
                .all()
            )
            membership = memberships[0] if memberships else None

        if not membership:
            raise UnauthorizedError("Active laboratory membership not found.")

        if membership.status != MembershipStatus.ACTIVE.value:
            if membership.status == MembershipStatus.SUSPENDED.value:
                raise ForbiddenError("Your account in this laboratory is currently suspended.")
            raise ForbiddenError(f"Membership is in status {membership.status}.")

        # STALE TOKEN CHECK: Monotonically increasing permission_version check
        if token_pv is not None and token_pv < membership.permission_version:
            raise UnauthorizedError(
                "Access revoked or permissions modified. Please re-authenticate."
            )

        # Establish isolated PostgreSQL RLS context and clear super-admin flag in one round-trip
        await switch_super_admin_to_tenant(db, membership.tenant_id)
        switched_to_tenant = True
    finally:
        if not switched_to_tenant:
            await reset_super_admin_context(db)

    # Attach to request state for downstream auditing and authorization
    request.state.tenant_id = membership.tenant_id
    request.state.laboratory_id = membership.laboratory_id
    request.state.user_id = user.id
    request.state.membership_id = membership.id

    return AuthenticatedContext(
        user=user,
        membership=membership,
        session_id=session_id,
    )
