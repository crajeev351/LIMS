# Imperium LIMS — Architectural Overview

This document provides a comprehensive architectural description of the **Imperium Laboratory Information Management System (LIMS)** SaaS platform foundation developed in Module 0.

---

## 1. Architectural Philosophy: The Modular Monolith

Imperium LIMS is engineered as a **Hardened Modular Monolith**. It balances architectural cohesion, high developer velocity, and unified data consistency with strict logical and domain isolation across enterprise boundaries.

```mermaid
flowchart TD
    subgraph Clients ["Client Applications"]
        Web["Next.js 14 Web App (App Router)<br/>apps/web (Port 3000)"]
        Mobile["React Native Expo Mobile App<br/>apps/mobile"]
    end

    subgraph Ingress ["Edge & Security Ingress"]
        Nginx["Nginx Reverse Proxy<br/>TLS 1.2+ / HTTP/2<br/>Non-Root (Port 80/443)"]
    end

    subgraph Application ["Core Application Layer"]
        API["FastAPI Modular Monolith<br/>apps/api (Port 8000)<br/>Non-Root (UID 10001)"]
        Worker["Celery Worker<br/>6 Hardened Queues<br/>Non-Root (UID 10001)"]
        Beat["Celery Beat Scheduler<br/>Periodic Heartbeats<br/>Non-Root (UID 10001)"]
    end

    subgraph Data ["Data & Storage Tier (Internal Network)"]
        Postgres[("PostgreSQL 16<br/>Dual-Role Security<br/>RLS Multi-Tenancy")]
        Redis[("Redis 7<br/>Logical DB Isolation<br/>Password Protected")]
        S3[("S3 Storage / MinIO<br/>Private Buckets Only<br/>Pre-signed URLs")]
    end

    Clients -->|HTTPS / WSS| Nginx
    Nginx -->|Proxy /| Web
    Nginx -->|Proxy /api/ & /health/| API
    API -->|Async Tasks| Redis
    API -->|Query / Mutate| Postgres
    API -->|Presigned Access| S3
    Worker -->|Task Consume| Redis
    Worker -->|Execute Jobs| Postgres
    Beat -->|Schedule Tasks| Redis
```

---

## 2. Infrastructure Topology & Network Isolation

Security and compliance (HIPAA / ISO 27001) require zero external reachability for persistent state engines. The platform maintains two isolated Docker networks:

1. **`lims_frontend_net` (Bridge Network)**:
   - Hosts public-facing entry points and presentation services: `nginx`, `web`, and `api`.
   - Accessible only through published HTTP/HTTPS ports (80/443) managed by Nginx.
2. **`lims_backend_net` (Internal Network: `internal: true`)**:
   - Strictly isolated with **no external routing** and **zero exposed host ports**.
   - Contains `postgres`, `redis`, `api`, `celery_worker`, and `celery_beat`.
   - PostgreSQL and Redis cannot be contacted or queried from outside Docker.

---

## 3. Data Tier Architecture

### PostgreSQL 16 & Least Privilege Roles

Database access adheres to least privilege:

- **`lims_migrator`**: Owns database objects, tables, schemas, and sequences. Granted exclusive DDL rights to execute Alembic schema migrations. Has no application connection privileges.
- **`lims_app`**: Granted strictly DML operations (`SELECT`, `INSERT`, `UPDATE`, `DELETE`) on application tables. Cannot execute `DROP TABLE`, `ALTER TABLE`, or `CREATE TABLE`.
- **Multi-Tenancy & Row-Level Security (RLS)**:
  - Every tenant-scoped table features a non-nullable `tenant_id: UUID` column.
  - Transactions initialize tenant context via `SET LOCAL app.current_tenant_id = '<tenant_id>'`.
  - Database views and RLS policies ensure cross-tenant queries are blocked at the engine level.

### Redis 7 Partitioning

Redis serves caching, task queues, and rate limiting with logical database separation:

