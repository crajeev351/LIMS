# Imperium LIMS — Master Architecture & Engineering Roadmap

**Version:** 1.0
**Status:** Approved Baseline
**Target Platform:** Multi-Tenant SaaS Testing Laboratory Information Management System (LIMS)
**Author:** Senior Staff Engineer
**Reference Document:** `docs/modules/Module_0_and_1.pdf` (Version 1.0)

---

## 1. Architecture Summary

### 1.1 High-Level Component Topology

Imperium LIMS is designed as a **modular monolith** with independently deployable client applications, a centralized Python backend, shared data backbones, and event/task queues:

```
+-----------------------------------------------------------------------------------------+
|                                    Client Tier                                          |
|  +-------------------------------------+       +-------------------------------------+  |
|  |     Next.js 14/15 Web Portal        |       |    React Native + Expo Mobile       |  |
|  |  - Super Admin Portal (/super-admin)|       |    - Technician Scanning & Testing  |  |
|  |  - Lab Portal (/lab)                |       |    - Offline storage + SecureStore  |  |
|  +------------------+------------------+       +------------------+------------------+  |
+---------------------|---------------------------------------------|---------------------+
                      | HTTPS / TLS 1.2+                            |
                      v                                             v
+-----------------------------------------------------------------------------------------+
|                                  Reverse Proxy & Edge                                   |
|  Nginx: TLS Termination, Security Headers (HSTS, CSP), Rate Limiting, Static Asset Proxy|
+---------------------------------------------+-------------------------------------------+
                                              | Forward: /api/v1/*
                                              v
+-----------------------------------------------------------------------------------------+
|                                Backend Application Tier                                 |
|  FastAPI (Python 3.12) Modular Monolith:                                                |
|  - Middleware: Correlation ID, Structured JSON Access Log, Rate Limiter                 |
|  - Gatekeepers: Dual-State Tenant Gatekeeper (Lab ACTIVE + Subscription ACTIVE)         |
|  - Domain Modules: SuperAdmin, LabActivation, TenantMgmt, Subscriptions, Payments, Audit |
|  - ORM / Persistence: SQLAlchemy 2.0 (AsyncIO), Pydantic v2 schemas                     |
+--------------------+---------------------+----------------------+-----------------------+
                     |                     |                      |
                     v                     v                      v
+--------------------+---+   +-------------+--------+   +---------+-----------------------+
|  PostgreSQL 16 Engine  |   |    Redis 7 Engine    |   |     Object & Email Services     |
|  - Application DB      |   |  - Cache (Tenant)    |   |  - S3 / MinIO (Private Buckets) |
|  - Row-Level Security  |   |  - Celery Broker     |   |  - Mailpit (Dev) / SMTP (Prod)  |
|  - Separate App/Admin  |   |  - Celery Backend    |   +---------------------------------+
|    Roles               |   |  - Rate Limits       |                      ^
|  - UUID PKs, UTC Time  |   |  - Lockouts          |                      |
+------------------------+   +----------+-----------+                      |
                                        |                                  |
                                        v                                  |
                             +----------+----------------------------------+--------------+
                             | Celery Background Task Workers & Celery Beat Scheduler     |
                             | - Notifications (Emails, Reminders)                        |
                             | - Subscription Expiry Sweeper (Cron every hour)            |
                             | - Audit Logging & Webhook Dispatch                         |
                             +------------------------------------------------------------+
```

---

### 1.2 Multi-Tenant Isolation Strategy

Imperium LIMS adopts the **Shared Database, Shared Process, Isolated Rows** architecture with defense-in-depth:

1. **Database-Level Isolation (PostgreSQL Row-Level Security - RLS):**

   - Every tenant-scoped table (`users`, `lab_contacts`, etc.) includes a non-nullable `tenant_id: UUID` column referencing `tenants(id)`.
   - RLS is enabled and forced on all tenant tables:
     ```sql
     ALTER TABLE users ENABLE ROW LEVEL SECURITY;
     ALTER TABLE users FORCE ROW LEVEL SECURITY;
     CREATE POLICY tenant_isolation_policy ON users
         AS RESTRICTIVE
         USING (tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid);
     ```
   - Application connections execute as an unprivileged database user (`lims_app`) that has `NOBYPASSRLS`. Administrative migrations run under a dedicated schema owner role (`lims_migrator`).
   - If `app.current_tenant_id` is unset or blank, queries safely return zero rows.

2. **Connection Lifecycle & Pool Re-use Safety:**

   - Within each incoming HTTP request, the tenant context is initialized inside an async transaction using `SET LOCAL app.current_tenant_id = :tenant_id`.
   - `SET LOCAL` is strictly scoped to the transaction block; upon `COMMIT` or `ROLLBACK`, the setting reverts automatically.
   - To guard against connection pooling leaks (e.g. raw check-outs or abnormal terminations), SQLAlchemy's pool checkout/checkin hooks execute `DISCARD ALL` or `RESET ALL` whenever a physical connection is checked back into the pool.

3. **Storage & Cache Isolation:**
   - **Object Storage (S3/MinIO):** Buckets are private. Objects are segmented with key prefixes: `tenants/{tenant_id}/{module}/{file_uuid}.pdf`. Access is mediated solely via server-generated, time-limited presigned URLs (TTL 15 minutes) issued after tenant verification.
   - **Redis Cache:** Cache keys are strictly namespaced: `tenant:{tenant_id}:{subsystem}:{key}`. Bulk cache purges on tenant suspension use Redis prefix scans.

---

### 1.3 Dual Authentication & Authorization Architecture

Imperium enforces a hard separation between Platform Super Admins and Laboratory Tenant Users:

| Dimension             | Super Admin Experience                                                                                                                                      | Laboratory User Experience                                                         |
| :-------------------- | :---------------------------------------------------------------------------------------------------------------------------------------------------------- | :--------------------------------------------------------------------------------- |
| **Identity Table**    | `platform_admins`                                                                                                                                           | `users` (bound to `tenant_id`)                                                     |
| **Login Path**        | `/super-admin/login`                                                                                                                                        | `/lab/login`                                                                       |
| **Credential Type**   | Email + Password (Argon2id) + TOTP MFA                                                                                                                      | Email + Password (Argon2id)                                                        |
| **Activation Step**   | Pre-seeded / Invited by existing Super Admin                                                                                                                | 16-digit single-use key + Email OTP                                                |
| **JWT Token Payload** | `sub: admin_id`, `role: "super_admin"`, `type: "access"`                                                                                                    | `sub: user_id`, `tenant_id: uuid`, `role: "lab_admin" \| "user"`, `type: "access"` |
| **API Boundary**      | `/api/v1/super-admin/*`                                                                                                                                     | `/api/v1/lab/*`                                                                    |
| **Access Gate**       | SuperAdmin RBAC middleware                                                                                                                                  | Dual-State Gatekeeper (Lab status AND Subscription status)                         |
| **Cross-Access Rule** | Lab users are rejected on `/api/v1/super-admin/*` (HTTP 403 Forbidden). Super Admins cannot access `/api/v1/lab/*` without explicit audited system session. |

---

## 2. Level-Wise Build Plan

### Module 0: Development Environment & Infrastructure Setup (L0.1 – L0.10)

```
[L0.1 Monorepo & Tooling]
         │
         ▼
[L0.2 Docker & Infra Services]
         │
         ├─────────────────────────────────────────┐
         ▼                                         ▼
[L0.3 DB Engine & Migrations]              [L0.5 Redis & Locks]
         │                                         │
         ▼                                         ▼
[L0.4 Multi-Tenant RLS Core]               [L0.6 Celery & Beat]
         │                                         │
         ├─────────────────────────────────────────┘
         ▼
[L0.7 FastAPI Backend Core]
         │
         ├─────────────────────────────────────────┐
         ▼                                         ▼
[L0.8 S3 Storage Subsystem]                [L0.9 Next.js Frontend Core]
         │                                         │
         └───────────────────┬─────────────────────┘
                             ▼
                 [L0.10 Mobile & CI/CD Pipeline]
```

---

#### Level L0.1: Monorepo Foundation & Tooling Configuration

- **Goal:** Establish clean monorepo architecture, directory layout, workspace managers (`pnpm` + `uv`), linting, formatting, and root configs.
- **Files/Folders to Create/Change:**
  - `pnpm-workspace.yaml`, `package.json`, `.gitignore`, `.env.example`, `README.md`
  - `apps/web/`, `apps/api/`, `apps/mobile/`
  - `packages/shared-types/`, `packages/api-client/`, `packages/config/`
  - `infrastructure/docker/`, `infrastructure/nginx/`, `infrastructure/monitoring/`, `infrastructure/scripts/`, `infrastructure/backups/`
  - `docs/architecture/`, `docs/database/`, `docs/security/`, `docs/deployment/`, `docs/api/`, `docs/modules/`
  - `.github/workflows/`
  - `.editorconfig`, `biome.json` / `.eslintrc.cjs`, `.prettierrc`, `ruff.toml`
- **Dependencies:** None.
- **Tests That Prove It Works:**
  - `pnpm install` succeeds across all workspaces.
  - `pnpm -r lint` and `pnpm -r format:check` exit code 0.
  - Python workspace initialization via `uv venv` succeeds.
- **Definition of Done:**
  - [ ] Monorepo directory tree matches spec section 0.4 exactly.
  - [ ] `pnpm-workspace.yaml` links web, mobile, and internal packages.
  - [ ] `uv` lockfile or pyproject.toml initialized in `apps/api/`.
  - [ ] Root scripts for linting and formatting pass cleanly.

---

#### Level L0.2: Docker Compose & Infrastructure Services

- **Goal:** Spin up reliable local containerized infrastructure for PostgreSQL 16, Redis 7, MinIO S3, and Mailpit with health checks and persistent volumes.
- **Files/Folders to Create/Change:**
  - `docker-compose.yml`, `docker-compose.prod.yml`
  - `infrastructure/docker/postgres/init-extensions.sql`
  - `infrastructure/docker/minio/create-buckets.sh`
  - `.env.example` (infrastructure variables: ports, passwords, bucket names)
- **Dependencies:** L0.1.
- **Tests That Prove It Works:**
  - `docker compose up -d` boots all services.
  - Healthcheck probes succeed for PostgreSQL (`pg_isready`), Redis (`redis-cli ping`), MinIO (`/minio/health/live`), Mailpit (port 8025).
- **Definition of Done:**
  - [ ] Isolated Docker bridge network configured (`lims_net`).
  - [ ] Named volumes for postgres data and minio data configured.
  - [ ] No database or Redis ports exposed unnecessarily in prod compose.
  - [ ] Healthcheck commands present for all four services.

