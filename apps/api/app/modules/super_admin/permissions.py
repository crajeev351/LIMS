"""Role-Based Super Admin Authorization Dependencies and Audience Boundary Enforcement.

Guarantees:
- Strict portal audience separation: Tokens issued for 'imperium:lab' are rejected with 401/403.
- Deny-by-default permission checks supporting exact, wildcard ('*'), and namespace ('lab:*') matches.
- Session revocation validation: Access tokens tied to revoked sessions are rejected immediately.
- Automatic PostgreSQL RLS super admin context binding within the request lifecycle.
"""

import uuid
from collections.abc import Callable, Coroutine
from typing import Any

from fastapi import Depends, Header, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.exceptions import ForbiddenError, UnauthorizedError
from app.core.security.jwt import AUDIENCE_SUPER_ADMIN, get_jwt_service
from app.infrastructure.db.engine import get_db_session
from app.infrastructure.db.rls import set_super_admin_context
from app.modules.licenses.models import RefreshSession
from app.modules.platform.models import PlatformAdmin


async def get_current_super_admin(
    request: Request,
    authorization: str | None = Header(None, alias="Authorization"),
    db: AsyncSession = Depends(get_db_session),
) -> PlatformAdmin:
    """Extracts, verifies, and authenticates the active Super Admin identity.

    Enforces:
    - Bearer scheme validation.
    - Audience matching: Only tokens with 'imperium:super-admin' are accepted.
    - Scope purity: Scoped challenge tokens (MFA pending) are forbidden from API operations.
    - Revocation assertion: Validates session row is still active.
    - RLS context initialization: Configures 'app.is_super_admin' = 'true'.
    """
    if not authorization or not authorization.startswith("Bearer "):
        raise UnauthorizedError(
            "Authentication credentials required. Please provide a Bearer token."
        )

    token = authorization.split("Bearer ", 1)[1].strip()
    if not token:
        raise UnauthorizedError("Bearer token cannot be empty.")

    jwt_service = get_jwt_service()

    # 1. Decode token enforcing AUDIENCE_SUPER_ADMIN
    try:
        payload = jwt_service.decode_access_token(
            token=token,
            expected_audience=AUDIENCE_SUPER_ADMIN,
        )
    except ValueError as exc:
        # Audience mismatch or signature failure: strictly rejected
        raise UnauthorizedError(f"Authentication failed: {exc}") from exc

    # 2. Reject temporary MFA tokens attempting to bypass full authentication
    token_scope = payload.get("scope")
    if token_scope in ("mfa_challenge", "mfa_enrollment"):
        raise UnauthorizedError("Full multi-factor authentication required.")

    # 3. Configure RLS context before database lookup
    await set_super_admin_context(db, True)

    try:
        admin_id = uuid.UUID(payload["sub"])
    except (ValueError, KeyError) as exc:
        raise UnauthorizedError("Malformed subject identifier in token payload.") from exc

    # 4. Query administrator with assigned role
    query = (
        select(PlatformAdmin)
        .options(selectinload(PlatformAdmin.role))
        .where(PlatformAdmin.id == admin_id)
    )
    result = await db.execute(query)
    admin = result.scalar_one_or_none()

    if not admin or not admin.is_active:
        raise UnauthorizedError("Administrator account not found or has been deactivated.")

    # 5. Check session revocation if session ID is present in claims
    sid_claim = payload.get("sid")
    if sid_claim:
        try:
            session_id = uuid.UUID(sid_claim)
            session_query = select(RefreshSession).where(
                RefreshSession.id == session_id,
                RefreshSession.is_revoked.is_(False),
            )
            session_result = await db.execute(session_query)
            active_session = session_result.scalar_one_or_none()

            if not active_session:
                raise UnauthorizedError(
                    "Administrative session has been revoked. Please log in again."
                )

            request.state.current_session_id = session_id
        except ValueError:
            raise UnauthorizedError("Invalid session identifier in token.") from None
    else:
        request.state.current_session_id = None

    return admin


def require_permission(
    permission: str,
) -> Callable[..., Coroutine[Any, Any, PlatformAdmin]]:
    """Factory creating a deny-by-default role permission dependency.

    Supported Permission Syntax:
    - Global Wildcard: '*' grants access to all platform actions.
    - Namespace Wildcard: 'lab:*' matches 'lab:create', 'lab:read', etc.
    - Action Wildcard: '*:read' matches 'lab:read', 'license:read', etc.
    - Exact Match: 'lab:create' requires exact match.

    Args:
        permission: Required permission string (e.g. 'lab:create', 'platform:manage').

    Returns:
        FastAPI dependency yielding authenticated PlatformAdmin or raising 403 Forbidden.
    """

    async def permission_dependency(
        current_admin: PlatformAdmin = Depends(get_current_super_admin),
    ) -> PlatformAdmin:
        role = current_admin.role
        granted_permissions: list[str] = role.permissions if role and role.permissions else []

        # 1. Global wildcard: unconditional bypass
        if "*" in granted_permissions:
            return current_admin

        # 2. Exact permission match
        if permission in granted_permissions:
            return current_admin

        # 3. Wildcard pattern matching
        if ":" in permission:
            namespace, action = permission.split(":", 1)
            # Namespace wildcard (e.g. "lab:*")
            if f"{namespace}:*" in granted_permissions:
                return current_admin
            # Action wildcard (e.g. "*:read")
            if f"*:{action}" in granted_permissions:
                return current_admin

        raise ForbiddenError(
            message=f"Access denied: Missing required permission '{permission}'.",
            code="PERMISSION_DENIED",
            details={"required_permission": permission, "role": role.name if role else None},
        )

    return permission_dependency