- `DB 0`: Shared Application Cache & Session State.
- `DB 1`: Celery Task Broker.
- `DB 2`: Celery Task Result Backend.
- `DB 3`: Distributed Rate Limiter (sliding-window log algorithm).
- `DB 4`: Temporary Ephemeral State & Idempotency Locks.

---

## 4. Asynchronous Task Worker (Celery)

The task worker runs Celery 5.4+ with Redis as the broker:

- **6 Dedicated Queues**:
  1. `default`: Standard asynchronous application jobs.
  2. `reports`: Resource-intensive PDF generation and analytics exports.
  3. `notifications`: Email (SMTP) and SMS/WhatsApp communications.
  4. `billing`: Subscription invoicing, usage metering, and Stripe webhooks.
  5. `ai`: LLM document parsing and clinical note generation.
  6. `scheduled`: Celery Beat periodic triggers and cron routines.
- **Resilience Policy**:
  - `acks_late = True`: Tasks acknowledged only after successful completion.
  - Exponential backoff with full randomized jitter to prevent thundering herds.
  - Soft (`time_limit=300s`) and hard (`time_limit=360s`) task deadlines.
  - Structured JSON task logging with correlated `correlation_id`.
  - Idempotency helper ensuring duplicate task triggers cannot execute multiple times.

---

## 5. Storage Service (S3-Compatible)

Tenant file storage utilizes `boto3` communicating with MinIO (local dev) or AWS S3 / Cloudflare R2 (production):

- **Private Buckets**: All buckets created with private ACLs; public bucket policies are blocked.
- **Presigned URLs**: Direct public object access is prohibited; clients interact solely with time-limited pre-signed GET/PUT URLs (default 15 minutes).
- **Tenant Isolation**: Object keys strictly adhere to `tenants/{tenant_id}/{module}/{random_uuid}.{ext}`. User-supplied filenames are never used in storage keys.
- **Magic Byte Verification**: File payloads undergo inspection of initial magic bytes (using `libmagic`) to confirm MIME types; client-supplied MIME headers and file extensions are ignored.
- **Malware Scanning Hook**: Upload pipeline features a pluggable anti-malware interface with a test stub and ClamAV integration for untrusted file scanning.

---

## 6. Client Applications

### Web Application (`apps/web`)

- **Next.js 14 (App Router)** with TypeScript strict mode, Tailwind CSS, and Lucide React.
- **TanStack Query** for client data caching and synchronisation.
- **Centralized API Client (`@lims/api-client`)**: Unified fetch wrapper with standard error envelopes, correlation ID header propagation, and automatic 401 handling.
- **Enterprise Design Tokens**: Clean slate/primary color system tailored for enterprise clinical workflows.
- **Zero Token in LocalStorage**: Authentication tokens are kept in secure HTTP-only cookies or memory.

### Mobile Application (`apps/mobile`)

- **React Native Expo (SDK 51)** with Expo Router file-based navigation.
- **Hardware-Backed Token Security**: Tokens stored strictly in iOS Keychain and Android Keystore via `expo-secure-store`. `AsyncStorage` token storage is banned.
- **Offline Resilience**: Network connectivity detection hook with visual offline banner.
- **Log Redaction**: Dedicated mobile logging utility that automatically scrubs sensitive credentials and authorization tokens.

---

## 7. Security & Telemetry Baseline

- **Authentication**: JWT access tokens (short-lived) with RS256/HS256 signing, versioned Key ID (`kid`) rotation, and refresh token rotation with family revocation.
- **Password Security**: Argon2id hashing with OWASP-recommended parameters (`time_cost=3`, `memory_cost=64MB`, `parallelism=4`).
- **Secret Redaction**: Pydantic `SecretStr` wrappers and a custom `RedactingFilter` in the Python logging hierarchy ensuring zero leaks in logs, error envelopes, and health checks.
- **Sentry Integration**: Exception capture in backend and frontend enabled only when `SENTRY_DSN` is present; configured with `send_default_pii=False` to respect patient privacy.
- **Container Hardening**: All runtime containers run as non-root users (`UID 10001` or `UID 101`).