---

#### Level L0.3: Database Engine, Async Connection Pool & Alembic Foundation

- **Goal:** Configure SQLAlchemy 2.0 async engine, connection pool settings, transactional lifecycle manager, base ORM entity models with UUID PKs and UTC timestamps, and initial Alembic setup.
- **Files/Folders to Create/Change:**
  - `apps/api/app/infrastructure/database/session.py`
  - `apps/api/app/infrastructure/database/base.py` (DeclarativeBase, `UUIDPrimaryKeyMixin`, `TimestampMixin`)
  - `apps/api/migrations/env.py`, `apps/api/migrations/script.py.mako`, `apps/api/alembic.ini`
  - `apps/api/tests/infrastructure/test_database.py`
- **Dependencies:** L0.2.
- **Tests That Prove It Works:**
  - Test verifying async database connection checkout and ping (`SELECT 1`).
  - Test verifying `alembic upgrade head` and `alembic downgrade base`.
  - Unit test verifying UUID PK generation and UTC timestamp behavior on base model.
- **Definition of Done:**
  - [ ] Async SQLAlchemy engine configured with pool recycling, pool sizing, and pre-ping.
  - [ ] Base declarative models provide consistent typing for UUID and `DateTime(timezone=True)`.
  - [ ] Alembic configured for async migration execution.
  - [ ] Pytest suite executes migrations in a test database container.

---

#### Level L0.4: Multi-Tenant PostgreSQL RLS & Connection Pool Isolation

- **Goal:** Implement the PostgreSQL Row-Level Security infrastructure, tenant session context manager, connection pool listener (`DISCARD ALL`), and unprivileged app user permissions.
- **Files/Folders to Create/Change:**
  - `apps/api/app/infrastructure/database/rls.py` (Session context manager `tenant_context(tenant_id)`)
  - `apps/api/app/infrastructure/database/pool_events.py` (SQLAlchemy checkout/checkin event listeners)
  - `apps/api/migrations/versions/0001_rls_infrastructure.py` (Helper functions for RLS)
  - `apps/api/tests/security/test_rls_isolation.py`
- **Dependencies:** L0.3.
- **Tests That Prove It Works:**
  - Test proving that queries without tenant context return 0 rows for RLS-protected tables.
  - Test proving that connection pool reuse between Tenant A and Tenant B does not leak `app.current_tenant_id`.
  - Test proving that unprivileged `lims_app` user cannot bypass RLS.
- **Definition of Done:**
  - [ ] `tenant_context` context manager properly executes `SET LOCAL app.current_tenant_id = :id`.
  - [ ] Pool checkin event listener clears session state (`DISCARD ALL`).
  - [ ] Automated security tests pass verifying zero-leakage across pooled connections.

---

#### Level L0.5: Redis Client, Caching Abstraction & Distributed Lock Utility

- **Goal:** Build Redis connection manager, tenant-scoped caching helpers, rate-limiting primitives, and distributed lock abstractions.
- **Files/Folders to Create/Change:**
  - `apps/api/app/infrastructure/redis/client.py`
  - `apps/api/app/infrastructure/redis/cache.py` (get, set, delete, invalidate_tenant_pattern)
  - `apps/api/app/infrastructure/redis/lock.py` (Redlock / Redis async context manager for locks)
  - `apps/api/tests/infrastructure/test_redis.py`
- **Dependencies:** L0.2.
- **Tests That Prove It Works:**
  - Redis ping and cache read/write/expiration test.
  - Distributed lock acquisition, concurrency prevention, and release test.
  - Invalidate tenant pattern test.
- **Definition of Done:**
  - [x] Async Redis client pool configured with timeouts, clean connection disposal, and logical DB separation.
  - [x] Cache keys enforce structured prefixes (`tenant:{id}:*` or `platform:*`).
  - [x] Celery worker and Celery Beat running healthy in Docker with 6 prioritized queues and heartbeat tasks.
  - [x] Sliding-window atomic Lua rate limiter prevents bursts and recovers cleanly.
  - [x] Automated tests pass for Redis caching, rate limiting, and Celery retries/backoffs/routing.

---

#### Level L0.6: Three Environments and Secret Handling

- **Goal:** Development, Staging and Production configurations are independent and safe with zero-downtime secret rotation and invariant enforcement.
- **Files/Folders to Create/Change:**
  - `.env.example`, `.env.development.example`, `.env.staging.example`, `.env.production.example`
  - `apps/api/app/core/config.py` (Pydantic Settings with production invariants and isolation validator)
  - `apps/api/app/core/security.py` (SecurityManager with JWT `kid` rotation and versioned HMAC pepper)
  - `docs/security/secret-rotation.md` (Zero-downtime rotation SOPs)
  - `docs/deployment/secrets.md` (Production secret management architecture)
  - `apps/api/tests/core/test_environments_and_secrets.py`
- **Dependencies:** L0.1 - L0.5.
- **Tests That Prove It Works:**
  - Startup rejection in production with debug=true, wildcard CORS, localhost hosts, or placeholder/weak secrets.
  - Staging and production credentials isolation test.
  - JWT key rotation: old `kid` verifies while new `kid` signs.
  - License HMAC pepper rotation: historical `v1` verifies while new licenses use `v2`.
  - Zero-leak redaction tests on logs, health endpoints, and OpenAPI schema.
- **Definition of Done:**
  - [x] App refuses to start in production with insecure config or weak placeholders.
  - [x] Three isolated environment templates provided with safe placeholders.
  - [x] Tests cover redaction and rotation (old key verifies, new key signs).
  - [x] Production secret management and rotation procedures fully documented.

---

#### Level L0.7: Next.js Web Frontend Foundation

- **Goal:** Initialize `apps/web` with approved Next.js App Router baseline, strict TypeScript, Tailwind CSS, TanStack Query, typed API client, and Playwright smoke testing. NO dashboards or business screens.
- **Files/Folders to Create/Change:**
  - `apps/web/app/` (`layout.tsx`, `page.tsx`, `loading.tsx`, `error.tsx`, `not-found.tsx`, `globals.css`, `providers.tsx`, `dev-demo/page.tsx`)
  - `apps/web/components/` (`layout/Shell.tsx`, `feedback/LoadingSpinner.tsx`)
  - `apps/web/lib/` (`env.ts`, `utils.ts`)
  - `apps/web/services/api.ts`
  - `packages/api-client/src/index.ts` (Typed API client, standard error envelope, in-memory tokens only)
  - `packages/shared-types/src/index.ts` (API error envelopes, health response types)
  - `infrastructure/docker/web.Dockerfile` (Multi-stage non-root container)
  - `docker-compose.yml` (Added `web` service on port 3000)
  - `apps/web/playwright.config.ts`, `apps/web/e2e/smoke.spec.ts`
- **Dependencies:** L0.1 - L0.6.
- **Tests That Prove It Works:**
  - `pnpm --filter @lims/web build` succeeds with zero errors.
  - `pnpm --filter @lims/web typecheck` exits code 0 with strict typing.
  - `pnpm --filter @lims/web lint` exits code 0 with zero warnings.
  - Playwright smoke tests verify home page title/branding and dev-demo client form validation.
- **Definition of Done:**
  - [x] `pnpm --filter web build`, lint and typecheck pass cleanly.
  - [x] Centralized API client enforces in-memory token transport (no tokens in localStorage).
  - [x] Playwright E2E smoke tests execute and pass.
  - [x] Zero business screens or mock dashboards exist.

---

#### Level L0.8: S3/MinIO Private Storage Subsystem

- **Goal:** Implement private S3-compatible file storage driver, bucket bootstrapping, tenant-isolated path generation, MIME magic byte validation, and presigned URL generator.
- **Files/Folders to Create/Change:**
  - `apps/api/app/infrastructure/storage/s3.py`
  - `apps/api/app/infrastructure/storage/validator.py` (MIME magic check, max file size enforcement)
  - `apps/api/tests/infrastructure/test_storage.py`
- **Dependencies:** L0.7.
- **Tests That Prove It Works:**
  - Test uploading a file to MinIO with tenant path prefix (`tenants/{tenant_id}/...`).
  - Test generating presigned download URL with short TTL.
  - Test rejecting a file where the extension says `.pdf` but header magic bytes are executable/invalid.
- **Definition of Done:**
  - [ ] Storage client connects to MinIO (dev) or AWS S3 (prod) seamlessly.
  - [ ] No public read access permitted on storage buckets.
  - [ ] Magic byte inspection validates file types independently of client headers.

---

#### Level L0.9: Next.js Frontend Foundation

- **Goal:** Initialize `apps/web` with Next.js App Router, strict TypeScript, Tailwind CSS, TanStack Query provider, centralized API client, error boundaries, and shared layouts.
- **Files/Folders to Create/Change:**
  - `apps/web/package.json`, `apps/web/tsconfig.json`, `apps/web/tailwind.config.ts`, `apps/web/next.config.js`
  - `apps/web/app/layout.tsx`, `apps/web/app/providers.tsx`
  - `apps/web/lib/api-client.ts` (Axios / Fetch wrapper with baseURL, interceptors, correlation ID)
  - `apps/web/components/ui/` (Button, Input, Card, Modal, ErrorBoundary)
  - `apps/web/tests/foundation.test.tsx`
- **Dependencies:** L0.1, L0.7.
- **Tests That Prove It Works:**
  - `pnpm --filter web build` compiles cleanly with zero TypeScript or lint errors.
  - Unit test verifying API client appends correlation IDs and baseURL from environment.
- **Definition of Done:**
  - [ ] Strict TypeScript mode enabled (`strict: true`, `noImplicitAny: true`).
  - [ ] TanStack Query and React Hook Form libraries installed and configured.
  - [ ] Layout root renders without console warnings or hydration errors.

---

#### Level L0.10: Mobile Foundation & CI/CD Pipeline

- **Goal:** Initialize React Native Expo app foundation with Expo Router and SecureStore abstraction, alongside GitHub Actions CI workflows for linting, typing, and testing across the monorepo.
- **Files/Folders to Create/Change:**
  - `apps/mobile/package.json`, `apps/mobile/app.json`, `apps/mobile/tsconfig.json`
  - `apps/mobile/src/storage/secure-store.ts` (Platform keychain/keystore abstraction; never AsyncStorage)
  - `apps/mobile/src/api/client.ts`
  - `.github/workflows/ci.yml` (Lint, Typecheck, Pytest, Playwright stub)
  - `.github/workflows/security.yml` (Secret scanning, dependency vulnerability audit)
