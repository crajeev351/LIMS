# Imperium LIMS — Local Infrastructure & Development Guide

This guide describes how to start, configure, manage, and troubleshoot the containerized infrastructure backing services for Imperium LIMS.

---

## 1. Backing Services & Port Mapping

All services in local development bind strictly to `127.0.0.1` (localhost) to avoid exposing unauthenticated services across local area networks.

| Service              | Container Name  | Host Port Binding | Purpose                            | Default Credentials (.env)                                                            |
| :------------------- | :-------------- | :---------------- | :--------------------------------- | :------------------------------------------------------------------------------------ |
| **PostgreSQL 16**    | `lims_postgres` | `127.0.0.1:5432`  | Primary relational database        | User: `postgres`<br>Password: `local_dev_admin_password_placeholder`<br>DB: `lims_db` |
| **Redis 7**          | `lims_redis`    | `127.0.0.1:6379`  | Cache, rate limiter, Celery broker | No auth in local dev                                                                  |
| **MinIO (S3 API)**   | `lims_minio`    | `127.0.0.1:9000`  | Private object & report storage    | Access Key: `minioadmin`<br>Secret Key: `minioadmin`                                  |
| **MinIO Console**    | `lims_minio`    | `127.0.0.1:9001`  | MinIO web management UI            | Access Key: `minioadmin`<br>Secret Key: `minioadmin`                                  |
| **Mailpit (SMTP)**   | `lims_mailpit`  | `127.0.0.1:1025`  | Local outbound email capture       | No auth                                                                               |
| **Mailpit (Web UI)** | `lims_mailpit`  | `127.0.0.1:8025`  | Inspect sent activation emails     | No auth                                                                               |

> [!IMPORTANT] > **Production Isolation Rule:**
> In `docker-compose.prod.yml`, the `ports` mapping for PostgreSQL and Redis is completely omitted. On production servers, databases are strictly accessible inside the internal `lims_backend_net` network and never exposed to the public Internet.

---

## 2. Configuration & Credentials

All configuration is controlled via environment variables loaded from the `.env` file at the repository root.

To set up your local environment:

```bash
cp .env.example .env
```

Key environment variables:

- `POSTGRES_HOST=localhost`
- `POSTGRES_PORT=5432`
- `POSTGRES_DB=lims_db`
- `POSTGRES_USER=lims_app`
- `POSTGRES_PASSWORD=local_dev_postgres_password_placeholder`
- `REDIS_URL=redis://localhost:6379/0`
- `S3_ENDPOINT_URL=http://localhost:9000`
- `S3_ACCESS_KEY_ID=minioadmin`
- `S3_SECRET_ACCESS_KEY=minioadmin`
- `SMTP_HOST=localhost`
- `SMTP_PORT=1025`

---

## 3. Operations & Management Scripts

Automated scripts are available under `infrastructure/scripts/` for both Bash and PowerShell environments.

### 3.1 Start Services

Brings up all containers in the background and waits until all health checks report `healthy`:

```bash
# Bash / Linux / macOS:
./infrastructure/scripts/up.sh

# PowerShell / Windows:
.\infrastructure\scripts\up.ps1
```

### 3.2 Stop Services

Stops all running containers while preserving persistent volumes:

```bash
# Bash:
./infrastructure/scripts/down.sh

# PowerShell:
.\infrastructure\scripts\down.ps1
```

### 3.3 Health Status Check

Polls container health checks with a 60-second timeout:

```bash
# Bash:
./infrastructure/scripts/wait-for-healthy.sh

# PowerShell:
.\infrastructure\scripts\wait-for-healthy.ps1
```

### 3.4 Full Development Environment Reset

**DESTRUCTIVE:** Prompts for confirmation, stops containers, purges all persistent data volumes, and restarts clean containers:

```bash
# Bash:
./infrastructure/scripts/reset-dev.sh

# PowerShell:
.\infrastructure\scripts\reset-dev.ps1
```

---

## 4. Volume Persistence & Initialization

Named persistent Docker volumes ensure data is retained across restarts:

- `lims_postgres_data`: Retains PostgreSQL tables, schemas, and RLS policies.
- `lims_redis_data`: Retains Redis dump snapshots (configured with `--save 60 1`).
- `lims_minio_data`: Retains uploaded test documents and generated reports.

### Automated Initialization Hooks:

1. **PostgreSQL (`01-init-extensions.sql`):**
   Automatically mounts into `/docker-entrypoint-initdb.d/` on first volume creation to install `uuid-ossp` and `pgcrypto`, and creates the `lims_app` role with `NOBYPASSRLS`.
2. **MinIO (`create-buckets.sh`):**
   The `lims_minio_init` container automatically executes `mc mb` to create the private `lims-documents` bucket and sets anonymous access to `none`.

---

## 5. Troubleshooting

### Port Conflicts (e.g. Port 5432 or 6379 already in use)

If you have a local instance of PostgreSQL or Redis already running on your machine:

1. Open `.env`.
2. Change the host port mappings (e.g. `POSTGRES_PORT=5433`, `REDIS_PORT=6380`).
3. Update `DATABASE_URL` and `REDIS_URL` to match the new ports.
4. Restart with `./infrastructure/scripts/up.sh`.

### Docker Daemon Not Running

If you receive `failed to connect to the docker API at npipe://...`:

- Ensure **Docker Desktop** is running.
- On Windows, ensure WSL2 is running (`wsl --status`).

### Resetting Corrupted State

If database migrations or MinIO configurations get into an inconsistent state during development:

```bash
./infrastructure/scripts/reset-dev.sh
```

Confirm with `y` to wipe volumes and restart fresh.
