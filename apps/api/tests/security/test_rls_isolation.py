"""Automated verification tests for PostgreSQL Row-Level Security (RLS) and Role Isolation.

Verifies:
1. Least-privilege application role (lims_app) cannot execute DDL (CREATE TABLE).
2. Schema migration role (lims_migrator) has full DDL privileges.
3. RLS policy strictly isolates rows between fake tenants on a throwaway table.
4. Queries executed without tenant context return zero rows (fail-closed security).
5. Transaction-scoped tenant context (SET LOCAL) reverts cleanly upon COMMIT,
   preventing cross-tenant state leakage across connection reuse.
"""

import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.config import get_settings
from app.infrastructure.db.engine import get_session_factory
from app.infrastructure.db.rls import (
    get_current_tenant_setting,
    reset_tenant_context,
    set_tenant_context,
)


@pytest.mark.asyncio
async def test_app_role_cannot_create_tables() -> None:
    """Verifies that the application role (lims_app) is denied DDL table creation."""
    factory = get_session_factory()
    async with factory() as session:
        with pytest.raises(DBAPIError) as exc_info:
            await session.execute(text("CREATE TABLE test_forbidden_ddl (id int)"))
        # Expect PostgreSQL 42501: insufficient_privilege
        assert "permission denied" in str(exc_info.value).lower()


@pytest.mark.asyncio
async def test_migrator_role_allowed_ddl() -> None:
    """Verifies that the migration role (lims_migrator) has DDL privileges."""
    settings = get_settings()
    migrator_engine = create_async_engine(settings.migration_database_url.get_secret_value())
    async with migrator_engine.begin() as conn:
        await conn.execute(text("CREATE TABLE test_migrator_allowed (id int)"))
        await conn.execute(text("DROP TABLE test_migrator_allowed"))
    await migrator_engine.dispose()


@pytest.mark.asyncio
async def test_rls_tenant_isolation_on_throwaway_table() -> None:
    """Proves that PostgreSQL RLS isolates tenant rows and returns 0 rows without context."""
    settings = get_settings()
    migrator_engine = create_async_engine(settings.migration_database_url.get_secret_value())

    table_name = "test_throwaway_rls_items"
    tenant_a = uuid.uuid4()
    tenant_b = uuid.uuid4()

    # 1. Setup throwaway table as MIGRATOR
    async with migrator_engine.begin() as conn:
        await conn.execute(text(f"DROP TABLE IF EXISTS {table_name} CASCADE"))
        await conn.execute(
            text(
                f"""
                CREATE TABLE {table_name} (
                    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
                    tenant_id uuid NOT NULL,
                    title text NOT NULL
                )
                """
            )
        )
        await conn.execute(text(f"ALTER TABLE {table_name} ENABLE ROW LEVEL SECURITY"))
        await conn.execute(text(f"ALTER TABLE {table_name} FORCE ROW LEVEL SECURITY"))
        await conn.execute(
            text(
                f"""
                CREATE POLICY test_rls_policy ON {table_name}
                    FOR ALL
                    USING (tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid)
                """
            )
        )
        await conn.execute(
            text(
                f"GRANT SELECT, INSERT, UPDATE, DELETE ON {table_name} TO {settings.postgres_app_user}"
            )
        )

    factory = get_session_factory()

    try:
        # 2. Insert records as Tenant A under application role
        async with factory() as session:
            await set_tenant_context(session, tenant_a)
            await session.execute(
                text(f"INSERT INTO {table_name} (tenant_id, title) VALUES (:tid, :title)"),
                {"tid": str(tenant_a), "title": "Tenant A Secret Equipment"},
            )
            await session.commit()

        # 3. Insert records as Tenant B under application role
        async with factory() as session:
            await set_tenant_context(session, tenant_b)
            await session.execute(
                text(f"INSERT INTO {table_name} (tenant_id, title) VALUES (:tid, :title)"),
                {"tid": str(tenant_b), "title": "Tenant B Secret Reagent"},
            )
            await session.commit()

        # 4. Verify Tenant A sees ONLY Tenant A rows
        async with factory() as session:
            await set_tenant_context(session, tenant_a)
            res = await session.execute(text(f"SELECT title FROM {table_name}"))
            titles = res.scalars().all()
            assert titles == ["Tenant A Secret Equipment"]

        # 5. Verify Tenant B sees ONLY Tenant B rows
        async with factory() as session:
            await set_tenant_context(session, tenant_b)
            res = await session.execute(text(f"SELECT title FROM {table_name}"))
            titles = res.scalars().all()
            assert titles == ["Tenant B Secret Reagent"]

        # 6. Verify unauthenticated query (no tenant context) returns ZERO rows
        async with factory() as session:
            res = await session.execute(text(f"SELECT title FROM {table_name}"))
            titles = res.scalars().all()
            assert titles == []

    finally:
        # Cleanup throwaway table
        async with migrator_engine.begin() as conn:
            await conn.execute(text(f"DROP TABLE IF EXISTS {table_name} CASCADE"))
        await migrator_engine.dispose()


@pytest.mark.asyncio
async def test_connection_reuse_tenant_leak_prevention() -> None:
    """Verifies that tenant context does not leak between sequential requests on a connection."""
    factory = get_session_factory()
    tenant_id = uuid.uuid4()

    # Step 1: Open session, set tenant context, then commit
    async with factory() as session:
        await set_tenant_context(session, tenant_id)
        current = await get_current_tenant_setting(session)
        assert current == str(tenant_id)
        await session.commit()

    # Step 2: Open a new session (reusing connection pool) without setting tenant context
    async with factory() as session:
        # In a new transaction block, current_setting must be None
        current = await get_current_tenant_setting(session)
        assert current is None

    # Step 3: Explicit reset helper verification
    async with factory() as session:
        await set_tenant_context(session, tenant_id)
        assert await get_current_tenant_setting(session) == str(tenant_id)
        await reset_tenant_context(session)
        assert await get_current_tenant_setting(session) is None