- **Dependencies:** L0.1, L0.9.
- **Tests That Prove It Works:**
  - `pnpm --filter mobile lint` and TypeScript check pass.
  - GitHub Actions workflow runs locally or via synthetic runner and completes with green status.
- **Definition of Done:**
  - [x] Mobile foundation prevents token storage in AsyncStorage; uses `expo-secure-store`.
  - [x] CI pipeline validates backend (Ruff + Pytest) and frontend (ESLint + `tsc`).
  - [x] Module 0 is completely verified and ready for Module 1 domain models.

---

### Module 1: Super Admin, Laboratory Onboarding & License Management (L1.1 – L1.14)

```
[L1.1 Core Domain Schema & Migrations]
         │
         ├─────────────────────────────────────────┐
         ▼                                         ▼
[L1.2 Cryptographic License Engine]        [L1.3 Super Admin Auth & MFA]
         │                                         │
         └───────────────────┬─────────────────────┘
                             ▼
                 [L1.4 Lab & Tenant Onboarding API]
                             │
                             ├─────────────────────────────────────────┐
                             ▼                                         ▼
                 [L1.5 Celery Email Subsystem]             [L1.6 License Resend & Lifecycle]
                             │                                         │
                             └───────────────────┬─────────────────────┘
                                                 ▼
                                     [L1.7 Activation Validation API]
                                                 │
                                                 ▼
                                     [L1.8 Atomic Redemption & Onboarding]
                                                 │
                                                 ▼
                                     [L1.9 Lab Auth & Dual-State Gatekeeper]
                                                 │
                                                 ├─────────────────────────────────────┐
                                                 ▼                                     ▼
                                     [L1.10 Subscription Lifecycle & Exp]  [L1.11 Renewal & Payments Ledger]
                                                 │                                     │
                                                 └───────────────────┬─────────────────┘
                                                                     ▼
                                                         [L1.12 Super Admin Web Portal]
                                                                     │
                                                                     ▼
                                                         [L1.13 Laboratory Web Portal]
                                                                     │
                                                                     ▼
                                                         [L1.14 E2E Testing & Audit Matrix]
```

---

#### Level L1.1: Core Domain Schema & Alembic Migrations

- **Goal:** Implement the complete relational schema for all 18 Module 1 entities (13 core entities from spec section 8 + supporting categories, durations, roles, challenges, and sessions) with strict database constraints, partial indexes, immutability triggers, and RLS policies.
- **Files/Folders Created/Changed:**
  - `apps/api/app/modules/common/enums.py` (Domain enums for status, payment, event, and actor categories)
  - `apps/api/app/modules/platform/models.py` (`platform_roles`, `platform_admins`, `audit_logs`)
  - `apps/api/app/modules/laboratories/models.py` (`laboratory_types`, `laboratories`, `tenants`, `lab_contacts`, `lab_users`)
  - `apps/api/app/modules/subscriptions/models.py` (`subscription_plans`, `subscription_duration_options`, `subscriptions`, `subscription_transactions`, `subscription_events`)
  - `apps/api/app/modules/licenses/models.py` (`license_keys`, `activation_attempts`, `otp_challenges`, `refresh_sessions`, `email_logs`)
  - `apps/api/app/modules/__init__.py` (All 18 models registered in Base metadata)
  - `apps/api/migrations/versions/0002_module_1_schema.py` (Full migration with triggers and RLS)
  - `apps/api/scripts/seed.py`, `infrastructure/scripts/seed.sh`, `infrastructure/scripts/seed.ps1` (Deterministic seeding)
  - `docs/database/module1-erd.md` (Mermaid ERD with schema catalog and constraint mapping)
  - `apps/api/tests/modules/test_module1_constraints.py` (9 comprehensive integration constraint tests)
- **Dependencies:** L0.3, L0.4.
- **Tests That Prove It Works:**
  - Migration cleanly creates all tables, foreign keys, triggers, and indexes (`alembic upgrade head`).
  - Rollback `alembic downgrade 0001_baseline` and re-upgrade `head` run cleanly without residual locks.
  - Constraint tests verifying uniqueness of `license_keys.key_hash`, normalized `lab_users.email`, 1-to-1 tenant/laboratory constraint, single initial admin per lab, license redemption immutability trigger, cascade delete blocks, and append-only triggers.
- **Definition of Done:**
  - [x] All 18 tables (13 from spec section 8 + 5 supporting tables) mapped with SQLAlchemy 2.0 mapped_column types.
  - [x] Unique constraint on normalized activation email and license key hash.
  - [x] Foreign keys enforce `RESTRICT` on all dependencies (no cascading deletions for subscriptions, transactions, events, or audit logs).
  - [x] Immutability trigger prevents updates/deletions on redeemed license keys.
  - [x] Append-only triggers prevent UPDATE/DELETE on `audit_logs` and `subscription_events`.
  - [x] RLS policies applied to tenant tables (`lab_users`, `lab_contacts`) and super admin platform tables.
  - [x] Clean migration upgrade and downgrade verified.
  - [x] All 9 constraint integration tests passing.

---

#### Level L1.2: Security Building Blocks & Cryptographic Verification

- **Goal:** Build reusable, hardened, and well-tested security utilities across all platform layers: Argon2id password hashing and policy enforcement, 16-digit license generator with versioned HMAC-SHA256, OTP service with rate limiting and attempt limits, JWT service with audience separation and reuse detection, TOTP MFA with AES-256-GCM encryption at rest, canonical email normalization, and sensitive credential log redaction.
- **Files/Folders Created/Changed:**
  - `apps/api/app/core/security/password.py` (Argon2id hashing, verify, needs_rehash, policy validator)
  - `apps/api/app/core/security/jwt.py` (JWT access tokens with kid rotation, audience segregation, refresh tokens)
  - `apps/api/app/core/security/encryption.py` (AES-256-GCM authenticated cipher)
  - `apps/api/app/core/security/totp.py` (RFC 6238 TOTP, encrypted-at-rest secrets, backup recovery codes)
  - `apps/api/app/core/security/manager.py` (Consolidated SecurityManager backwards-compatibility)
  - `apps/api/app/core/security/__init__.py` (Core security package re-exports)
  - `apps/api/app/modules/licenses/crypto.py` (CSPRNG 16-digit key generator, formatting, normalization, versioned HMAC)
  - `apps/api/app/modules/licenses/service.py` (Collision check, unique key generator, diagnostic masking)
  - `apps/api/app/modules/licenses/otp_service.py` (6-digit OTP, Argon2id hashing, TTL, attempt limits, sliding window limiter)
  - `apps/api/app/common/email.py` (Canonical email normalization and RFC validation)
  - `apps/api/app/common/audit.py` (Immutable audit logging with recursive sensitive data redaction)
  - `apps/api/app/core/logging.py` (Added JWT, token, OTP, and secret assignment regex masks)
  - `apps/api/app/core/config.py` (Argon2id, OTP, and TOTP encryption key settings)
  - `apps/api/tests/security/` (Dedicated test suite with 38 unit and integration tests)
- **Dependencies:** L1.1, L0.5, L0.6.
- **Tests That Prove It Works:**
  - `apps/api/tests/security/test_password_security.py` (Argon2id hash, verify, rehash, strength validator)
  - `apps/api/tests/security/test_license_crypto.py` (16-digit format, uniform entropy, HMAC verification, rotation, DB collision)
  - `apps/api/tests/security/test_otp_service.py` (6-digit code, Argon2id storage, single-use, expiry, attempt bounds, rate limit)
  - `apps/api/tests/security/test_jwt_service.py` (Super Admin vs Lab portal audience segregation, kid rotation, token reuse detection)
  - `apps/api/tests/security/test_totp_mfa.py` (RFC 6238 TOTP, AES-256-GCM encryption-at-rest, drift window, recovery codes)
  - `apps/api/tests/security/test_email_normalization.py` (Canonical lowercasing, whitespace trimming, RFC validation)
  - `apps/api/tests/security/test_audit_helper.py` (AuditLog creation with automatic state summary credential redaction)
  - `apps/api/tests/security/test_log_sanitization_scan.py` (Exhaustive log scan proving zero plaintext credentials appear in logs)
- **Definition of Done:**
  - [x] Password hashing with Argon2id, password strength validator (min 12 chars, upper, lower, digit, symbol), needs-rehash.
  - [x] License key service: 16 digits using `secrets.choice` (uniform, no modulo bias), "XXXX XXXX XXXX XXXX", versioned peppered HMAC-SHA256, constant-time compare, DB collision check, never logs full keys.
  - [x] OTP service: 6-digit CSPRNG, stored hashed (Argon2id), short TTL, max attempts, single-use, rate-limited via L0.5 limiter.
  - [x] JWT service: short-lived access tokens, rotating refresh tokens with kid, separate audiences (`imperium:super-admin` vs `imperium:lab`), no sensitive payload data, refresh token reuse detection.
  - [x] TOTP MFA helper (RFC 6238) with AES-256-GCM encrypted-at-rest secrets, hashed recovery codes.
  - [x] Email normalization utility used everywhere.
  - [x] Audit helper with automatic recursive credential redaction.
  - [x] All 38 security tests and full 128-test project regression suite passing 100% green.
  - [x] Log sanitization scan proves no full key/OTP/token/password appears in logs.

---

#### Level L1.3: Super Admin Authentication & Mandatory MFA Engine

- **Goal:** Implement Super Admin credentials login, TOTP MFA challenge, session tracking, token issuance (`role: super_admin`), and CLI seed utility.
- **Files/Folders to Create/Change:**
  - `apps/api/app/modules/super_admin/auth.py` (Password validation via Argon2id, TOTP verification via `pyotp`)
  - `apps/api/app/modules/super_admin/router.py` (`POST /api/v1/super-admin/auth/login`, `POST /api/v1/super-admin/auth/mfa/verify`)
  - `apps/api/app/modules/super_admin/cli.py` (`python -m app.cli seed-super-admin`)
  - `apps/api/tests/api/test_super_admin_auth.py`
- **Dependencies:** L1.1, L0.7.
- **Tests That Prove It Works:**
  - Login with correct password requires valid TOTP token before granting JWT.
  - Login fails with invalid password or wrong TOTP.
  - Issued JWT contains `role: "super_admin"` and cannot be used against tenant endpoints.
- **Definition of Done:**
  - [x] Super Admin password hashed with Argon2id.
  - [x] MFA is mandatory (cannot obtain access token without TOTP confirmation).
  - [x] Login rate limiting active via Redis.
  - [x] Platform audit entry logged upon login attempt.
  - [x] All 16 Super Admin auth & RBAC tests passing 100% green; full 144-test backend test suite passing.

