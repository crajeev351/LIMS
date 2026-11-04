# Runbook: Secret and Cryptographic Key Rotation

## Purpose

Establishes standardized, zero-downtime procedures for rotating cryptographic keys, database passwords, JWT signing keys, and external service credentials per Spec Sections 0.13, 10, and Security Baseline.

## Scope of Credentials

- **JWT Signing Secret (`JWT_SECRET_KEY`)**: Key for issuing and verifying HMAC-SHA256 tokens.
- **Database Master Password (`DATABASE_PASSWORD`)**: PostgreSQL master credential.
- **Redis Auth Token (`REDIS_PASSWORD`)**: Redis caching and session store.
- **TOTP / MFA Master Seed**: Platform-wide OTP HMAC seeds.

## Step-by-Step Procedure

### 1. JWT Secret Zero-Downtime Rotation

1. Update `apps/api/.env` or vault secret store to support dual-key verification:
   - `JWT_SECRET_KEY`: New cryptographically random 256-bit secret.
   - `JWT_SECRET_KEY_FALLBACK`: Previous secret (allows active valid sessions to authenticate without sudden logout for up to token lifespan: 15 minutes).
2. Deploy backend service restart.
3. Once all tokens issued under the old secret exceed maximum lifetime (15 minutes access, 7 days refresh), remove `JWT_SECRET_KEY_FALLBACK`.

### 2. Database Password Rotation

1. Connect to PostgreSQL using administrative DBA role.
2. Alter user password:
   ```sql
   ALTER USER lims_app WITH PASSWORD '<NEW_STRONG_PASSWORD_64_CHAR>';
   ```
3. Update connection string in `.env` / Kubernetes Secret / Vault:
   ```env
   DATABASE_URL=postgresql+asyncpg://lims_app:<NEW_STRONG_PASSWORD_64_CHAR>@postgres:5432/lims
   ```
4. Perform rolling restart of API and Celery workers.
5. Verify health check endpoint: `GET /health` returns HTTP 200 with database check `healthy`.

### 3. Redis Password Rotation

1. Configure Redis with dual authentication:
   ```bash
   CONFIG SET requirepass "<NEW_REDIS_PASSWORD>"
   ```
2. Update `REDIS_URL` across API and Celery beat configurations.
3. Restart services and verify cache retrieval and Celery scheduled task heartbeats.

## Post-Rotation Checklist

- [ ] Health check `GET /health` passes.
- [ ] Test Super Admin login with MFA passes.
- [ ] Celery beat schedule continues processing without authentication failures.
- [ ] Redaction filters in logs confirmed active.
