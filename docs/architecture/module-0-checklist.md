# Module 0 Verification & Acceptance Checklist

This document provides the definitive verification checklist for **Module 0: Platform Foundation & Architecture Baseline** of the Imperium LIMS platform.

---

## 1. Single Command Sequence for Clean Verification

On a fresh Linux or Windows machine with Docker and Git installed:

### Linux / macOS:

```bash
# 1. Clone repository and initialize environment files
git clone <repo-url> lims-platform && cd lims-platform
cp .env.example .env

# 2. Boot all core infrastructure containers
./infrastructure/scripts/up.sh

# 3. Wait for all services to become healthy
./infrastructure/scripts/wait-for-healthy.sh

# 4. Apply database migrations using dedicated migrator role
./infrastructure/scripts/migrate.sh

# 5. Run backend test suite
cd apps/api && uv run pytest tests/ -v && cd ../..

# 6. Run frontend & mobile typecheck, lint, and unit test suites
pnpm install --frozen-lockfile
pnpm build
pnpm test
pnpm typecheck
pnpm lint
```

### Windows (PowerShell):

```powershell
# 1. Clone repository and initialize environment files
git clone <repo-url> lims-platform; cd lims-platform
Copy-Item .env.example .env

# 2. Boot all core infrastructure containers
.\infrastructure\scripts\up.ps1

# 3. Wait for all services to become healthy
.\infrastructure\scripts\wait-for-healthy.ps1

# 4. Apply database migrations
.\infrastructure\scripts\migrate.ps1

# 5. Run backend test suite
cd apps\api; uv run pytest tests\ -v; cd ..\..

# 6. Run frontend & mobile suites
pnpm install --frozen-lockfile
pnpm build
pnpm test
pnpm typecheck
pnpm lint
```

---

## 2. Module 0 Completion Matrix (L0.1 – L0.10)

| Level     | Component / Capability              | Acceptance Criteria                                                                                                                                         | Status        |
| :-------- | :---------------------------------- | :---------------------------------------------------------------------------------------------------------------------------------------------------------- | :------------ |
| **L0.1**  | Repository Skeleton & Governance    | Monorepo layout (`apps/`, `packages/`, `infrastructure/`, `docs/`), pnpm workspaces, strict TypeScript, EditorConfig, Prettier, pre-commit hooks.           | **COMPLETED** |
| **L0.2**  | Docker Compose Dev Environment      | PostgreSQL 16, Redis 7, MinIO S3, Mailpit, non-root users, healthchecks, resource limits, automated init scripts.                                           | **COMPLETED** |
| **L0.3**  | PostgreSQL Dual-Role & RLS Prep     | Dual-role security (`lims_app` DML vs `lims_migrator` DDL), UUIDv7 primary keys, tenant session scoping, automated AES-256-CBC backup/restore drills.       | **COMPLETED** |
| **L0.4**  | FastAPI Modular Monolith Baseline   | Lifespan management, structured JSON logging with correlation IDs, Pydantic v2 settings, standard error envelopes, `/health/live` & `/health/ready` probes. | **COMPLETED** |
| **L0.5**  | Redis Partitioning & Celery Queues  | Logical DB separation (0: cache, 1: broker, 2: backend, 3: rate limiter, 4: state), 6 hardened Celery queues, sliding window rate limiter, beat heartbeats. | **COMPLETED** |
| **L0.6**  | Multi-Environment & Secret Handling | `.env.example`, `.env.development`, `.env.staging`, `.env.production`, rotation support for JWT keys (`kid`) and HMAC pepper, startup production rejection. | **COMPLETED** |
| **L0.7**  | Next.js 14 Web Baseline             | App Router, Tailwind CSS, TanStack Query, typed `@lims/api-client`, global error boundary, Playwright smoke test, non-root multi-stage Dockerfile.          | **COMPLETED** |
| **L0.8**  | React Native Expo Mobile Baseline   | Expo SDK 51, Expo Router, hardware SecureStore for tokens, offline connectivity detection & banner, redacting logger, zero business screens.                | **COMPLETED** |
| **L0.9**  | S3-Compatible Tenant Storage        | Boto3 service, private buckets, presigned expiring URLs, magic byte MIME verification, random UUID tenant keys (`tenants/<tenant_id>/...`), ClamAV hook.    | **COMPLETED** |
| **L0.10** | CI/CD & Module 0 Acceptance         | GitHub Actions (Backend, Frontend, Mobile, Docker Build, Security/Audit), Nginx TLS 1.2+ reverse proxy, Sentry error telemetry, Spec 0.13 mapping.          | **COMPLETED** |