---

#### Level L1.4: Super Admin Laboratory & Tenant Onboarding API

- **Goal:** Implement the primary lab onboarding workflow: create lab profile, tenant identity, initial pending subscription, and generate bonded 16-digit license key.
- **Files/Folders to Create/Change:**
  - `apps/api/app/modules/super_admin/schemas.py` (`LaboratoryCreateRequest`, `LaboratoryResponse`)
  - `apps/api/app/modules/super_admin/service.py` (`create_laboratory_with_tenant`)
  - `apps/api/app/modules/super_admin/router.py` (`POST /api/v1/super-admin/laboratories`, `GET /api/v1/super-admin/laboratories`)
  - `apps/api/tests/api/test_laboratories.py`
- **Dependencies:** L1.2, L1.3.
- **Tests That Prove It Works:**
  - `POST /api/v1/super-admin/laboratories` creates `laboratories`, `tenants`, `subscriptions`, and `license_keys` in an atomic transaction.
  - Laboratory listing returns registered labs with status `PENDING_ACTIVATION`.
  - Duplicate email or lab registration returns HTTP 409/422.
- **Definition of Done:**
  - [x] All required fields from spec section 3.1, 3.2, and 3.3 validated.
  - [x] Atomic creation: Laboratory, Tenant, LabContact, Subscription (PENDING), and Transaction created in a single transaction.
  - [x] Unique activation email rule enforced with non-enumerating HTTP 409 Conflict.
  - [x] Calculated totals strictly computed server-side with Decimal.
  - [x] Listing with pagination, searching, sorting, and filters (status, type, payment, expiry window).
  - [x] Lookups for laboratory types, plans, duration options, locations, and Super Admin type maintenance.
  - [x] Deny-by-default RBAC and audit log recording for creation and updates.
  - [x] All 11 laboratory API tests and full 155-test project regression suite passing 100% green.
  - [x] Acceptance Scenario 2 passes.

---

#### Level L1.5: License Issuance, Resend & Email Notification Pipeline

- **Goal:** Super Admin can issue a single-use license, resend activation via zero-knowledge revoke-and-reissue, revoke keys, and deliver activation emails via Celery background workers.
- **Files/Folders Created/Changed:**
  - `apps/api/app/modules/notifications/` (`email_service.py`, `tasks.py`, `templates/activation_email.html`, `templates/activation_email.txt`, `templates/activation_instructions.html`, `templates/activation_instructions.txt`)
  - `apps/api/app/modules/licenses/` (`schemas.py`, `service.py`, `router.py`, `crypto.py`, `models.py`)
  - `apps/api/app/infrastructure/db/engine.py` (Added `get_sync_session_factory` with `NullPool` for clean Celery background operations)
  - `apps/api/app/core/config.py` & `.env.example` (Added `SHOW_RAW_LICENSE_KEY_ON_ISSUANCE`, portal URLs)
  - `apps/api/app/main.py` (Mounted license routers on `/api/v1/super-admin`)
  - `apps/api/tests/api/test_license_issuance.py` (10 comprehensive tests)
- **Dependencies:** L1.1 - L1.4.
- **Tests That Prove It Works:**
  - `POST /api/v1/super-admin/laboratories/{id}/issue-license` generates 16-digit key, stores only HMAC-SHA256, transitions status to `SENT`.
  - Database verification proves raw key is never persisted or logged.
  - Activation email dispatched via Celery to Mailpit on port 1025/8025 with formatted 16-digit key.
  - `POST /api/v1/super-admin/laboratories/{id}/resend-activation` revokes old unredeemed key and issues a new key.
  - Resend and revocation strictly refuse on already `REDEEMED` licenses (HTTP 400).
  - Manual revocation requires explicit confirmation flag.
  - Failed email deliveries update `email_logs` status to `FAILED`, record error message, and retry with exponential backoff.
  - Audit logs recorded for `LICENSE_ISSUED`, `LICENSE_RESENT`, `LICENSE_REVOKED`.
- **Definition of Done:**
  - [x] Generated key is 16 digits, only HMAC hash is stored (verified by inspecting PostgreSQL).
  - [x] Email appears in Mailpit with formatted key and escaped parameters.
  - [x] Resend revokes old unredeemed key and issues fresh key (Option C).
  - [x] Redeemed key cannot be re-sent or revoked (immutable).
  - [x] Email failure is logged to `email_logs` and retried with exponential backoff.
  - [x] Acceptance Scenarios 3 and 4 pass cleanly.
  - [x] All 10 license issuance tests and full 165-test project regression suite passing 100% green.

---

#### Level L1.6: Single-Use Laboratory Activation API (L1.7 & L1.8 Combined)

- **Goal:** Implement complete single-use activation pipeline per spec sections 4.2–4.4 and 7.1–7.2 (`POST /api/v1/lab/activation/validate`, `POST /api/v1/lab/activation/send-otp`, `POST /api/v1/lab/activation/verify-otp`, `POST /api/v1/lab/activation/complete`).
- **Files/Folders Created/Changed:**
  - `apps/api/app/modules/licenses/activation_router.py` (Validation, OTP issuance/verification, and atomic completion endpoints)
  - `apps/api/app/modules/licenses/activation_service.py` (Rate limits, lockout tracking, Redis activation sessions, atomic row-locked redemption)
  - `apps/api/app/modules/licenses/activation_schemas.py` (Pydantic v2 schemas for all activation requests and responses)
  - `apps/api/app/modules/notifications/templates/activation_otp.html` & `.txt` (Verification code email templates)
  - `apps/api/app/modules/notifications/templates/welcome_email.html` & `.txt` (Welcome email templates)
  - `apps/api/app/modules/notifications/email_service.py` (Renderers for activation OTP and welcome emails)
  - `apps/api/tests/api/test_activation_flow.py` (11 acceptance tests covering Scenarios 5–11)
- **Dependencies:** L1.2, L1.4, L1.5.
- **Tests That Prove It Works:**
  - Submitting matching email and 16-digit key succeeds and issues an activation session token.
  - Submitting incorrect email or key fails with generic error (anti-enumeration).
  - 5 rapid failed attempts from an email or 10 from an IP trigger HTTP 429 lockout.
  - OTP verification validates 6-digit code sent to registered email.
  - Successful redemption marks license `REDEEMED`, creates user in `lab_users`, and sets subscription `start_date` and `end_date`.
  - Reusing an already redeemed key fails permanently with HTTP 400.
  - Concurrent requests trying to redeem the same license key simultaneously result in exactly 1 success (201) and 1 rejection (400/409).
- **Definition of Done:**
  - [x] Constant-time comparison used for key verification.
  - [x] Activation deadline verified against current UTC time.
  - [x] OTP stored in Redis with 10-minute TTL and max 3 attempts.
  - [x] Transaction uses row-level locking (`SELECT ... FOR UPDATE`) to prevent concurrent redemption race conditions.
  - [x] Subscription clock starts exactly at redemption timestamp (`now()`).
  - [x] Welcome email dispatched asynchronously upon successful completion.
  - [x] All Acceptance Scenarios 5–11 passing 100% green.
  - [x] Full regression test suite (176 tests) passing 100% green.

---

#### Level L1.7: Laboratory User Authentication & Dual-State Gatekeeper (L1.9 in Master Prompt)

- **Goal:** Implement laboratory user login, refresh token rotation, JWT issuance with `tenant_id`, tenant RLS context binding, and the FastAPI Dual-State Gatekeeper dependency.
- **Files/Folders Created/Changed:**
  - `apps/api/app/modules/laboratories/auth_router.py` (`POST /api/v1/lab/auth/login`, `POST /api/v1/lab/auth/refresh`, `POST /api/v1/lab/auth/logout`, `POST /api/v1/lab/auth/forgot-password`, `POST /api/v1/lab/auth/reset-password`, `GET /api/v1/lab/me`)
  - `apps/api/app/modules/laboratories/auth_service.py` (Dual-state evaluation, token rotation, Argon2id verification, cache management, password reset)
  - `apps/api/app/modules/laboratories/auth_schemas.py` (Pydantic v2 schemas for authentication, tokens, password resets, and responses)
  - `apps/api/app/modules/laboratories/dependencies.py` (`get_current_lab_user`, `require_active_tenant`, `@require_active_tenant_task`)
  - `apps/api/app/modules/notifications/email_service.py` & templates (`password_reset.html`, `password_reset.txt`)
  - `apps/api/app/main.py` (Mounted `lab_auth_router` and `lab_portal_router` under `/api/v1/lab`)
  - `apps/api/tests/api/test_lab_auth_and_gatekeeper.py` (9 acceptance tests covering Scenarios 12, 13, 16, 17, 18, 19, token rotation, password reset, and background task guard)
- **Dependencies:** L1.6, L0.5.
- **Tests That Prove It Works:**
  - Activated Lab Admin logs in with email + password; no license key requested.
  - Protected tenant endpoint allows access when lab and subscription are `ACTIVE`.
  - Protected endpoint returns HTTP 403 `{"code": "SUBSCRIPTION_EXPIRED"}` when subscription is expired.
  - Protected endpoint returns HTTP 403 `{"code": "LAB_SUSPENDED"}` when lab is suspended, even with valid unexpired JWT.
  - Immediate reactivation restores operational access without requiring re-login.
  - Lab tokens (`aud="imperium:lab"`) strictly rejected on Super Admin routes with HTTP 401/403.
  - Direct PostgreSQL RLS isolation test verifies Lab A cannot query Lab B contacts or users.
- **Definition of Done:**
  - [x] Tenant state cached in Redis (`tenant:state:{id}`) for sub-millisecond evaluation with immediate invalidation on suspension/reactivation.
  - [x] Refresh token stored as SHA-256 hash in database with single-use rotation and reuse detection.
  - [x] Token never contains sensitive credentials or secrets (`aud="imperium:lab"`).
  - [x] Tenant context derived purely from DB association (`SET LOCAL app.current_tenant_id`) ignoring client headers/parameters.
  - [x] Background task guard decorator `@require_active_tenant_task` refuses operational work for blocked tenants.
  - [x] All Acceptance Scenarios 12, 13, 16, 17, 18, 19 passing 100% green.
  - [x] Full regression test suite (185 tests) passing 100% green.

---

#### Level L1.9: Suspension, Platform User Management, Identity Recovery & Audit APIs (L1.10 in Initial Roadmap)

