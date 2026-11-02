# Imperium LIMS — PostgreSQL Multi-Tenancy Architecture & Row-Level Security (RLS)

This document details the multi-tenant isolation strategy, connection pooling safety guarantees, and least-privilege database role architecture for Imperium LIMS.

---

## 1. Architectural Model: Shared Database, Isolated Rows (RLS)

Imperium LIMS adopts the **Shared Database, Shared Schema, Row-Level Isolation** architecture. Every tenant-scoped entity contains a non-nullable `tenant_id: UUID` foreign key referencing the tenant entity.

PostgreSQL Row-Level Security (RLS) is enforced at the kernel level of the database engine, ensuring that application code bugs cannot leak cross-tenant data.

```
                      ┌────────────────────────────────────────┐
                      │    FastAPI Application (lims_app)      │
                      └───────────────────┬────────────────────┘
                                          │
                  Transaction 1           │           Transaction 2
            (SET LOCAL tenant_id = A)     │     (SET LOCAL tenant_id = B)
                                          ▼
                      ┌────────────────────────────────────────┐
                      │      PostgreSQL Database Engine        │
                      ├────────────────────────────────────────┤
                      │  RLS Policy: tenant_id = current_tenant│
                      ├───────────────────┬────────────────────┤
                      │ Tenant A Rows     │ Tenant B Rows      │
                      │ (Visible to A)    │ (Visible to B)     │
                      └───────────────────┴────────────────────┘
```

---

## 2. Transaction-Scoped Context: `SET LOCAL` via `set_config`

### 2.1 The Setting Mechanism

To avoid SQL injection or driver-level quoting issues, tenant context is set using the standard parameterized PostgreSQL function `set_config`:

```sql
SELECT set_config('app.current_tenant_id', :tenant_id, true);
```

The third argument `true` is vital:

- When `is_local = true`, this call is strictly identical to `SET LOCAL app.current_tenant_id = '...'`.
- `SET LOCAL` applies **only to the current active transaction block**.
- Upon `COMMIT` or `ROLLBACK`, PostgreSQL automatically drops the session parameter and restores the default state.

### 2.2 Deny-by-Default Fallback

If an unauthenticated or erroneous query runs when `app.current_tenant_id` is unset or blank:

```sql
CREATE POLICY tenant_isolation_policy ON tenant_table
    FOR ALL
    USING (tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid);
```

- `current_setting('...', true)` with `missing_ok = true` returns `NULL` rather than raising a runtime error.
- `NULLIF('', '')` evaluates to `NULL`.
- Since `tenant_id = NULL` always evaluates to `UNKNOWN` (falsy in SQL), **zero rows are returned**. Queries safely return empty result sets rather than leaking all rows.

---

## 3. Database Role Separation & Permissions Matrix

Privileges are strictly segregated between administrative migrations and runtime application execution:

| Role Name       | Purpose                     | DDL (CREATE/ALTER/DROP)      | DML (SELECT/INSERT/UPDATE/DELETE) | Superuser | Bypass RLS      |
| :-------------- | :-------------------------- | :--------------------------- | :-------------------------------- | :-------- | :-------------- |
| `postgres`      | Cluster bootstrap only      | Yes                          | Yes                               | Yes       | Yes             |
| `lims_migrator` | Schema migrations (Alembic) | Yes (Owner of `public`)      | Yes                               | No        | No              |
| `lims_app`      | Runtime FastAPI API engine  | **DENIED** (`REVOKE CREATE`) | Yes (via default privileges)      | **NO**    | **NOBYPASSRLS** |

### Why `lims_app` Must NEVER Have `BYPASSRLS`

1. If the application role has `BYPASSRLS` or `SUPERUSER`, PostgreSQL bypasses all RLS policies completely.
2. Under `lims_app`, RLS is unbypassable. Even if an attacker executes raw SQL injection, they are still physically restricted by PostgreSQL RLS to the tenant ID bound to that transaction.
3. Denying table creation (`REVOKE CREATE ON SCHEMA public FROM lims_app`) guarantees the application cannot create unmonitored tables or alter security policies.

---

## 4. Connection Pooling & Cross-Request Leak Prevention

Imperium LIMS utilizes SQLAlchemy 2.0 with connection pooling (`AsyncEngine` via `asyncpg`).

### Defense-in-Depth Lifecycle:

1. **Transaction Scoping:** Every request executes in an isolated transaction. When the request ends:
   - Success: `await session.commit()` -> PostgreSQL drops `SET LOCAL`.
   - Failure: `await session.rollback()` -> PostgreSQL drops `SET LOCAL`.
2. **Explicit Reset:** `reset_tenant_context(session)` is available to clear context immediately.
3. **Pool Checkout / Checkin Events:** SQLAlchemy event hooks monitor connection checkouts and checkins.
4. **Automated Leak Tests:** Regression test suites verify that two sequential transactions on the same physical pooled connection never share or leak `app.current_tenant_id`.

---

## 5. Proven Throwaway Test Verification (Spec Requirement)

To verify the RLS mechanics without polluting the schema with unapproved business entities, an automated test in `tests/infrastructure/test_rls_isolation.py` proves:

1. Two fake tenants (`tenant_a`, `tenant_b`) inserting into an RLS-enabled table cannot read each other's data.
2. A query without tenant context sees zero rows.
3. The `lims_app` role cannot create tables (DDL denied).
4. Reusing the same pooled connection across requests does not leak the tenant context.
