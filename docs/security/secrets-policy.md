# Imperium LIMS — Secrets and Security Policy

**Effective Date:** 2026-11-02
**Scope:** All repositories, environments, developers, and CI/CD pipelines under Imperium Official.

---

## 1. Core Principles

1. **Zero Hardcoded Secrets:**
   No API keys, database credentials, passwords, cryptographic peppers, encryption keys, private certificates, or auth tokens may ever be hardcoded in any codebase, test file, Dockerfile, or configuration file.

2. **Deny-by-Default:**
   All credentials must be injected dynamically via runtime environment variables or external secret managers (e.g. AWS Secrets Manager / HashiCorp Vault in production).

3. **Safe Defaults Only:**
   Files checked into version control (such as `.env.example`) may contain variable names and safe placeholder documentation values ONLY. Never put staging or production credentials into `.env.example`.

4. **Zero Sensitive Data in Logs:**
   Application logs, audit logs, and exception tracebacks must NEVER record sensitive parameters, including but not limited to:
   - Plaintext passwords or password hashes
   - 16-digit license keys (stored only as HMAC-SHA256 verifiers)
   - One-Time Passwords (OTPs)
   - JWT access or refresh tokens
   - Database connection strings with embedded passwords
   - Credit card or sensitive payment details

---

## 2. Environment Segregation

Three distinct environments are maintained with independent credentials:

- **Development (`development`):** Local developer machines and containerized services (Mailpit, local Redis, local Postgres, local MinIO).
- **Staging (`staging`):** Isolated pre-production environment. Staging credentials must NEVER match production.
- **Production (`production`):** Customer testing laboratories. Master secrets are stored in secure cloud secret vaults and injected as read-only runtime environment variables.

---

## 3. Cryptographic Secret Management

### 3.1 License Key Pepper (`LICENSE_KEY_PEPPER`)

- The secret HMAC key used to hash 16-digit license activation keys must be at least 32 bytes (256 bits) of cryptographic entropy.
- It resides exclusively in the runtime environment and is never persisted to the database.
- Rotation is managed via versioned peppers (`PEPPER_PRIMARY_VERSION`), preserving verification against active pending licenses while issuing new licenses under the current primary pepper.

### 3.2 JWT Signing Secrets (`JWT_SECRET_KEY`)

- Must be a 256-bit cryptographically secure random string.
- Separate secret keys are required for Super Admin vs Laboratory tenant authentication tokens.

---

## 4. Enforcement & Pre-Commit Scanning

1. **Git Repository Push Protection:**

   - GitHub secret scanning and push protection are enabled on all repositories.
   - Commits attempting to introduce patterns matching private keys, AWS tokens, or database connection strings will be blocked at the push boundary.

2. **Local Pre-Commit Hooks:**
   - Developers must have `pre-commit` installed.
   - The hook pipeline runs automated secret detection (`gitleaks`), code formatting (`prettier`), and lint checks (`ruff`) before any commit is finalized.

---

## 5. Security Incident Procedure

If any secret or credential is inadvertently committed or exposed:

1. **Immediate Revocation:** The exposed credential must be revoked and rotated immediately in the respective provider/service.
2. **Git History Purge:** The commit must be eradicated using tools like `git filter-repo` or BFG Repo-Cleaner before pushing.
3. **Audit:** A platform security incident log must be documented detailing the exposure window and verifying that no unauthorized access occurred.