- **Goal:** Deliver the final administrative controls for Super Admins: laboratory suspension and reactivation with required reason and step-up confirmation, platform user lifecycle management and role assignments, controlled identity recovery for lost administrator emails (enforcing the two-person authorization rule and license key immutability), queryable audit logs API, and step-up confirmation for financial adjustments/refunds.
- **Files/Folders Created/Changed:**
  - `apps/api/app/modules/super_admin/confirmation.py` (Step-up action confirmation helper supporting Argon2id password and 6-digit TOTP MFA verification)
  - `apps/api/app/modules/laboratories/schemas.py` & `service.py` & `router.py` (`POST /api/v1/super-admin/laboratories/{id}/suspend` and `/reactivate` with confirmation, session revocation, Redis gatekeeper cache invalidation, and Celery notification emails)
  - `apps/api/app/modules/subscriptions/schemas.py` & `service.py` (Mandatory confirmation check for `ADJUSTMENT` and `REFUND` financial transaction recording)
  - `apps/api/app/modules/super_admin/user_schemas.py`, `user_service.py`, `user_router.py` (CRUD for platform admins, role listings, deactivation session revocation, forced MFA reset, and manual session revocation)
  - `apps/api/app/modules/super_admin/recovery_schemas.py`, `recovery_service.py`, `recovery_router.py` (Audited identity recovery with two-person authorization rule, 15-minute Redis challenge, OTP email verification, and license key immutability invariant assertion)
  - `apps/api/app/modules/super_admin/audit_schemas.py`, `audit_service.py`, `audit_router.py` (`GET /api/v1/super-admin/audit-logs` with actor, action, target, lab/tenant, date range, and free-text search filters)
  - `apps/api/app/modules/notifications/templates/` (`lab_suspended.html/txt`, `lab_reactivated.html/txt`, `identity_recovery_otp.html/txt`, `identity_recovery_complete.html/txt`)
  - `apps/api/app/modules/notifications/email_service.py` (Renderers for suspension, reactivation, recovery OTP, and recovery complete notices)
  - `apps/api/tests/api/test_super_admin_controls_and_audit.py` (8 acceptance tests proving Scenarios 16, 17, 20, identity recovery license immutability, two-person authorization rule, audit log queryability, and audit coverage across all sensitive endpoints)
- **Dependencies:** L1.8, L1.7, L1.4, L0.6.
- **Tests That Prove It Works:**
  - Scenario 16: Super Admin suspends lab -> lab status becomes `SUSPENDED` -> Redis cache invalidated -> active sessions revoked -> lab users immediately receive HTTP 403 `LAB_SUSPENDED`.
  - Scenario 17: Super Admin reactivates lab -> lab status restored -> Redis cache invalidated -> lab users succeed (if subscription is valid).
  - Reactivating an expired lab restores status to `ACTIVE` but leaves operational access blocked with `SUBSCRIPTION_EXPIRED` (suspension is strictly independent of subscription expiry).
  - Platform user lifecycle: create admin, list admins, get admin, force MFA re-enrollment, revoke sessions, deactivation revokes all active sessions.
  - Scenario 20: Identity recovery flow: OTP sent to new email -> second distinct Super Admin authorizes -> lab official email, contact email, and user emails updated -> all active tenant sessions revoked -> gatekeeper cache invalidated -> `license_keys` table row state is strictly unmodified and verified by pre/post snapshot.
  - Payment adjustments and refunds reject without confirmation password or MFA code.
  - Audit logs endpoint filters accurately and audit coverage test asserts all 18 sensitive administrative operations write immutable audit records.
- **Definition of Done:**
  - [x] Suspension is independent of subscription expiry state.
  - [x] Redis cache invalidated and active sessions revoked immediately upon suspension or reactivation.
  - [x] Additional confirmation (password or TOTP MFA) enforced for suspension, reactivation, and payment adjustments.
  - [x] Platform user management supports creation, updates, session revocation, and forced MFA reset.
  - [x] Controlled identity recovery enforces two-person Super Admin authorization, OTP verification, and strictly NEVER modifies or reactivates `license_keys`.
  - [x] `GET /audit-logs` supports filtering across actors, actions, targets, date ranges, and text search; sensitive endpoint audit coverage verified.
  - [x] Acceptance Scenarios 16, 17, and 20 pass cleanly.
  - [x] Full platform regression test suite (all 219 tests) passing 100% green.

---

#### Level L1.8: Subscription and Payment Management (L1.11 in Master Spec)

- **Goal:** Implement Super Admin APIs for subscriptions, payments, and renewals per spec sections 6.3–6.4 with exact date calculation (active vs expired), transaction payment recording, receipts, and ledger queries.
- **Files/Folders Created/Changed:**
  - `apps/api/app/modules/subscriptions/date_calculator.py` (Enterprise calendar date arithmetic with `relativedelta`, month-end clipping, leap year handling, and UTC/IST timezone handling)
  - `apps/api/app/modules/subscriptions/billing_calculator.py` (Deterministic Decimal pricing, ledger balances, and dynamic derived payment status)
  - `apps/api/app/modules/subscriptions/schemas.py` (Pydantic v2 schemas for list, details with timeline events, payments, verification, and renewals)
  - `apps/api/app/modules/subscriptions/service.py` (Subscription detail queries, payment recording, receipt upload to private S3, verification, and renewal)
  - `apps/api/app/modules/subscriptions/router.py` (`GET/POST /api/v1/super-admin/subscriptions`, `GET/POST /api/v1/super-admin/payments`)
  - `apps/api/app/infrastructure/storage/policy.py` & `service.py` (Added `receipts` storage category, `.html` support, SSE dev fallback)
  - `apps/api/app/modules/notifications/templates/` (`payment_confirmation.html/txt`, `renewal_confirmation.html/txt`, `payment_receipt.html`)
  - `apps/api/app/modules/notifications/email_service.py` (Renderers for payment, renewal, and receipt documents)
  - `apps/api/tests/unit/test_date_calculations.py` (13 table-driven date math tests)
  - `apps/api/tests/unit/test_billing_calculator.py` (6 Decimal ledger arithmetic tests)
  - `apps/api/tests/api/test_subscriptions_and_payments.py` (7 comprehensive acceptance tests covering Scenarios 14 & 15)
- **Dependencies:** L1.7, L1.4.
- **Tests That Prove It Works:**
  - `POST /subscriptions/{id}/payments` creates transaction entry, updates ledger, generates HTML receipt in private S3 storage, and queues payment confirmation email.
  - Verification step transitions `PENDING` to `PAID` with audit log.
  - Duplicate payment reference rejected with HTTP 409 Conflict.
  - Renewing an active subscription extends `end_date = existing_end_date + duration` while preserving original `start_date`.
  - Renewing an expired subscription sets `end_date = renewal_effective_date + duration` and reactivates same tenant, lab, and user accounts.
  - Default rule rejects renewal if outstanding payment exists, unless audited credit terms override is supplied.
  - PostgreSQL `ondelete="RESTRICT"` prevents cascading deletes on payments.
  - CSV export endpoint streams RFC 4180 formatted payments ledger.
- **Definition of Done:**
  - [x] Date calculations account for leap years and month boundaries accurately (Jan 31 -> Feb 28/29, Aug 31 -> Sep 30, Feb 29 + 1 yr -> Feb 28).
  - [x] No payment records can be deleted (RESTRICT constraints enforced; append-only ledger).
  - [x] Receipts uploaded to S3 storage service and served privately (never public URLs).
  - [x] Payment and renewal confirmation emails dispatched via Celery background worker.
  - [x] Renewal preserves and reactivates the same tenant and data without issuing a new key.
  - [x] Acceptance Scenarios 14 and 15 pass cleanly.
  - [x] All 26 new unit & acceptance tests passing 100% green; full 211-test platform test suite passing.

---

#### Level L1.10: Celery Beat Jobs for the Subscription Lifecycle

- **Goal:** Automate expiry enforcement, unredeemed activation deadline expiration, and proactive renewal reminder notifications via idempotent scheduled Celery jobs, with time-travel clock injection, tenant task guards, and job health observability APIs.
- **Files/Folders Created/Changed:**
  - `apps/api/app/modules/subscriptions/lifecycle_service.py` (Domain service for subscription expiration, event logging, Redis gatekeeper invalidation, and 30-day/7-day renewal reminder email queuing with strict deduplication)
  - `apps/api/app/modules/licenses/lifecycle_service.py` (Domain service for unredeemed license deadline expiration and 3-day activation deadline reminder notices)
  - `apps/api/app/modules/subscriptions/lifecycle_tasks.py` (Celery background tasks scheduled on `"scheduled"` queue: `check_subscription_expiries_task`, `send_renewal_reminders_task`, `check_license_activation_deadlines_task`, `send_activation_deadline_reminders_task`)
  - `apps/api/app/infrastructure/celery/app.py` (Task queue routing for `"scheduled"` and Celery beat schedule config)
  - `apps/api/app/modules/super_admin/job_observability.py` (Redis-backed operational telemetry tracking run history, metrics, duration, and error alerts)
  - `apps/api/app/modules/super_admin/jobs_schemas.py` & `jobs_router.py` (`GET /api/v1/super-admin/jobs/health` and `POST /api/v1/super-admin/jobs/{job_name}/run`)
  - `apps/api/app/modules/notifications/templates/` (`subscription_expired.html/txt`, `renewal_reminder.html/txt`, `activation_deadline_reminder.html/txt` with pure white / light premium theme)
  - `apps/api/app/modules/notifications/email_service.py` (Renderers for lifecycle notification templates)
  - `apps/api/tests/api/test_subscription_lifecycle_jobs.py` (6 acceptance tests simulating Day 30, Day 7, Day 0, Day +1, idempotency deduplication, task guard vs lifecycle, and job health observability)
- **Dependencies:** L1.9, L1.8, L1.7, L0.7.
- **Tests That Prove It Works:**
  - Day 30 and Day 7 renewal reminders: reminders dispatched to registered administrator; executing job twice produces zero duplicate emails.
  - Day 0 & Day +1 expiry enforcement: status transitions from `ACTIVE` to `EXPIRED`, `SubscriptionEvent` recorded with actor `SYSTEM`, Redis gatekeeper cache evicted, operational access returns HTTP 403 `SUBSCRIPTION_EXPIRED`, notification email dispatched; running again on Day +1 produces 0 duplicate events or emails.
  - Unredeemed license keys past activation deadline transition to `EXPIRED`; 3-day activation reminders sent deduplicated.
  - Operational tenant background tasks decorated with `@require_active_tenant_task` block expired/suspended tenants, while lifecycle notifications run unimpeded.
  - Job health observability tracks job telemetry in Redis; manual trigger endpoint runs jobs synchronously or asynchronously.
