"""PostgreSQL Row-Level Security (RLS) Tenant Isolation Helpers.

Security Architecture:
1. Transaction-Scoped Context: Tenant isolation relies on the PostgreSQL session variable
   `app.current_tenant_id`. Using `set_config('app.current_tenant_id', :tenant_id, true)`
   (where is_local=true, equivalent to `SET LOCAL`) ensures the context is strictly
   confined to the current database transaction.
2. Automatic Reset on Commit/Rollback: When the transaction finishes (commit or rollback),
   PostgreSQL automatically drops the local setting, guaranteeing zero state leakage.
3. Fallback Zero-Row Safety: If `app.current_tenant_id` is missing or empty, RLS policies
   evaluating `tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid`
   evaluate to NULL and safely return zero rows.
4. Least-Privilege Role: The application role (`lims_app`) is provisioned with `NOBYPASSRLS`.
   PostgreSQL forbids it from bypassing table security policies under any circumstances.
"""

import uuid

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


async def set_tenant_context(session: AsyncSession, tenant_id: uuid.UUID | str) -> None:
    """Sets transaction-scoped tenant context via parameterized set_config with is_local=true.

    Args:
        session: Active SQLAlchemy AsyncSession.
        tenant_id: UUID or string representation of the authenticated tenant ID.
    """
    tenant_str = str(tenant_id).strip()
    await session.execute(
        text("SELECT set_config('app.current_tenant_id', :tenant_id, true)"),
        {"tenant_id": tenant_str},
    )


async def get_current_tenant_setting(session: AsyncSession) -> str | None:
    """Reads the current active tenant context from PostgreSQL.

    Returns:
        The tenant UUID string if set, or None if unassigned or empty.
    """
    result = await session.execute(
        text("SELECT NULLIF(current_setting('app.current_tenant_id', true), '')")
    )
    return result.scalar()


async def reset_tenant_context(session: AsyncSession) -> None:
    """Explicitly resets/clears the tenant context for the current transaction."""
    await session.execute(text("SELECT set_config('app.current_tenant_id', '', true)"))


async def set_super_admin_context(session: AsyncSession, is_super_admin: bool = True) -> None:
    """Sets transaction-scoped super admin context via set_config with is_local=true.

    When 'app.is_super_admin' is set to 'true', PostgreSQL RLS grants access to platform
    administration tables (platform_admins, platform_roles) and allows platform-level oversight.
    """
    val = "true" if is_super_admin else "false"
    await session.execute(
        text("SELECT set_config('app.is_super_admin', :val, true)"),
        {"val": val},
    )


async def reset_super_admin_context(session: AsyncSession) -> None:
    """Explicitly resets/clears the super admin context for the current transaction."""
    await session.execute(text("SELECT set_config('app.is_super_admin', '', true)"))


async def switch_super_admin_to_tenant(session: AsyncSession, tenant_id: uuid.UUID | str) -> None:
    """Atomically clears super admin context and sets tenant RLS context in one round-trip."""
    tenant_str = str(tenant_id).strip()
    await session.execute(
        text(
            "SELECT set_config('app.is_super_admin', '', true), "
            "set_config('app.current_tenant_id', :tenant_id, true)"
        ),
        {"tenant_id": tenant_str},
    )
