# Production Secret Management Architecture

This document outlines the security architecture, storage hierarchy, and operational policies for managing secrets in the Imperium LIMS production and staging environments.

---

## 1. Core Principles & Non-Negotiables

1. **Zero Secrets in Version Control**:
   - The `.gitignore` file strictly blocks `.env`, `*.pem`, `*.key`, `*.dump`, and `credentials.json`.
   - Continuous Integration runs automated secret scanning (`gitleaks` via pre-commit and GitHub Actions) on all commits and pull requests.
2. **Zero Secrets in Docker Images**:
   - Dockerfiles are multi-stage and execute build processes without injecting runtime environment variables.
   - Non-root users (`uid 10001:10001`) own application processes. Container images contain application binaries and dependencies only.
3. **Deny-by-Default In-Memory Redaction**:
   - All secret variables in FastAPI are typed as `pydantic.SecretStr`.
   - String representations (`str()`, `repr()`, `model_dump()`, `model_dump_json()`) automatically display `**********`.
   - Application structured JSON logging utilizes `RedactingFilter` to redact Authorization headers, tokens, passwords, and OTP values before writing to output streams.
4. **Environment Segregation**:
   - Staging and Production configurations must never share credentials.
   - The API runtime enforces startup verification that rejects default, short, or placeholder credentials in production.

---

## 2. Production Secret Injection Architecture

In production, raw `.env` files are not stored on application hosts. Secrets are managed dynamically through an encrypted secret store.

```
+-------------------------------------------------------------------------+
|                  Enterprise Secret Store (AWS / Vault)                  |
|  - Encrypted with AWS KMS Customer Master Key (CMK) / Vault Transit     |
|  - Fine-grained IAM Policies / AppRole Authentication                   |
|  - Automated Audit Trail (CloudTrail / Vault Audit Logs)                |
+------------------------------------+------------------------------------+
                                     |
                                     | Authenticated Retrieval (TLS 1.3)
                                     v
+------------------------------------+------------------------------------+
|               Orchestration Engine (ECS / Kubernetes)                   |
|                                                                         |
|  Option A: Docker Secrets / K8s Secret Mounts (/run/secrets/*)          |
|  Option B: Direct Memory Injection via Task Definition / Pod Spec       |
+------------------------------------+------------------------------------+
                                     |
                                     | In-Memory Environment Variables
                                     v
+------------------------------------+------------------------------------+
|                  FastAPI / Celery Container Runtime                     |
|                                                                         |
|  - Read by Pydantic Settings (BaseSettings)                             |
|  - Validated against production security invariants                     |
|  - Masked in memory and never logged to stdout                          |
+-------------------------------------------------------------------------+
```

### Supported Injection Mechanisms

### 1. Cloud-Native Managed Secret Store (Recommended)

- **AWS Secrets Manager / AWS Systems Manager Parameter Store**:
  - Secrets are retrieved at container start via container definition environment blocks:
    ```json
    "secrets": [
      {
        "name": "DATABASE_URL",
        "valueFrom": "arn:aws:secretsmanager:ap-south-1:123456789012:secret:lims/prod/db-url"
      },
      {
        "name": "JWT_SECRET_KEY",
        "valueFrom": "arn:aws:secretsmanager:ap-south-1:123456789012:secret:lims/prod/jwt-secret"
      }
    ]
    ```
  - The secret is loaded directly into container memory without touching disk or being written to disk files.

### 2. Docker Swarm / Compose Secrets (File Mounts)

- When running with Docker Compose in production mode (`docker-compose.prod.yml`):

  ```yaml
  secrets:
    db_password:
      external: true
    jwt_secret:
      external: true

  services:
    api:
      secrets:
        - db_password
        - jwt_secret
  ```

  - Secrets are mounted to in-memory ramfs at `/run/secrets/<secret_name>` (unreadable to other processes or host disk).

---

## 3. Secret Inventory & Sensitivity Matrix

| Configuration Variable                  | Classification | Rotation Cadence   | Storage Location        | Insecure Defaults Allowed?     |
| --------------------------------------- | -------------- | ------------------ | ----------------------- | ------------------------------ |
| `POSTGRES_APP_PASSWORD`                 | Restricted     | 90 days            | Secrets Manager         | No (Production blocks startup) |
| `POSTGRES_MIGRATOR_PASSWORD`            | Restricted     | 90 days            | Secrets Manager         | No (Production blocks startup) |
| `REDIS_PASSWORD`                        | Restricted     | 90 days            | Secrets Manager         | No (Production blocks startup) |
| `JWT_SECRET_KEY` / `JWT_KEYS`           | Critical       | 60-90 days         | Secrets Manager         | No (Min 32 chars enforced)     |
| `LICENSE_KEY_PEPPER` / `PEPPER_KEYRING` | Critical       | 180 days           | Secrets Manager         | No (Min 32 chars enforced)     |
| `S3_SECRET_ACCESS_KEY`                  | Restricted     | 90 days            | IAM / Secrets Manager   | No                             |
| `SMTP_PASSWORD`                         | Confidential   | 180 days           | Secrets Manager         | No                             |
| `WHATSAPP_ACCESS_TOKEN`                 | Confidential   | Meta Token Cadence | Secrets Manager         | No                             |
| `AI_API_KEY`                            | Confidential   | As needed          | Secrets Manager         | No                             |
| `SENTRY_DSN`                            | Internal       | As needed          | Environment / Parameter | No                             |

---

## 4. Production Startup Invariants Verification

When `ENVIRONMENT=production`, the application executes strict invariant checks in `Settings.validate_production_invariants()`:

1. **DEBUG Violation**: If `DEBUG=true`, startup terminates immediately with `ValueError`.
2. **Wildcard & Non-HTTPS CORS**: If `CORS_ORIGINS` contains `*`, non-HTTPS protocols (`http://`), or `localhost`/`127.0.0.1`, startup terminates immediately.
3. **Weak Placeholder Detection**: If any database password, redis password, JWT secret, pepper, or S3 key contains words like `placeholder`, `changeme`, `local_dev`, `admin123`, or `password123`, startup terminates immediately.
4. **Entropy & Length Checks**:
   - `JWT_SECRET_KEY` and all keys in `JWT_KEYS` must be $\ge 32$ characters.
   - `LICENSE_KEY_PEPPER` and all peppers in `PEPPER_KEYRING` must be $\ge 32$ characters.
   - Database and Redis passwords must be $\ge 12$ characters.
5. **Topology Isolation**:
   - `POSTGRES_HOST` and `REDIS_HOST` cannot be `localhost` or `127.0.0.1`.
   - `S3_USE_SSL` must be `true`.

---

## 5. Audit Logging and Compliance

- **Access Tracking**: Secret reads in AWS Secrets Manager or Vault generate CloudTrail / audit entries recording timestamp, source IP, and IAM role.
- **Log Scrubber Validation**: All application log entries pass through `RedactingFilter` in `app/core/logging.py`, stripping credentials and bearer tokens before log emission.
- **Health Checks & OpenAPI**: `/health/ready`, `/health/live`, `/api/v1/health`, and `/openapi.json` never expose internal connection strings or secrets.