- **Definition of Done:**
  - [x] Hourly/daily idempotent Celery beat jobs on `"scheduled"` queue.
  - [x] Subscriptions marked `EXPIRED` append `SubscriptionEvent` and immediately evict Redis gatekeeper cache.
  - [x] Unredeemed license keys marked `EXPIRED` after activation deadline.
  - [x] 30-day and 7-day renewal reminders and 3-day activation deadline reminders sent at most once per trigger.
  - [x] Pure white / light premium theme strictly preserved in email templates.
  - [x] Observability endpoints (`GET /jobs/health`, `POST /jobs/{name}/run`) active for Super Admins.
  - [x] Time-travel friendly design with pluggable clock injection proven across all test simulations.
  - [x] Full regression test suite (all 225 tests) passing 100% green.

---

#### Level L1.11: Dashboard Stats & Shared Frontend Building Blocks

- **Goal:** Implement the Super Admin aggregate metrics backend with 30s Redis cache, establish Next.js portal route groups (`/super-admin/*` and `/lab/*`) with isolated auth providers and in-memory token security (zero localStorage), deliver a strict white/light premium enterprise UI kit with modern transparent frosted glass accents, and prove cross-portal guard isolation with Playwright E2E tests.
- **Files/Folders Created/Changed:**
  - `apps/api/app/modules/super_admin/dashboard_schemas.py` (`SuperAdminDashboardResponse`, `RecentActivityItem`)
  - `apps/api/app/modules/super_admin/dashboard_service.py` (Aggregate SQL metrics queries, audit log join, Redis cache with 30s TTL)
  - `apps/api/app/modules/super_admin/dashboard_router.py` (`GET /api/v1/super-admin/dashboard` protected by `system:view` permission)
  - `apps/api/tests/api/test_super_admin_dashboard.py` (Acceptance tests verifying aggregate metrics, 30s Redis cache, and permissions)
  - `packages/shared-types/src/index.ts` (Domain types for dashboard stats, activity items, user profiles, login/me responses)
  - `packages/api-client/src/index.ts` (Typed API methods for dashboard and auth across Super Admin and Lab portals)
  - `apps/web/tailwind.config.ts` (Disabled dark mode, added `shadow-glass`, `shadow-xs`, `shadow-2xs`, `fontSize.2xs`)
  - `apps/web/app/globals.css` (Strict white/light enterprise variables and custom frosted glass utility classes `.glass-card`, `.glass-topbar`, `.glass-sidebar`, `.glass-panel`, `.glass-modal`, `.glass-pill`)
  - `apps/web/components/ui/` (`StatusBadge`, `DataTable`, `EmptyState`, `LoadingState`, `ErrorState`, `Toast`, `ConfirmationDialog`, `FormInput`, `FormSelect`, `FormTextarea`, `FormCheckbox`)
  - `apps/web/components/gatekeeper/` (`SubscriptionExpiredPage`, `LabSuspendedPage`)
  - `apps/web/components/layout/` (`DashboardShell` with frosted glass topbar and collapsible navigation)
  - `apps/web/modules/auth/` (`SuperAdminAuthProvider`, `SuperAdminGuard`, `LabAuthProvider`, `LabGuard`)
  - `apps/web/app/(super-admin)/` (`layout.tsx`, `super-admin/dashboard/page.tsx`, `super-admin/login/page.tsx`)
  - `apps/web/app/(lab)/` (`layout.tsx`, `lab/dashboard/page.tsx`, `lab/login/page.tsx`)
  - `apps/web/app/page.tsx` (Enterprise gateway landing page connecting to isolated portals)
  - `apps/web/e2e/route-guards.spec.ts` (11 Playwright E2E tests verifying route guards, gateway navigation, gatekeeper interception, and shell rendering)
- **Dependencies:** L1.10, L1.9, L1.8, L1.7, L1.4.
- **Tests That Prove It Works:**
  - `GET /api/v1/super-admin/dashboard` returns real-time counts for laboratories, active licenses, expiring soon (30 days), pending payments, total outstanding amount, and recent audit activity.
  - Redis cache stores dashboard response with 30s TTL; subsequent requests hit cache unless `bypass_cache=true` is requested.
  - Unauthenticated access to `/super-admin/dashboard` redirects immediately to `/super-admin/login`.
  - Unauthenticated access to `/lab/dashboard` redirects immediately to `/lab/login`.
  - Lab user token/credentials presented to `/super-admin/*` are rejected and redirected to login.
  - Super Admin credentials presented to `/lab/*` are rejected and redirected to login.
  - Expired laboratory subscription displays full-page `<SubscriptionExpiredPage />` with plan name, cutoff date, and renewal guidance.
  - Suspended laboratory displays full-page `<LabSuspendedPage />` with administrative gating notice.
  - Authorized Super Admin sees dashboard shell, metric cards, and recent activity ledger.
  - Authorized Lab user sees diagnostic workspace shell with RLS authorization indicators.
