# API Documentation & Contracts

## Base URLs

- Local Development: `http://localhost:8000/api/v1`
- Next.js Web Proxy: `http://localhost:3000/api/v1`

---

## Authentication & Token Policy

- **Access Tokens**: Short-lived (15 minutes), signed via HMAC-SHA256 (`HS256`).
- **Refresh Tokens**: Cryptographically random 256-bit entropy, stored in Redis/DB with 7-day TTL.
- **Frontend Storage Mandate**: **Zero `localStorage` or `sessionStorage` token retention**. In-memory variable transport or `HttpOnly` Secure SameSite cookies.
- **Anti-Enumeration Generic Errors**: All activation, auth failure, and recovery endpoints return generic status codes and uniform messages to prohibit attacker enumeration.

---

## Module 1 API Endpoints Reference

### 1. Super Admin Authentication & MFA

| Method | Endpoint                       | Description                                                                               |  Auth Required  |
| ------ | ------------------------------ | ----------------------------------------------------------------------------------------- | :-------------: |
| `POST` | `/super-admin/auth/login`      | Step 1 credentials authentication; returns `mfa_required: true` and temporary `mfa_token` |      None       |
| `POST` | `/super-admin/auth/mfa/verify` | Step 2 TOTP token verification; returns privileged JWT access token                       |    MFA Token    |
| `POST` | `/super-admin/auth/refresh`    | Silent session extension via HttpOnly refresh cookie                                      | Refresh Cookie  |
| `GET`  | `/super-admin/auth/me`         | Fetch active Super Admin profile and role metadata                                        | Super Admin JWT |
| `POST` | `/super-admin/auth/logout`     | Revokes active token and clears server-side session                                       | Super Admin JWT |

### 2. Super Admin Laboratory Management

| Method | Endpoint                                           | Description                                                                                        |  Auth Required  |
| ------ | -------------------------------------------------- | -------------------------------------------------------------------------------------------------- | :-------------: |
| `GET`  | `/super-admin/dashboard`                           | Aggregated metrics (total labs, active licenses, expiring 30 days, receivables)                    | Super Admin JWT |
| `GET`  | `/super-admin/laboratories`                        | Paginated listing of laboratories with search and status filters                                   | Super Admin JWT |
| `POST` | `/super-admin/laboratories`                        | 5-step wizard onboarding; creates tenant, issues Argon2id-hashed license key, returns raw key once | Super Admin JWT |
| `GET`  | `/super-admin/laboratories/{id}`                   | Detailed laboratory dossier (tabs: profile, license, subscription, payments, events)               | Super Admin JWT |
| `PUT`  | `/super-admin/laboratories/{id}`                   | Update laboratory profile information and primary contacts                                         | Super Admin JWT |
| `POST` | `/super-admin/laboratories/{id}/suspend`           | Suspend lab operational access (requires justification and re-auth password)                       | Super Admin JWT |
| `POST` | `/super-admin/laboratories/{id}/reactivate`        | Reactivate suspended laboratory                                                                    | Super Admin JWT |
| `POST` | `/super-admin/laboratories/{id}/resend-activation` | Reissue unredeemed license key with new activation deadline                                        | Super Admin JWT |

### 3. Super Admin Subscriptions & Payments

| Method | Endpoint                                   | Description                                                             |  Auth Required  |
| ------ | ------------------------------------------ | ----------------------------------------------------------------------- | :-------------: |
| `GET`  | `/super-admin/subscriptions`               | Paginated listing of laboratory subscriptions                           | Super Admin JWT |
| `POST` | `/super-admin/subscriptions/{id}/renew`    | Extend subscription term (12/24/custom months) with automatic date math | Super Admin JWT |
| `GET`  | `/super-admin/payments`                    | Financial ledger with 18% GST computations, UTR verification            | Super Admin JWT |
| `POST` | `/super-admin/subscriptions/{id}/payments` | Record inbound payment against subscription invoice                     | Super Admin JWT |
| `POST` | `/super-admin/payments/{id}/verify`        | Clear and verify pending UTR payment reference                          | Super Admin JWT |
| `POST` | `/super-admin/payments/{id}/adjust`        | Super Admin financial adjustment (credit/debit/write-off)               | Super Admin JWT |

### 4. Super Admin Audit Logs & Lookups

| Method | Endpoint                          | Description                                      |  Auth Required  |
| ------ | --------------------------------- | ------------------------------------------------ | :-------------: |
| `GET`  | `/super-admin/audit-logs`         | Append-only tamper-evident forensic log trail    | Super Admin JWT |
| `GET`  | `/super-admin/lookups/categories` | Registered laboratory diagnostic categories      |   None / Auth   |
| `GET`  | `/super-admin/lookups/plans`      | Subscription tiers and monthly baseline rates    |   None / Auth   |
| `GET`  | `/super-admin/lookups/durations`  | Standard duration terms and commitment discounts |   None / Auth   |

### 5. Laboratory Portal Onboarding & Authentication

| Method | Endpoint                     | Description                                                                       |      Auth Required      |
| ------ | ---------------------------- | --------------------------------------------------------------------------------- | :---------------------: |
| `POST` | `/lab/activation/validate`   | Step 1: Validate registered admin email and 16-digit license key                  |   None (Rate Limited)   |
| `POST` | `/lab/activation/send-otp`   | Step 2: Trigger 6-digit email OTP dispatch via Celery/SMTP                        |   Activation Session    |
| `POST` | `/lab/activation/verify-otp` | Step 2: Verify OTP code                                                           |   Activation Session    |
| `POST` | `/lab/activation/complete`   | Step 3: Set Argon2id admin password; marks license `REDEEMED`, initializes tenant |   Activation Session    |
| `POST` | `/lab/auth/login`            | Standard laboratory admin and user login                                          |   None (Rate Limited)   |
| `POST` | `/lab/auth/refresh`          | In-memory token refresh via HttpOnly cookie                                       |     Refresh Cookie      |
| `GET`  | `/lab/me`                    | Fetch authenticated user profile, laboratory status, and subscription state       |         Lab JWT         |
| `POST` | `/lab/auth/forgot-password`  | Request password reset email                                                      | None (Anti-Enumeration) |
| `POST` | `/lab/auth/reset-password`   | Complete password reset via token                                                 |       Reset Token       |