- **Definition of Done:**
  - [x] Backend `GET /super-admin/dashboard` aggregate metrics with 30s Redis cache.
  - [x] Two isolated route groups (`/super-admin/*` and `/lab/*`) with separate layouts, guards, and auth contexts.
  - [x] Strict token security: in-memory access token + httpOnly refresh cookie; zero localStorage usage.
  - [x] Strict white/light premium enterprise theme (clean white #ffffff cards, crisp #e2e8f0 borders, soft #f8fafc backdrop, #0f172a typography) with modern transparent frosted glass UI accents.
  - [x] Shared UI Kit: status badges, data table with pagination/sorting/filtering, form fields (React Hook Form + Zod), toast notifications, confirmation dialogs, loading skeletons, and full-page gatekeeper pages.
  - [x] Typed API hooks and methods exported from `@lims/api-client` and `@lims/shared-types`.
  - [x] Playwright E2E test suite (11/11 tests passing) proves cross-portal isolation, unauthenticated redirection, gatekeeper interceptions, and authorized shell rendering.

---

#### Level L1.12: Super Admin Web Portal

- **Goal:** Develop the complete Super Admin web interface in Next.js matching all pages and features in spec section 2 and 11.
- **Files/Folders to Create/Change:**
  - `apps/web/app/(super-admin)/super-admin/login/page.tsx`
  - `apps/web/app/(super-admin)/super-admin/dashboard/page.tsx`
  - `apps/web/app/(super-admin)/super-admin/laboratories/page.tsx`
  - `apps/web/app/(super-admin)/super-admin/laboratories/new/page.tsx`
  - `apps/web/app/(super-admin)/super-admin/laboratories/[id]/page.tsx`
  - `apps/web/app/(super-admin)/super-admin/licenses/page.tsx`
  - `apps/web/app/(super-admin)/super-admin/subscriptions/page.tsx`
  - `apps/web/app/(super-admin)/super-admin/payments/page.tsx`
  - `apps/web/app/(super-admin)/super-admin/audit-logs/page.tsx`
  - `apps/web/modules/super-admin/components/` (Forms, confirmation dialogs, status badges)
  - `apps/web/tests/super-admin-portal.test.tsx`
- **Dependencies:** L1.4, L1.6, L1.10, L1.11, L0.9.
- **Tests That Prove It Works:**
  - Add Laboratory form validates all required fields, calculates GST and total amounts.
  - Action confirmation dialog triggers for suspension, reactivation, and renewal.
  - Dashboard displays metric cards (Total Labs, Active Licenses, Expiring Soon, Payments Pending).
- **Definition of Done:**
  - [x] All 12 Super Admin pages from spec section 11 delivered.
  - [x] Strict white / light premium enterprise theme applied across all pages (pure white #ffffff cards/surfaces, crisp #e2e8f0 borders, #f8fafc slate background, high-contrast readable typography; strictly NO dark theme / dark mode).
  - [x] Responsive layout with enterprise UI styling (Tailwind CSS) and frosted glass accents.
  - [x] Form submission connected via React Hook Form + Zod.
  - [x] Playwright E2E test suite (16/16 tests passing) verifies login+MFA, add lab wizard, copy-once key modal, Zod client-side errors, suspend/reactivate with re-auth, and renewal modal calculation.

---

#### Level L1.13: Laboratory Web Portal

- **Goal:** Develop the laboratory activation, authentication, and status notification pages in Next.js matching spec section 7 and 11.
- **Files/Folders to Create/Change:**
  - `apps/web/app/(lab)/lab/activate/page.tsx` (Enter email & 16-digit key)
  - `apps/web/app/(lab)/lab/activate/verify/page.tsx` (Enter 6-digit OTP)
  - `apps/web/app/(lab)/lab/activate/password/page.tsx` (Set strong password)
  - `apps/web/app/(lab)/lab/login/page.tsx` (Lab login)
  - `apps/web/app/(lab)/lab/forgot-password/page.tsx`
  - `apps/web/app/(lab)/lab/subscription-expired/page.tsx` (Status screen from spec section 6.2)
  - `apps/web/app/(lab)/lab/dashboard/page.tsx` (Baseline placeholder)
  - `apps/web/tests/lab-portal.test.tsx`
- **Dependencies:** L1.8, L1.9, L0.9.
- **Tests That Prove It Works:**
  - Activation wizard steps through: validate -> verify OTP -> set password -> redirect to login.
  - Subscription Expired page displays laboratory details, expiry date, and renewal contact message.
  - Normal login redirects to `/lab/dashboard`.
- **Definition of Done:**
  - [x] All Laboratory portal pages from spec section 7 & 11 delivered (/lab/activate multi-step flow, /lab/login, /lab/forgot-password, /lab/subscription-expired, /lab/suspended, minimal /lab/dashboard placeholder).
  - [x] Strict white / light premium theme applied across all pages (clean pure white #ffffff surfaces, crisp #e2e8f0 borders, #f8fafc backdrop, deep text; strictly NO dark theme / dark mode).
  - [x] Password form validates strength (min 12 chars, upper, lower, digit, symbol, confirmation match).
  - [x] Expired state screen matches spec section 6.2 verbatim.
  - [x] Playwright E2E suite (23/23 tests passing) verifies complete activation journey, generic error anti-enumeration, reused key rejection, password rules, spec 6.2 expired page, suspended page, and forgot password flow.

---

#### Level L1.14: End-to-End Testing & Security Audit

- **Goal:** Execute Playwright E2E test suites for all 20 acceptance scenarios, perform automated multi-tenant penetration tests, and verify complete security hardening.
- **Files/Folders to Create/Change:**
  - `tests/e2e/super_admin.spec.ts`
  - `tests/e2e/lab_onboarding.spec.ts`
  - `tests/e2e/subscription_lifecycle.spec.ts`
  - `tests/security/rls_penetration.py` (Script proving Lab A cannot access Lab B)
  - `tests/security/role_penetration.py` (Proving Lab Admin cannot access Super Admin)
- **Dependencies:** L1.12, L1.13.
- **Tests That Prove It Works:**
  - All 20 acceptance criteria scenarios pass cleanly in CI.
  - Direct SQL and API injection attempts to bypass RLS or tenant IDs return 403 or empty sets.
- **Definition of Done:**
  - [x] Full Playwright test report generated (`apps/web/e2e/module1-acceptance.spec.ts` 14/14, total suite 37/37 passing).
  - [x] Multi-tenant isolation verified under automated concurrency and role penetration attack vectors (`test_concurrency_and_rate_limits.py` 100 concurrent workers -> exactly 1 success).
  - [x] All 20 acceptance scenarios in Section 12 verified green via Pytest (`tests/acceptance/test_acceptance_scenarios_1_to_20.py` 20/20) and Playwright.
  - [x] Comprehensive Security Review and Log Scan verified (`tests/acceptance/test_security_review_log_scan.py`).
  - [x] Module 1 Acceptance Report generated (`docs/modules/module1-acceptance-report.md`) and operational runbooks committed (`docs/runbooks/`).

---

## 3. Spec Ambiguities and Decisions

### 3.1 License Key Storage vs "Resend Activation"

- **The Issue:** The spec requires that the 16-digit license key is stored only as a keyed HMAC verifier ("must not be retrievable later from the database"), yet also requires an activation email containing the raw key and a `POST /api/v1/super-admin/laboratories/{id}/resend-activation` endpoint. If the key is one-way hashed and never stored, a true "resend" of the original raw key is mathematically impossible without storing the raw key or a reversible ciphertext.
- **Analyzed Options:**
  1. _Option A (Reversible encryption like AES-GCM):_ Store encrypted key in DB.
     _Why rejected:_ Direct violation of spec section 4.1 ("Store a keyed HMAC or equivalent secure verifier, not plaintext", "must not be retrievable later from the database"). If the database is compromised, all unredeemed keys are exposed.
  2. _Option B (Ephemeral Redis cache):_ Cache raw key in Redis for 24 hours.
     _Why rejected:_ Fails if resend is requested after 24 hours; introduces cache leakage vulnerability.
  3. _Option C (Revoke & Re-issue Pattern - Recommended Staff Decision):_ When Super Admin requests `resend-activation`, the system checks that the current license is still in `GENERATED` or `SENT` status (not `REDEEMED`). The previous key is atomically transitioned to `REVOKED` (superseded), and an entirely **new** 16-digit cryptographic key is generated, HMAC-hashed, bound to the laboratory, saved, and dispatched in a fresh activation email.
- **Recommended Decision:** **Adopt Option C**. This preserves strict zero-knowledge verifier storage in the database while giving Super Admin and the customer the exact business capability needed (sending a valid activation key). If a license is already `REDEEMED`, the endpoint returns HTTP 400 Bad Request.

---

### 3.2 HMAC Secret ("Pepper") Location and Rotation

- **The Issue:** The spec specifies a "keyed HMAC", but does not define where the secret key ("pepper") resides, how it is provisioned, or how rotation works without invalidating unredeemed keys.
- **Recommended Decision:**
  - **Storage:** The pepper is stored strictly in the application runtime environment as `LICENSE_KEY_PEPPER` (minimum 32-byte cryptographically random hex string), provisioned via environment secrets (or AWS Secrets Manager / HashiCorp Vault in production). It is never committed to Git or stored in the database.
  - **Rotation Architecture:** The system implements a versioned pepper configuration (`PEPPER_PRIMARY_VERSION=v2`, `PEPPER_KEYS={"v1": "...", "v2": "..."}`). When a key is issued, its verifier record stores the pepper version (`pepper_version: "v2"`). When rotating secrets:
    1. A new primary pepper (`v3`) is added to the application environment alongside previous active peppers.
    2. Newly issued keys use `v3`.
    3. Incoming activation requests check against the specific `pepper_version` indicated on the unredeemed license record.
    4. Once old licenses are redeemed or expired (typically 14–30 days), old pepper versions can be purged from the environment.

---

### 3.3 PostgreSQL RLS Tenant Context & Connection Pool Reset Procedures

- **The Issue:** In an async connection pool (e.g., SQLAlchemy with `asyncpg` / PgBouncer), setting a session variable (`SET app.current_tenant_id`) persists on that physical database connection unless explicitly cleared, risking cross-tenant data leakage if another request checks out the same connection.
- **Recommended Decision:**
  - **Transaction-Scoped `SET LOCAL`:** Tenant context must never be set using session-wide `SET`. It must always use:
    ```sql
    SET LOCAL app.current_tenant_id = :tenant_id;
    ```
    `SET LOCAL` automatically expires and clears itself when the surrounding transaction (`COMMIT` or `ROLLBACK`) concludes.
  - **Pool Event Listener:** Configure SQLAlchemy pool listeners as a secondary barrier:
    ```python
    @event.listens_for(engine.sync_engine, "checkin")
    def receive_checkin(dbapi_connection, connection_record):
        # Clears all session configurations and variables
        cursor = dbapi_connection.cursor()
        cursor.execute("DISCARD ALL;")
        cursor.close()
    ```
  - **Database Role Enforcement:** The application connects as `lims_app` which has `NOBYPASSRLS`. The RLS policy explicitly evaluates `NULLIF(current_setting('app.current_tenant_id', true), '')::uuid`. If the setting is unset or empty string, the policy defaults to deny-all.

---

### 3.4 Subscription Clock Starting Rule (Activation vs Creation)

- **The Issue:** Spec section 3.3 states: _"The subscription period should start on the successful license activation date, rather than when Super Admin creates the laboratory. This avoids consuming the customer's subscription period while they are completing onboarding."_
- **Recommended Decision:**
  - When Super Admin creates the laboratory, the subscription record is created with:
    - `status`: `PENDING_ACTIVATION`
    - `purchased_duration_days`: e.g. 30, 90, 180, 365, 730
    - `start_date`: `NULL`
    - `end_date`: `NULL`
  - An `activation_deadline` is set on the `license_keys` record (default: 14 days from creation, configurable).
  - At the exact moment of successful license redemption (`POST /api/v1/lab/activation/complete`):
    - `subscriptions.start_date` = `clock.utcnow()`
    - `subscriptions.end_date` = `clock.utcnow() + interval(purchased_duration_days)`
    - `subscriptions.status` = `ACTIVE`
    - `laboratories.status` = `ACTIVE`
  - If the `activation_deadline` passes before redemption occurs, the license status transitions to `EXPIRED` and cannot be activated without Super Admin extension.

---

### 3.5 Dual-State Gatekeeper (Subscription & Laboratory States)

- **The Issue:** A laboratory can be `SUSPENDED` by Super Admin even while its subscription is `ACTIVE`. Conversely, a laboratory profile may be `ACTIVE` while its subscription is `EXPIRED`. Both states must be checked on **every single request**, even when the user possesses a valid, unexpired JWT access token.
- **Recommended Decision:**
  - **State Matrix:**
    | Laboratory Status | Subscription Status | API Authorization Result |
    | :---------------- | :------------------ | :------------------------------------------------------------------------------------------------------------------- |
    | `ACTIVE` | `ACTIVE` | **ALLOW** (HTTP 200) |
    | `SUSPENDED` | `ACTIVE` | **DENY** -> HTTP 403 `{"code": "LABORATORY_SUSPENDED", "message": "Laboratory access suspended by platform admin."}` |
    | `ACTIVE` | `EXPIRED` | **DENY** -> HTTP 403 `{"code": "SUBSCRIPTION_EXPIRED", "message": "Laboratory subscription has expired."}` |
    | `SUSPENDED` | `EXPIRED` | **DENY** -> HTTP 403 `{"code": "LABORATORY_SUSPENDED"}` |
  - **Performance Optimization (Redis Tenant State Cache):** To avoid hitting PostgreSQL on every microsecond API request, tenant states are cached in Redis under `tenant:state:{tenant_id}` with a short TTL (60 seconds) containing `{"lab_status": "ACTIVE", "sub_status": "ACTIVE", "expires_at": "..."}`.
  - **Immediate Invalidation:** Any administrative action (Super Admin suspension, reactivation, renewal) or automated expiry event immediately purges/overwrites the Redis key, ensuring immediate revocation within 0 milliseconds across all active user sessions.

---

### 3.6 Email Uniqueness Rules for Initial Activation Identity

- **The Issue:** Spec section 3.2 states: _"The registered administrator email must be unique for the initial activation identity. The same email cannot be used to redeem another laboratory's activation key."_
- **Recommended Decision:**
  - Normalize emails on write: `email.strip().lower()`.
  - Database constraint: `users.email` has a global unique constraint. An email can only ever belong to one user in the entire platform.
  - `license_keys.registered_email` has a partial unique index for unredeemed keys (`WHERE status IN ('GENERATED', 'SENT')`).
  - This ensures that a single email cannot be simultaneously registered as the primary administrator of two laboratories, preventing tenant ambiguity and privilege confusion during login.

---

### 3.7 Brute-Force Rate Limiting for 16-Digit Numeric Key

- **The Issue:** A 16-digit numeric key provides $10^{16} \approx 2^{53.15}$ bits of entropy. Without aggressive rate limiting, a distributed botnet could attempt dictionary searches against the activation endpoint.
- **Recommended Decision:**
  1. **Strict Multi-Tier Rate Limiting via Redis:**
     - _Per-IP Limit:_ Max 5 attempts per 15 minutes. Exceeding triggers HTTP 429 with `Retry-After`.
     - _Per-Email Limit:_ Max 3 failed attempts per registered email per 15 minutes.
     - _License Lockout:_ After 10 cumulative failed validation attempts against a specific license key ID, the license status is automatically updated to `REVOKED` (Security Lockout), requiring Super Admin intervention to re-issue.
  2. **Mandatory Dual-Tuple Lookup:** The endpoint `/api/v1/lab/activation/validate` requires _both_ `registered_email` and `license_key`. The query filters by `registered_email` first; the key is never searched in isolation.
  3. **Timing-Safe Constant Time Checks:** Use `hmac.compare_digest`. If the email does not exist, execute a dummy HMAC hash and comparison to maintain identical response latency and eliminate timing oracle attacks.
  4. **Generic Error Responses:** Response on failure is always: `"Invalid activation credentials or license expired"`, preventing account enumeration.

---

### 3.8 Super Admin Initial Bootstrapping

- **The Issue:** Super Admin requires mandatory MFA, but how is the very first Super Admin account created without getting locked out?
- **Recommended Decision:**
  - Provide a secure CLI command: `uv run python -m app.cli seed-super-admin --email admin@imperiumofficial.in`.
  - The CLI generates a high-entropy initial temporary password and prints an ASCII TOTP QR code directly in the terminal for Google Authenticator / 1Password enrollment.
  - The initial admin logs in using that password and TOTP code, then is forced to set a new password on first login.

---

## 4. Risk Register (Top 10 Risks & Mitigations)

| #       | Risk Description                                                                                                                                                    | Severity | Probability |    Impact    | Mitigation Strategy                                                                                                                                                                        |
| :------ | :------------------------------------------------------------------------------------------------------------------------------------------------------------------ | :------: | :---------: | :----------: | :----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **R1**  | **Cross-Tenant Data Leakage via DB Connection Pool**<br>Connection checked back into pool retains `app.current_tenant_id` and is reused by another tenant request.  | Critical |     Med     | Catastrophic | Use `SET LOCAL` strictly within transactions; attach SQLAlchemy `checkin` listener executing `DISCARD ALL;`; enforce `NOBYPASSRLS` on application role.                                    |
| **R2**  | **Activation Key Brute-Force & Enumeration**<br>Attackers script guesses against the 16-digit activation key space.                                                 |   High   |     Med     |     High     | Bound activation to email; Redis multi-tier rate limiting (5 per IP / 3 per email); constant-time comparison; auto-revoke key after 10 failed attempts.                                    |
| **R3**  | **Stale JWT Access After Suspension or Expiry**<br>User with 15-minute access token continues performing operations after Super Admin suspends the lab.             |   High   |    High     |     High     | Dual-State Gatekeeper checks Redis tenant cache on every request; administrative suspension immediately evicts cache key, blocking requests instantly.                                     |
| **R4**  | **Race Condition on Concurrent Key Redemption**<br>Two simultaneous requests submit the same activation key, creating duplicate admin accounts or corrupted states. |   High   |     Low     |     High     | Enforce database-level row locking (`SELECT ... FOR UPDATE`) or Redis distributed lock on `license:{key_hash}` during redemption; unique constraint on `license_keys.redeemed_by_user_id`. |
| **R5**  | **Sensitive Credentials & Keys Leaked into Application Logs**<br>License keys, OTPs, passwords, or JWTs logged via standard log statements.                         |   High   |     Med     |     High     | Centralized JSON logging middleware with strict recursive regex redaction filter for keys matching `password`, `key`, `otp`, `token`, `secret`, `authorization`.                           |
| **R6**  | **Malicious File Upload & MIME Spoofing**<br>Attacker uploads executable or script disguised as `.pdf` report or lab attachment.                                    |   High   |     Med     |     High     | Validate magic bytes using `python-magic` on backend before storage; store in private S3 buckets only; serve exclusively via presigned URLs with `Content-Disposition: attachment`.        |
| **R7**  | **Celery Task Duplication & Notification Flooding**<br>Network retry causes duplicate activation emails or renewal notices sent to customers.                       |   Med    |     Med     |     Med      | Idempotency keys stored in Redis for all email dispatch tasks; check task deduplication key before dispatching SMTP call.                                                                  |
| **R8**  | **Privilege Escalation Between Lab Admin and Super Admin**<br>A Lab Admin tampers with JWT role claim or calls `/api/v1/super-admin/*` endpoints.                   | Critical |     Low     | Catastrophic | Separate JWT signing keys or explicit issuer/audience validation; Super Admin endpoints strictly enforce `role == "super_admin"` verified against `platform_admins` DB table.              |
| **R9**  | **Timezone Drift in Subscription Expiry Calculations**<br>Server time differences result in premature or delayed subscription termination.                          |   Med    |     Low     |     Med      | Enforce explicit UTC timezone (`datetime.now(timezone.utc)`) across all backend models, database columns (`TIMESTAMPTZ`), and Celery tasks; never rely on naive datetimes.                 |
| **R10** | **Database Connection Pool Exhaustion under Heavy Load**<br>Long-running queries or leaky sessions exhaust available connections, bringing down the API.            |   High   |     Med     |     High     | Configure connection timeouts (`connect_timeout=5`, `pool_recycle=1800`, `pool_pre_ping=True`); strict query timeouts (max 5s per query); offload heavy reports to Celery.                 |

---

## 5. Test Matrix: Module 1 Acceptance Scenarios (Spec Section 12)

The following matrix maps all 20 acceptance scenarios from spec section 12 to the implementation level and automated test suite:

|   #    | Spec Acceptance Scenario            | Expected Outcome                                                                         |             Level ID             | Automated Test Suite & Test Name                                                                                                                                   |
| :----: | :---------------------------------- | :--------------------------------------------------------------------------------------- | :------------------------------: | :----------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **1**  | **Super Admin logs in**             | Dashboard opens; valid session established with mandatory MFA verification.              |       **L1.3** / **L1.12**       | `apps/api/tests/api/test_super_admin_auth.py::test_super_admin_login_with_mfa`<br>`tests/e2e/super_admin.spec.ts::test_super_admin_dashboard_navigation`           |
| **2**  | **Create new laboratory**           | Laboratory, tenant, pending subscription, and license records created atomically.        |             **L1.4**             | `apps/api/tests/api/test_laboratories.py::test_create_laboratory_success`                                                                                          |
| **3**  | **Generate license**                | Unique 16-digit numeric key generated, hashed via HMAC, bound to lab & email.            |       **L1.2** / **L1.4**        | `apps/api/tests/unit/test_license_crypto.py::test_license_key_generation_entropy`<br>`apps/api/tests/api/test_license_management.py::test_license_key_hash_stored` |
| **4**  | **Activation email**                | Email dispatched via background Celery task to registered admin email.                   |             **L1.5**             | `apps/api/tests/integration/test_notification_worker.py::test_activation_email_dispatched_to_mailpit`                                                              |
| **5**  | **Correct email and key**           | Validation succeeds; issues temporary activation session ticket.                         |             **L1.6**             | `apps/api/tests/api/test_activation_flow.py::test_activation_scenario_5_correct_email_and_key`                                                                     |
| **6**  | **Incorrect email**                 | Activation rejected with generic error message; attempt logged.                          |             **L1.6**             | `apps/api/tests/api/test_activation_flow.py::test_activation_scenario_6_wrong_email_rejected`                                                                      |
| **7**  | **Incorrect license**               | Activation rejected with generic error message; attempt logged.                          |             **L1.6**             | `apps/api/tests/api/test_activation_flow.py::test_activation_scenario_7_wrong_key_rejected`                                                                        |
| **8**  | **Reuse redeemed license**          | Permanently rejected with HTTP 400; cannot reactivate.                                   |             **L1.6**             | `apps/api/tests/api/test_activation_flow.py::test_activation_scenario_8_reused_redeemed_license_permanently_rejected`                                              |
| **9**  | **Two simultaneous redemptions**    | Concurrency control ensures exactly one succeeds and one fails.                          |             **L1.6**             | `apps/api/tests/api/test_activation_flow.py::test_activation_scenario_9_concurrent_redemptions`                                                                    |
| **10** | **Activation key expired**          | Activation rejected if `now() > activation_deadline`.                                    |             **L1.6**             | `apps/api/tests/api/test_activation_flow.py::test_activation_scenario_10_expired_activation_key_rejected`                                                          |
| **11** | **Activation completed**            | Lab Admin user account created, password hashed with Argon2id, tenant activated.         |             **L1.6**             | `apps/api/tests/api/test_activation_flow.py::test_activation_scenario_11_full_activation_flow`                                                                     |
| **12** | **Normal login**                    | Lab Admin logs in with email + password; no license key requested.                       |             **L1.9**             | `apps/api/tests/api/test_lab_auth.py::test_lab_admin_normal_login_success`                                                                                         |
| **13** | **Subscription expires**            | Laboratory access blocked immediately; returns HTTP 403 `SUBSCRIPTION_EXPIRED`.          |       **L1.9** / **L1.10**       | `apps/api/tests/api/test_gatekeeper.py::test_expired_subscription_blocks_operational_api`                                                                          |
| **14** | **Payment recorded**                | Payment transaction stored in `subscription_transactions` ledger; balance updated.       |            **L1.11**             | `apps/api/tests/api/test_payments.py::test_record_payment_transaction`                                                                                             |
| **15** | **Subscription renewed**            | Same tenant reactivated; expiry extended from previous date; data preserved.             |      **L1.10** / **L1.11**       | `apps/api/tests/api/test_subscription_renewal.py::test_renew_subscription_extends_dates`                                                                           |
| **16** | **Manual suspension**               | Access blocked immediately across all sessions; returns HTTP 403 `LABORATORY_SUSPENDED`. |            **L1.10**             | `apps/api/tests/api/test_suspension.py::test_manual_suspension_blocks_api_immediately`                                                                             |
| **17** | **Manual reactivation**             | Access restored if subscription is valid; cache updated.                                 |            **L1.10**             | `apps/api/tests/api/test_suspension.py::test_manual_reactivation_restores_api_access`                                                                              |
| **18** | **Lab attempts Super Admin access** | Access denied with HTTP 403 Forbidden; audit event logged.                               |       **L1.3** / **L1.9**        | `apps/api/tests/security/test_role_rbac.py::test_lab_token_denied_on_super_admin_routes`                                                                           |
| **19** | **Lab A attempts Lab B data**       | PostgreSQL RLS denies cross-tenant access; returns 0 rows / 404 Not Found.               |       **L0.4** / **L1.14**       | `apps/api/tests/security/test_tenant_isolation_rls.py::test_cross_tenant_data_leakage_blocked`                                                                     |
| **20** | **Audit history**                   | All administrative, activation, and status change actions traceable in `audit_logs`.     | **L1.4** / **L1.10** / **L1.11** | `apps/api/tests/api/test_audit_trail.py::test_critical_actions_generate_audit_log`                                                                                 |

---

## 6. Execution Discipline & Project Rules

1. **One Level per Sprint:** Every level (L0.1 – L1.14) is implemented on its own dedicated Git branch: `feature/L<level>-<short-name>`.
2. **Automated Verification:** No level is marked complete until all specified tests run and pass cleanly.
3. **Strict Boundaries:** No business logic outside Modules 0 and 1 (such as sample tracking, testing workflows, instruments, or test reports) will be written.
4. **Security by Default:** Zero hardcoded credentials, strict input validation via Pydantic/Zod, parameterized SQL queries via SQLAlchemy, and continuous redaction of sensitive credentials.
