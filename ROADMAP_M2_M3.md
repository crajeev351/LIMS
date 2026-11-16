# Imperium LIMS — Modules 2 & 3 Master Engineering Roadmap

**Platform:** Multi-Tenant SaaS Testing Laboratory Information Management System (LIMS)
**Author:** Senior Staff Engineer
**Reference Document:** `docs/modules/Module_2_and_3.pdf` (Developer Handoff Specification)
**Naming Standard:** Module 2 = User Management, Roles, Permissions & Access Control; Module 3 = Laboratory Configuration, Master Data & Test Catalogue Management
**Stack Baseline:** Next.js (TypeScript strict) + Tailwind CSS; Python 3.12 + FastAPI + SQLAlchemy 2.x (AsyncIO) + Pydantic v2 + Alembic; PostgreSQL 16 (Row-Level Security) + Redis 7 + Celery; S3-Compatible Object Storage (MinIO in dev); Pytest + Playwright.

---

## 1. Executive Summary & Repo Audit

### 1.1 Existing Architecture Audit (Modules 0 & 1 Baseline)

| Component                      | Current Implementation in Repo                                                                                                                               |        Status        | Gaps against Module 2 Section 7 / Module 3 Specs                                                                                                                                              |
| :----------------------------- | :----------------------------------------------------------------------------------------------------------------------------------------------------------- | :------------------: | :-------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **User & Identity Tables**     | `lab_users` (tenant-scoped) and `platform_admins` (system-scoped)                                                                                            |     **Partial**      | Lacks global `users` identity table separate from `user_tenant_memberships`. Currently binds an email directly to a single tenant in `lab_users`. Lacks `employee_profiles`.                  |
| **Argon2id Hashing**           | `PasswordService` (`app.core.security.password`) using OWASP parameters ($m=65536, t=3, p=4$), automatic rehashing detection, timing-safe dummy verification |     **Complete**     | Ready for reuse across all new employee accounts.                                                                                                                                             |
| **JWT Infrastructure**         | `JwtService` (`app.core.security.jwt`) with header `kid` key rotation, audience separation (`imperium:super-admin`, `imperium:lab`), payload purity rules    |     **Complete**     | Needs new claims: `mid` (membership_id), `pv` (permission_version), and support for tenant-switching tokens.                                                                                  |
| **Refresh Rotation & Reuse**   | `RefreshSession` table + `hash_refresh_token` (SHA-256) + rotation and token family invalidation on reuse                                                    |     **Complete**     | Currently tracks `user_id` as raw UUID. Needs explicit foreign keys to `user_tenant_memberships` and tracking of device/user-agent metadata for active session lists.                         |
| **Sessions & Device Tracking** | `RefreshSession` model tracks IP and User-Agent                                                                                                              |     **Partial**      | Lacks active session listing API for employees, explicit session termination by user or admin, and configurable concurrent session limits per laboratory.                                     |
| **MFA / TOTP Engine**          | `TotpHelper` (`app.core.security.totp`) with RFC 6238 TOTP, AES-256-GCM encrypted secrets at rest, recovery codes                                            |     **Complete**     | Currently enforced only for Super Admin. Needs policy-driven enrollment per role or laboratory security policy.                                                                               |
| **Email Verification**         | `OtpService` (`app.modules.licenses.otp_service`) + `OtpChallenge` table (6-digit OTP, 15m TTL, max 3 attempts)                                              |     **Complete**     | Used for Module 1 lab activation and password resets. Needs integration into employee invitation acceptance workflow.                                                                         |
| **Password Reset**             | `LabAuthService.forgot_password` + `reset_password` with anti-enumeration, OTP verification, session revocation                                              |     **Complete**     | Needs unification with multi-tenant user identity (`users`).                                                                                                                                  |
| **Rate Limiter**               | `SlidingWindowRateLimiter` (`app.infrastructure.redis.rate_limiter`) with atomic Lua script on Redis DB 3                                                    |     **Complete**     | Ready for login, invitation acceptance, and sensitive endpoint protection.                                                                                                                    |
| **Audit Logging**              | `record_audit_log` (`app.common.audit`) with recursive sanitization, distributed request correlation, append-only DB triggers                                |     **Complete**     | Lacks actor snapshot fields (employee ID, actor display name) required so audit history remains legible after employee deactivation.                                                          |
| **Celery Queues**              | 6 queues: `default`, `reports`, `notifications`, `billing`, `ai`, `scheduled`                                                                                |     **Complete**     | Ready for Module 2 invitation emails, expiry sweeper, calibration reminders, and audit tasks.                                                                                                 |
| **Email Pipeline**             | `EmailService` + Celery task `send_email_task` with exponential backoff and `email_logs` recording                                                           |     **Complete**     | Ready; needs templates for employee invitations, role change alerts, calibration warnings.                                                                                                    |
| **Storage Service**            | `S3StorageService` (`app.infrastructure.storage.service`) with tenant key prefix isolation, magic bytes validation, pre-signed URLs                          |     **Complete**     | Ready for profile photos, calibration certificates, and report branding logos.                                                                                                                |
| **RLS Tenant Context**         | `set_tenant_context` / `reset_tenant_context` using `SET LOCAL app.current_tenant_id` inside transactions                                                    |     **Complete**     | Ready to be applied across all new tenant-owned tables in Modules 2 & 3.                                                                                                                      |
| **`require_permission`**       | `require_permission` in `app.modules.super_admin.permissions`                                                                                                | **Super Admin Only** | Only checks Super Admin `platform_roles.permissions`. Zero permission checks currently exist for laboratory tenant users. Needs fine-grained `require_lab_permission(module, action, scope)`. |
| **`require_active_tenant`**    | `require_active_tenant` in `app.modules.laboratories.dependencies` with dual-state gatekeeper and Redis caching                                              |     **Complete**     | Ready; needs to adapt return type to yield validated `UserTenantMembership` context.                                                                                                          |

---

## 2. Architecture Summary for Modules 2 & 3

```
+----------------------------------------------------------------------------------------------------+
|                                    PLATFORM LEVEL (SUPER ADMIN)                                    |
|  - Platform Master Test Catalogue (master_tests, test_methods, test_standards)                     |
|  - Safe Formula Calculation Engine (formula_definitions, formula_versions, formula_approvals)      |
|  - System Permission Catalogue (permissions: modules x actions x scopes)                            |
|  - Default Role Templates (roles where tenant_id IS NULL)                                         |
|  - Units of Measurement Catalogue (measurement_units, conversion_rules)                            |
+-------------------------------------------------+--------------------------------------------------+
                                                  | Tenant enables / clones
                                                  v
+----------------------------------------------------------------------------------------------------+
|                                  TENANT LEVEL (LABORATORY ISOLATION)                               |
|  PostgreSQL RLS (app.current_tenant_id = tenant_id):                                                |
|                                                                                                    |
|  [Identity & RBAC]                                 [Operational Master Data]                       |
|  - user_tenant_memberships (User <-> Tenant)       - laboratory_settings (timezone, branding, FY)  |
|  - employee_profiles (EMP-001, designation)        - laboratory_sections (operational & testing)   |
|  - roles (per-tenant customized roles)             - laboratory_enabled_tests (lab test subset)    |
|  - role_permissions & user_permissions            - equipment & equipment_calibrations             |
|  - user_section_assignments                        - test_pricing (standard & customer-specific)    |
|  - user_sessions & permission_versions             - numbering_sequences (atomic row-locked counters|
+----------------------------------------------------------------------------------------------------+
```

### 2.1 Identity vs. Tenant Membership

- **`users` (Global Identity):** Stores authentication credentials (`email`, `normalized_email`, `password_hash`, `is_active`, `is_global_admin`). Uniqueness is global on `normalized_email`.
- **`user_tenant_memberships` (Tenant Relationship):** Binds a `user_id` to a `tenant_id` and `laboratory_id`. Contains tenant-specific state: `membership_status` (`INVITED`, `PENDING_VERIFICATION`, `PENDING_APPROVAL`, `ACTIVE`, `SUSPENDED`, `DEACTIVATED`, `INVITATION_EXPIRED`), `is_initial_admin`, and `permission_version`.
- **Multi-Lab Access:** A single human (one email in `users`) can have separate memberships in Laboratory A and Laboratory B. Their roles, section assignments, permissions, and audit trails in Lab A are isolated from Lab B via PostgreSQL RLS.
- **Module 1 Backward Compatibility:** The initial lab administrator created during Module 1 license activation maps 1:1 into `users` + `user_tenant_memberships` (with `is_initial_admin = true`).

### 2.2 Fine-Grained Permission Model: Module $\times$ Action $\times$ Scope

Permissions are structured as a 3-tuple: `module:action:scope`:

1. **Modules:** `Dashboard`, `Customers`, `Material Inward`, `Test Scheduling`, `Job Cards`, `Datasheets`, `Reports`, `Billing`, `Payments`, `User Management`, `Settings`.
2. **Actions:** `view`, `create`, `edit`, `delete`, `approve`, `export`, `download`, `configure`.
3. **Scopes:**
   - `own`: Can operate only on records created by or explicitly assigned to the user.
   - `assigned_section`: Can operate on records belonging to the laboratory sections assigned to the user in `user_section_assignments`.
   - `all`: Can operate across all sections and records within the laboratory tenant.
4. **Evaluator Pipeline:**
   `Effective Permissions = (Role Permissions \cup User Specific Grants) \setminus User Specific Denials`
   The authorization dependency `require_lab_permission(module, action, minimum_scope)` validates whether the user's role or grants satisfy the required action and filters query querysets to the permitted scope.

### 2.3 Immediate Permission Revocation Model

When an employee's role is modified, permissions are edited, or their account is suspended:

1. The database increments `user_tenant_memberships.permission_version` atomically.
2. The backend synchronously invalidates the Redis permission cache: `DEL tenant:{tenant_id}:user:{user_id}:permissions`.
3. On every API request, the authentication middleware verifies that the JWT claim `pv` matches the current `permission_version` (cached in Redis with a 60-second TTL).
4. If a mismatch or revocation is detected, the request is immediately rejected with HTTP 401/403, forcing token refresh or session termination. Old JWTs cannot preserve revoked privileges.

### 2.4 Platform-Owned Master Data vs. Tenant-Owned Data

- **Platform Master Data (Global):** Tables (`master_tests`, `test_methods`, `test_standards`, `measurement_units`, `formula_definitions`, `formula_versions`, `system_permissions`, `default_role_templates`) have `tenant_id IS NULL`. They are read-only to laboratory tenants and governed exclusively by Super Admin permissions.
- **Tenant-Owned Data (Isolated):** Tables (`laboratory_enabled_tests`, `laboratory_sections`, `equipment`, `test_pricing`, `numbering_sequences`, `roles`, `employee_profiles`) contain a mandatory `tenant_id: UUID` column. PostgreSQL RLS enforces that tenants can only read and write their own rows.

### 2.5 Safe Formula Calculation Engine

- **Execution Safety:** Zero use of Python `eval()`, `exec()`, or runtime compilation. Calculations are evaluated using a strict whitelist Abstract Syntax Tree (AST) parser or an audited arithmetic engine (`simpleeval` with restricted math operators).
- **Deterministic Precision:** All intermediate and final numbers use Python `Decimal` with explicit rounding modes (`ROUND_HALF_UP`) and quantized precision.
- **Unit & Type Validation:** Input parameters are strictly validated against declared units and data types before evaluation.
- **Fault Handling:** Division-by-zero, negative square roots, and out-of-range inputs raise structured domain errors (`CalculationError`) with audit captures, rather than crashing backend workers.
- **Immutability & Historical Pinning:** Published `formula_versions` are immutable. When test results are entered, the calculation record permanently stores the inputs, outputs, calculation timestamp, and the exact `formula_version_id` used.

### 2.6 Concurrency-Safe Numbering Engine

- **No Frontend Counters:** All sequence numbers (e.g. `INW-2026-0001`, `RPT-2026-0001`) are generated on the server inside an active database transaction.
- **Atomic Row Locking:** Numbering sequences are stored in `numbering_sequences`. Allocating the next number executes `SELECT current_number FROM numbering_sequences WHERE ... FOR UPDATE`, increments the counter, and commits. This eliminates duplicate ID generation under high parallel load.
- **Reset Schedules:** Supports reset frequencies: `FINANCIAL_YEAR` (e.g. April 1 – March 31 in India), `CALENDAR_YEAR` (Jan 1), `MONTHLY`, or `NEVER`.
- **Zero Reuse:** Once an identifier is committed to a business entity, it is permanently consumed and never reused, even if the entity is later archived or voided.

---

## 3. Spec Ambiguities & Decisions

|   #    | Ambiguity / Spec Decision Point                         | Analysis & Impact                                                                                                                             | Recommended Decision                                                                                                                                                                                                                                                                                                                                                                                                                                       |
| :----: | :------------------------------------------------------ | :-------------------------------------------------------------------------------------------------------------------------------------------- | :--------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **1**  | **`lab_users` vs. `users` + `memberships` Migration**   | Module 1 has `lab_users` with unique email constraints. Module 2 requires the same human to exist in multiple labs.                           | Introduce `users` (global identity) and `user_tenant_memberships` (tenant association). Migrate existing `lab_users` rows into `users` + `memberships` + `employee_profiles` via an Alembic migration. Keep `lab_users` as a backward-compatible database view or bridge during transition so all 20 Module 1 acceptance tests continue passing without regression. Retain the partial unique index: exactly one `is_initial_admin = true` per laboratory. |
| **2**  | **Immediate JWT Invalidation on Permission Change**     | JWTs are stateless; changing an employee's role in the DB would normally allow them to use their existing token until expiration (up to 15m). | Add `pv` (permission_version: int) and `sid` (session_id) to the JWT claims. Every permission change or suspension bumps `permission_version` in DB and clears `tenant:{tid}:user:{uid}:pv` in Redis. Dependency checks `cached_pv == token.pv`; if invalid, aborts immediately.                                                                                                                                                                           |
| **3**  | **System Permissions vs. Lab-Configurable Roles**       | Should labs be able to create new arbitrary permission strings?                                                                               | No. System permissions are immutable platform catalogue items (`Dashboard:view`, `Datasheets:approve`, etc.) seeded via migration. Roles are tenant-owned permission containers. Labs can create custom roles (e.g., "Senior Soil Technician") by selecting permissions from the approved catalogue.                                                                                                                                                       |
| **4**  | **Scope Representation in Authorization Engine**        | How to express `own`, `assigned_section`, `all` without duplicating code in future modules?                                                   | Implement a centralized `ScopeFilter` utility. When a dependency checks permission, it attaches a `UserPermissionContext` to `request.state`. Repository queries accept this context and automatically apply `.filter(entity.created_by == user.id)` or `.filter(entity.section_id.in_(user.section_ids))` based on the granted scope.                                                                                                                     |
| **5**  | **Module 2 Sections vs. Module 3 Expanded Sections**    | Module 2 defines basic section assignments; Module 3 defines operational section configuration.                                               | Use a single `laboratory_sections` table created in Module 2 with foundational columns (`name`, `code`, `manager_id`, `is_active`), and extend it in Module 3 with operational fields (`settings`, `numbering_prefix`, `assigned_tests`).                                                                                                                                                                                                                  |
| **6**  | **Default Sections List Cleansing**                     | Spec contains web page titles and link text pasted from testing blogs.                                                                        | Strictly ignore all pasted blog text and links. The official default section names are: **Building Materials**, **Soil Testing**, **Water Chemical**, **Metal Chemical**, and **NDT**.                                                                                                                                                                                                                                                                     |
| **7**  | **Platform Master Data vs. Tenant Data RLS**            | How to prevent RLS from hiding master tests when `app.current_tenant_id` is set?                                                              | Define RLS policies on master tables with `USING (tenant_id IS NULL OR tenant_id = current_setting('app.current_tenant_id')::uuid)`. Laboratories have read-only access to `tenant_id IS NULL` rows and write access only to their own tenant-scoped customizations.                                                                                                                                                                                       |
| **8**  | **Formula Engine Parser Selection**                     | Arbitrary code execution (`eval`) is strictly prohibited.                                                                                     | Implement an AST whitelist evaluator using Python's `ast` module (supporting only `BinOp`, `UnaryOp`, `Constant`, `Name`, standard math functions like `min`, `max`, `round`, `abs`, `sqrt`). Reject all attribute lookups, imports, loops, and subscripting.                                                                                                                                                                                              |
| **9**  | **Formula Immutability & Historical Pinning**           | Changing an approved formula must not alter previous test reports.                                                                            | Formula changes force creation of a new `formula_versions` record. Published versions become read-only (`is_locked = true`). Test records store `formula_version_id`. Historical recalculations always re-evaluate with the pinned version.                                                                                                                                                                                                                |
| **10** | **Equipment Calibration Restriction & Override Policy** | When calibration expires, testing must be restricted. Who can override?                                                                       | If an instrument's calibration has expired, test execution using that instrument is blocked by default. Only a user with `Equipment:override_calibration:all` (typically Technical Manager or Quality Head) can approve an exception, and the override must record a mandatory audit log entry with justification.                                                                                                                                         |
| **11** | **Numbering Sequence Gaps & Concurrency**               | Does rollback create sequence gaps?                                                                                                           | Row locking (`SELECT ... FOR UPDATE`) guarantees zero duplicates. In high-compliance environments, rollback could create a number gap. We decide: sequence numbers are allocated at the moment of successful record creation (inside the final commit transaction), preventing phantom gaps while guaranteeing concurrency safety.                                                                                                                         |
| **12** | **Lab-Specific Formula Overrides (Future-Proofing)**    | Spec mentions potential lab formula overrides but mandates central governance now.                                                            | In the schema for `master_tests`, include an optional `formula_id` foreign key. In `laboratory_enabled_tests`, include an optional `custom_formula_id` nullable column. Enforce via check constraint/validator that `custom_formula_id` cannot be set in Module 3, preserving the exact data structure for future support.                                                                                                                                 |
| **13** | **Unit Conversions: Strict Anti-Silent-Mutation**       | Automatic conversion between different units could introduce subtle measurement errors.                                                       | Disallow silent unit conversion. The formula engine requires inputs in the declared unit. If an input is submitted in an alternative unit, the user must explicitly confirm the conversion, which is validated against the mathematical conversion rule in `measurement_units`.                                                                                                                                                                            |

---

## 4. Level-Wise Implementation Plan

### Module 2 — User Management, Roles, Permissions & Access Control (L2.1 – L2.12)

```
[L2.1: Data Models & RLS] ──> [L2.2: Unified Auth & Memberships] ──> [L2.3: Permission Engine & Cache]
                                                                                │
  ┌─────────────────────────────────────────────────────────────────────────────┘
  ▼
[L2.4: Invitations & Onboarding] ──> [L2.5: Employee Profiles] ──> [L2.6: Laboratory Sections]
                                                                                │
  ┌─────────────────────────────────────────────────────────────────────────────┘
  ▼
[L2.7: Roles & Custom Role Builder] ──> [L2.8: Sessions & Security Policy] ──> [L2.9: Activity & Audit Logs]
                                                                                │
  ┌─────────────────────────────────────────────────────────────────────────────┘
  ▼
[L2.10: Admin UI - Users & Invites] ──> [L2.11: Admin UI - Roles & Sections] ──> [L2.12: Employee Portal UI & DoD]
```

#### L2.1: Module 2 Data Model, Schema Migration & RLS

- **Goal:** Create all Module 2 tables with constraints, indexes, foreign keys, and RLS policies. Migrate Module 1 Lab Admin without breaking Module 1 tests.
- **Files/Folders:**
  - `apps/api/app/modules/users/models.py`
  - `apps/api/app/modules/access_control/models.py`
  - `apps/api/migrations/versions/0003_module_2_schema.py`
  - `docs/database/module2-erd.md`
- **Dependencies:** L1.14 baseline.
- **Tests:** `tests/modules/test_module2_constraints.py` (FK cascade blocks, same email in two tenants, RLS isolation, unique role name per tenant).
- **Definition of Done:** Upgrade/downgrade clean; all constraint tests pass; Module 1 acceptance suite green.

#### L2.2: Unified Identity, Authentication Core & Multi-Tenant Membership

- **Goal:** Implement unified login against `users`, resolving tenant memberships. Support cross-tenant user identities and issue JWTs with `mid` and `pv`.
- **Files/Folders:**
  - `apps/api/app/modules/users/auth_service.py`
  - `apps/api/app/modules/users/auth_router.py`
  - `apps/api/app/core/security/jwt.py` (add `mid`, `pv` claims)
- **Dependencies:** L2.1.
- **Tests:** `tests/api/test_unified_identity_auth.py` (same email in Lab A and Lab B, invalid credentials, deactivated membership rejection).
- **Definition of Done:** Authenticates multi-tenant users, issues claims-pure tokens, passes timing-attack dummy verify.

#### L2.3: Permission Engine, Scope Evaluator & Immediate Revocation

- **Goal:** Build `require_lab_permission(module, action, scope)` with Redis permission cache and synchronous version invalidation.
- **Files/Folders:**
  - `apps/api/app/modules/access_control/permission_engine.py`
  - `apps/api/app/modules/access_control/dependencies.py`
  - `apps/api/app/infrastructure/redis/cache.py`
- **Dependencies:** L2.2.
- **Tests:** `tests/security/test_permission_engine.py` (wildcard, action match, scope filtering, immediate invalidation on version bump).
- **Definition of Done:** Permission changes take effect on subsequent request without waiting for token expiry; deny-by-default verified.

#### L2.4: Employee Invitation & Onboarding Lifecycle

- **Goal:** Lab Admin invites employees via secure single-use hashed token; employee verifies email, sets password, enrolls in MFA.
- **Files/Folders:**
  - `apps/api/app/modules/users/invitation_service.py`
  - `apps/api/app/modules/users/invitation_router.py`
  - `apps/api/app/modules/notifications/templates/employee_invitation.html`
- **Dependencies:** L2.3.
- **Tests:** `tests/api/test_employee_invitations.py` (invitation creation, email dispatch, single-use token consumption, token expiry).
- **Definition of Done:** Full invitation-to-active lifecycle working with hashed tokens and audit events.

#### L2.5: Employee Profile Management & Reporting Hierarchy

- **Goal:** CRUD for employee profiles, self-referencing reporting manager, employment statuses, and S3 profile photo uploads.
- **Files/Folders:**
  - `apps/api/app/modules/users/profile_service.py`
  - `apps/api/app/modules/users/profile_router.py`
- **Dependencies:** L2.4.
- **Tests:** `tests/api/test_employee_profiles.py` (employee ID uniqueness per tenant, reporting manager cycle check, photo upload magic byte validation).
- **Definition of Done:** Deactivation retains historical records and actor snapshot; S3 upload validated.

#### L2.6: Laboratory Section & Department Management

- **Goal:** CRUD for `laboratory_sections`, assigning section managers, and multi-section user mappings.
- **Files/Folders:**
  - `apps/api/app/modules/laboratories/sections_service.py`
  - `apps/api/app/modules/laboratories/sections_router.py`
- **Dependencies:** L2.5.
- **Tests:** `tests/api/test_laboratory_sections.py` (seed 5 default sections, assign manager, multi-section membership, section deactivation).
- **Definition of Done:** 5 default sections seeded per lab; users assignable to multiple sections.

#### L2.7: Role Templates & Custom Role Builder API

- **Goal:** Seed default role templates; allow Lab Admins to create and customize tenant roles with module/action/scope matrix.
- **Files/Folders:**
  - `apps/api/app/modules/access_control/role_service.py`
  - `apps/api/app/modules/access_control/role_router.py`
- **Dependencies:** L2.6.
- **Tests:** `tests/api/test_role_builder.py` (clone from template, custom role creation, immutable system roles, tenant role uniqueness).
- **Definition of Done:** Lab Admin can construct custom roles with exact permissions; updates trigger version bump.

#### L2.8: Sessions, Security Policies & MFA Governance

- **Goal:** Track active employee sessions, enforce lab security policies (MFA by role, session concurrency limits, timeout).
- **Files/Folders:**
  - `apps/api/app/modules/access_control/security_policy_service.py`
  - `apps/api/app/modules/access_control/session_service.py`
- **Dependencies:** L2.7.
- **Tests:** `tests/security/test_session_and_security_policy.py` (list sessions, revoke session by ID, revoke all other sessions, session limit eviction).
- **Definition of Done:** Revoked session immediately blocked; policy enforces MFA when required for role.

#### L2.9: User Activity Logs & Access Audit Trail

- **Goal:** Append-only activity logging for employee operations, permissions updates, and login attempts with actor snapshots.
- **Files/Folders:**
  - `apps/api/app/modules/users/activity_service.py`
  - `apps/api/app/modules/users/activity_router.py`
- **Dependencies:** L2.8.
- **Tests:** `tests/api/test_user_activity_logs.py` (filter by user/date/module, immutable trigger test, actor snapshot integrity).
- **Definition of Done:** Immutable logs; queries scoped by RLS; sensitive state redacted.

#### L2.10: Lab Admin UI — Users & Invitation Portal

- **Goal:** Build Next.js management pages: Users Dashboard, All Users table, Add/Invite Employee, Employee Details, Pending Invitations.
- **Files/Folders:**
  - `apps/web/app/(lab)/lab/users/page.tsx`
  - `apps/web/app/(lab)/lab/users/new/page.tsx`
  - `apps/web/app/(lab)/lab/users/[id]/page.tsx`
  - `apps/web/app/(lab)/lab/invitations/page.tsx`
- **Dependencies:** L2.9, shared-types.
- **Tests:** Playwright E2E: `apps/web/e2e/lab-user-management.spec.ts`.
- **Definition of Done:** Light enterprise theme; responsive; real-time validation; E2E passes.

#### L2.11: Lab Admin UI — Roles, Sections & Security Settings

- **Goal:** Build Next.js configuration pages: Roles & Permissions, Custom Role Builder, Permission Matrix, Sections, Security Policies.
- **Files/Folders:**
  - `apps/web/app/(lab)/lab/roles/page.tsx`
  - `apps/web/app/(lab)/lab/roles/new/page.tsx`
  - `apps/web/app/(lab)/lab/sections/page.tsx`
  - `apps/web/app/(lab)/lab/security/page.tsx`
- **Dependencies:** L2.10.
- **Tests:** Playwright E2E: `apps/web/e2e/lab-roles-and-sections.spec.ts`.
- **Definition of Done:** Interactive permission matrix with checkboxes; section manager assignment; zero dark mode.

#### L2.12: Employee Portal UI & Module 2 Acceptance Hardening

- **Goal:** Build Employee accept-invitation, set-password, MFA enrollment, employee dashboard placeholder, and run full Module 2 acceptance test suite.
- **Files/Folders:**
  - `apps/web/app/invitations/accept/page.tsx`
  - `apps/web/app/(lab)/employee/dashboard/page.tsx`
  - `apps/web/app/(lab)/employee/profile/page.tsx`
  - `tests/acceptance/test_module2_acceptance.py`
  - `docs/modules/module2-acceptance-report.md`
- **Dependencies:** L2.11.
- **Tests:** Full Module 2 acceptance test suite (all scenarios in spec section 13/audit).
- **Definition of Done:** All Module 2 tests pass; security review complete; sign-off report generated.

---

### Module 3 — Laboratory Configuration, Master Data & Test Catalogue (L3.1 – L3.16)

```
[L3.1: Config Data Model & RLS] ──> [L3.2: Measurement Units Engine] ──> [L3.3: Standards & Test Methods]
                                                                                   │
  ┌────────────────────────────────────────────────────────────────────────────────┘
  ▼
[L3.4: Master Test Catalogue] ──> [L3.5: Safe Formula Engine AST] ──> [L3.6: Formula Versioning & Sandbox]
                                                                                   │
  ┌────────────────────────────────────────────────────────────────────────────────┘
  ▼
[L3.7: Datasheet Parameter Builder] ──> [L3.8: Report Template Builder] ──> [L3.9: Lab Profile & General Settings]
                                                                                   │
  ┌────────────────────────────────────────────────────────────────────────────────┘
  ▼
[L3.10: Lab Test Catalogue & Pricing] ──> [L3.11: Equipment & Instruments] ──> [L3.12: Calibration Governance]
                                                                                   │
  ┌────────────────────────────────────────────────────────────────────────────────┘
  ▼
[L3.13: Concurrency Numbering Engine] ──> [L3.14: Super Admin Master UI] ──> [L3.15: Lab Admin Config UI]
                                                                                   │
  ┌────────────────────────────────────────────────────────────────────────────────┘
  ▼
[L3.16: Technical Manager UI, Automations & Module 3 DoD]
```

#### L3.1: Module 3 Data Model, Schema Migration & RLS

- **Goal:** Create all Module 3 tables with distinction between platform master data and tenant-scoped tables; configure RLS policies.
- **Files/Folders:**
  - `apps/api/app/modules/catalogues/models.py`
  - `apps/api/app/modules/formulas/models.py`
  - `apps/api/app/modules/equipment/models.py`
  - `apps/api/app/modules/configuration/models.py`
  - `apps/api/migrations/versions/0004_module_3_schema.py`
  - `docs/database/module3-erd.md`
- **Dependencies:** L2.12.
- **Tests:** `tests/modules/test_module3_constraints.py` (RLS on lab-enabled tests, master tests read-only to tenant, immutable formula versions).
- **Definition of Done:** Migration clean; RLS verified; constraint tests pass.

#### L3.2: Measurement Units & Controlled Unit Conversion Engine

- **Goal:** Master units catalogue (length, mass, force, pressure, temperature, chemical) and mathematical conversion rules with strict validation.
- **Files/Folders:**
  - `apps/api/app/modules/catalogues/units_service.py`
  - `apps/api/app/modules/catalogues/units_router.py`
- **Dependencies:** L3.1.
- **Tests:** `tests/unit/test_unit_conversions.py` (dimensional compatibility, accurate factor calculation, rejection of incompatible conversions).
- **Definition of Done:** Controlled conversion pipeline; zero silent mutations.

#### L3.3: Test Standards & Approved Methods Master

- **Goal:** Platform repository for IS, ASTM, ISO standards and approved test methods with revision history.
- **Files/Folders:**
  - `apps/api/app/modules/catalogues/standards_service.py`
  - `apps/api/app/modules/catalogues/standards_router.py`
- **Dependencies:** L3.2.
- **Tests:** `tests/api/test_standards_and_methods.py` (standard code uniqueness, effective date sorting, method linking).
- **Definition of Done:** Standards and methods CRUD with Super Admin authorization.

#### L3.4: Central Master Test Catalogue Management

- **Goal:** Super Admin test catalogue management: test codes, display names, associated section, default units, and linking to standards/methods.
- **Files/Folders:**
  - `apps/api/app/modules/catalogues/master_test_service.py`
  - `apps/api/app/modules/catalogues/master_test_router.py`
- **Dependencies:** L3.3.
- **Tests:** `tests/api/test_master_tests.py` (unique test codes, section association, active/inactive filtering).
- **Definition of Done:** Master catalogue endpoints functional; read-only to tenant users.

#### L3.5: Safe Formula Calculation Engine (AST Whitelist)

- **Goal:** Build the AST whitelist mathematical expression evaluator using `Decimal` arithmetic, input parameter validation, and zero `eval`.
- **Files/Folders:**
  - `apps/api/app/modules/formulas/evaluator.py`
  - `apps/api/app/modules/formulas/parser.py`
- **Dependencies:** L3.4.
- **Tests:** `tests/unit/test_formula_evaluator.py` (whitelisted math expressions, division-by-zero handling, Decimal rounding, injection attempt rejection).
- **Definition of Done:** Evaluates expressions deterministically; 100% blocked on malicious payloads (`__import__`, exec).

#### L3.6: Formula Lifecycle, Versioning & Sandbox Validation

- **Goal:** Formula draft $\rightarrow$ test sandbox $\rightarrow$ approve $\rightarrow$ publish lifecycle. Immutable versions and prepared schema for future lab overrides.
- **Files/Folders:**
  - `apps/api/app/modules/formulas/lifecycle_service.py`
  - `apps/api/app/modules/formulas/router.py`
- **Dependencies:** L3.5.
- **Tests:** `tests/api/test_formula_lifecycle.py` (version bump on edit, approval audit logging, lock on publish, sandbox test execution).
- **Definition of Done:** Published formula is immutable; test execution records pinned version.

#### L3.7: Datasheet Parameter Definitions & Builder

- **Goal:** Configurable datasheet parameter builder supporting multiple data types, validation ranges, repeating observation tables, and formula linkage.
- **Files/Folders:**
  - `apps/api/app/modules/catalogues/datasheet_service.py`
  - `apps/api/app/modules/catalogues/datasheet_router.py`
- **Dependencies:** L3.6.
- **Tests:** `tests/api/test_datasheets_builder.py` (field ordering, validation constraints, formula input mapping, versioned templates).
- **Definition of Done:** Versioned datasheet template schemas with validation rules.

#### L3.8: Report Template Definitions & Versioning

- **Goal:** Central report template definitions, layout definitions, field mappings, and mandatory quality field enforcement.
- **Files/Folders:**
  - `apps/api/app/modules/catalogues/report_template_service.py`
  - `apps/api/app/modules/catalogues/report_template_router.py`
- **Dependencies:** L3.7.
- **Tests:** `tests/api/test_report_templates.py` (template versioning, mandatory field protection, layout validation).
- **Definition of Done:** Versioned report structures with anti-tampering quality field invariant.

#### L3.9: Laboratory Profile, General Settings & Operational Sections

- **Goal:** Lab Admin manages report-facing profile, date format, timezone, currency, financial year, and operational section configurations.
- **Files/Folders:**
  - `apps/api/app/modules/configuration/settings_service.py`
  - `apps/api/app/modules/configuration/settings_router.py`
- **Dependencies:** L3.8.
- **Tests:** `tests/api/test_lab_settings.py` (timezone validation, financial year format, section-specific settings).
- **Definition of Done:** Lab profile & settings persisted with audit trail.

#### L3.10: Laboratory Test Catalogue Activation & Pricing Engine

- **Goal:** Lab Admin enables approved tests from master catalogue, configures local availability, base pricing, GST categorization, and special customer prices.
- **Files/Folders:**
  - `apps/api/app/modules/catalogues/lab_test_service.py`
  - `apps/api/app/modules/catalogues/lab_test_router.py`
- **Dependencies:** L3.9.
- **Tests:** `tests/api/test_lab_test_pricing.py` (enable/disable tests, customer-specific rate lookup, tax calculation, price history retention).
- **Definition of Done:** Enabled test subset enforced; dynamic customer pricing calculation verified.

#### L3.11: Equipment & Instrument Master Register

- **Goal:** Equipment register for laboratory facilities: serial numbers, section assignment, manufacturer, model, purchase details, maintenance log.
- **Files/Folders:**
  - `apps/api/app/modules/equipment/service.py`
  - `apps/api/app/modules/equipment/router.py`
- **Dependencies:** L3.10.
- **Tests:** `tests/api/test_equipment_register.py` (equipment ID uniqueness per tenant, section linking, maintenance event recording).
- **Definition of Done:** Equipment inventory managed with status transitions (`ACTIVE`, `MAINTENANCE`, `OUT_OF_SERVICE`).

#### L3.12: Calibration Governance & Testing Restrictions

- **Goal:** Calibration tracking, certificate uploads to S3, calibration due date tracking, expired calibration restriction enforcement, and auditable override.
- **Files/Folders:**
  - `apps/api/app/modules/equipment/calibration_service.py`
  - `apps/api/app/modules/equipment/calibration_router.py`
- **Dependencies:** L3.11.
- **Tests:** `tests/security/test_calibration_governance.py` (expired calibration blocks test execution, technician cannot override, authorized override logs justification).
- **Definition of Done:** Calibration expiry restriction enforced; certificate uploads validated.

#### L3.13: Concurrency-Safe Numbering Engine

- **Goal:** Atomic server-side numbering sequence generator using `SELECT ... FOR UPDATE`, supporting custom prefixes, financial years, padding, and zero reuse.
- **Files/Folders:**
  - `apps/api/app/modules/configuration/numbering_service.py`
  - `apps/api/app/modules/configuration/numbering_router.py`
- **Dependencies:** L3.12.
- **Tests:** `tests/unit/test_numbering_concurrency.py` (100 concurrent allocation requests -> 100 sequential unique IDs, FY reset, zero reuse).
- **Definition of Done:** Thread/process-safe sequence generator proven under high parallel load.

#### L3.14: Platform Super Admin UI — Master Configuration & Test Catalogue

- **Goal:** Next.js Super Admin pages for Test Catalogue, Create/Edit Test, Standards & Methods, Formula Builder, and Datasheet/Report Template definitions.
- **Files/Folders:**
  - `apps/web/app/(super-admin)/super-admin/master-tests/page.tsx`
  - `apps/web/app/(super-admin)/super-admin/formulas/page.tsx`
  - `apps/web/app/(super-admin)/super-admin/standards/page.tsx`
  - `apps/web/app/(super-admin)/super-admin/units/page.tsx`
- **Dependencies:** L3.13, shared-types.
- **Tests:** Playwright E2E: `apps/web/e2e/super-admin-catalogues.spec.ts`.
- **Definition of Done:** Light enterprise theme; formula syntax validation preview; responsive tables.

#### L3.15: Lab Admin UI — Configuration, Equipment & Pricing

- **Goal:** Next.js Lab Admin pages: General Settings, Enabled Tests, Test Pricing, Equipment Register, Calibration Tracker, Numbering Preferences, Report Branding.
- **Files/Folders:**
  - `apps/web/app/(lab)/lab/configuration/page.tsx`
  - `apps/web/app/(lab)/lab/catalogue/page.tsx`
  - `apps/web/app/(lab)/lab/equipment/page.tsx`
  - `apps/web/app/(lab)/lab/equipment/[id]/calibrations/page.tsx`
- **Dependencies:** L3.14.
- **Tests:** Playwright E2E: `apps/web/e2e/lab-configuration.spec.ts`.
- **Definition of Done:** Numbering preview calculator; certificate file uploader; calibration expiry alerts.

#### L3.16: Technical Manager UI, Automations & Module 3 Acceptance Hardening

- **Goal:** Technical Manager views (available tests, datasheet preview, equipment calibration status), Celery automation tasks (calibration due reminders), and full Module 3 acceptance suite.
- **Files/Folders:**
  - `apps/web/app/(lab)/technical/tests/page.tsx`
  - `apps/web/app/(lab)/technical/equipment/page.tsx`
  - `apps/api/app/infrastructure/celery/tasks.py` (calibration expiry checker cron)
  - `tests/acceptance/test_module3_acceptance.py`
  - `docs/modules/module3-acceptance-report.md`
- **Dependencies:** L3.15.
- **Tests:** Full Module 3 acceptance suite (all scenarios in spec section 15).
- **Definition of Done:** Celery Beat schedules calibration notifications; all acceptance tests pass; zero open security issues.

---

## 5. Top 10 Risk Register

|   #    | Risk Description                                                          | Severity | Likelihood |                                     Impact                                      | Mitigation Strategy                                                                                                                                                                                                                        |
| :----: | :------------------------------------------------------------------------ | :------: | :--------: | :-----------------------------------------------------------------------------: | :----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **1**  | **Module 1 Backward Compatibility Regression during User Migration**      |   High   |   Medium   |                  Breaking existing login or license redemption                  | Create a dual-mode database schema migration. Keep `lab_users` accessible via view or synched table while transitioning to `users` + `user_tenant_memberships`. Run all 20 Module 1 acceptance scenarios in CI before and after migration. |
| **2**  | **Stale JWT Permissions Window on Role Modification**                     | Critical |    High    |     Suspended employee or demoted manager retains access for token lifetime     | Introduce per-membership `permission_version` in DB and JWT claims. Check against Redis cache on every authenticated request. Invalidate synchronously on role change, suspension, or permission edit.                                     |
| **3**  | **Arbitrary Code Execution in Formula Evaluation Engine**                 | Critical |    Low     |          RCE or database compromise via user-configured formula string          | Whitelist AST evaluator only. Zero `eval()`, `exec()`, or python syntax execution. Disallow all method calls, attribute access, and imports. Strictly bound input variables to declared Decimal parameters.                                |
| **4**  | **Duplicate ID Allocation under High Concurrent Inward/Job-Card Load**    |   High   |   Medium   | Sequence collisions or primary key violation in laboratory operational records  | Server-side numbering sequence generator utilizing PostgreSQL `SELECT ... FOR UPDATE` row locks inside the entity creation transaction.                                                                                                    |
| **5**  | **Expired Calibration Bypass Leading to Invalidate NABL Test Compliance** |   High   |   Medium   |   Invalidation of laboratory accreditation or fraudulent test report issuance   | Hard dependency gate on test scheduling and datasheet submission: verify equipment status is `ACTIVE` and calibration is unexpired. Restrict override strictly to authorized Quality Head role with mandatory audit justification.         |
| **6**  | **Cross-Tenant Data Leakage in Multi-Section Laboratorians**              | Critical |    Low     | Laboratorian working across labs or sections viewing unauthorized customer data | PostgreSQL Row-Level Security (RLS) with transaction-scoped `app.current_tenant_id` context. Derive tenant strictly from verified session membership, never from client query parameters or request body.                                  |
| **7**  | **Silent Unit Conversion Errors Corrupting Analytical Measurements**      |   High   |   Medium   |       Inaccurate material strength or chemical concentration calculations       | Disallow automatic silent unit conversion. Formulas specify required input units. Any conversion requires explicit user validation and audit-logged mathematical verification against master unit conversion table.                        |
| **8**  | **Token Enumeration or Replay during Employee Invitation Acceptance**     |   High   |    Low     |        Unauthorized account hijacking via brute-forced invitation tokens        | High-entropy 256-bit CSPRNG invitation tokens stored only as SHA-256 hashes in database. Single-use consumption with 72-hour TTL and rate-limited acceptance endpoint.                                                                     |
| **9**  | **Historical Test Report Mutation after Formula or Template Edit**        | Critical |   Medium   |       Past published test certificates changing values upon regeneration        | Strict versioning: `formula_versions`, `datasheet_template_versions`, and `report_template_versions`. Published versions are locked/immutable. Test records store the foreign key to the exact version used at execution time.             |
| **10** | **Database Connection Leak of Tenant Context in Connection Pool**         |   High   |    Low     |         Connection checked out for Tenant B retaining Tenant A context          | Enforce `is_local=true` (`SET LOCAL`) on all `set_config` invocations. SQLAlchemy pool checkout listener executes `RESET ALL` / `DISCARD ALL` on physical connection reuse.                                                                |

---

## 6. Comprehensive Requirement-to-Test Matrix

### Module 2 Requirements Coverage

| Spec Section   | Functional Requirement                                                          |     Level ID     | Test File                                                                                          | Verification Engine |
| :------------- | :------------------------------------------------------------------------------ | :--------------: | :------------------------------------------------------------------------------------------------- | :------------------ |
| **Sec 1 & 10** | Separate `users` and `user_tenant_memberships` (same email in 2 labs)           |  **L2.1, L2.2**  | `tests/modules/test_module2_constraints.py`<br>`tests/api/test_unified_identity_auth.py`           | Pytest              |
| **Sec 3 & 4**  | Employee account statuses (`INVITED`, `ACTIVE`, `SUSPENDED`, etc.)              |  **L2.1, L2.4**  | `tests/api/test_employee_invitations.py`                                                           | Pytest              |
| **Sec 5**      | Module $\times$ Action permission matrix with Scope (`own`, `section`, `all`)   |     **L2.3**     | `tests/security/test_permission_engine.py`                                                         | Pytest              |
| **Sec 6**      | Laboratory Sections (5 default seeded, manager assignment, multi-section)       |     **L2.6**     | `tests/api/test_laboratory_sections.py`                                                            | Pytest              |
| **Sec 4 & 5**  | Default role templates and custom role builder                                  |     **L2.7**     | `tests/api/test_role_builder.py`                                                                   | Pytest              |
| **Sec 7**      | Immediate permission revocation & session version invalidation                  |  **L2.3, L2.8**  | `tests/security/test_permission_engine.py`<br>`tests/security/test_session_and_security_policy.py` | Pytest              |
| **Sec 7 & 10** | Hashed invitation tokens, single-use, 72h expiry, rate-limited acceptance       |     **L2.4**     | `tests/api/test_employee_invitations.py`                                                           | Pytest              |
| **Sec 7**      | Argon2id password hashing & mandatory complexity enforcement                    |  **L2.2, L2.4**  | `tests/security/test_password_security.py`                                                         | Pytest              |
| **Sec 7**      | TOTP MFA enrollment & enforcement by laboratory security policy                 |     **L2.8**     | `tests/security/test_session_and_security_policy.py`                                               | Pytest              |
| **Sec 8**      | Employee profile CRUD, reporting manager self-ref, photo upload to S3           |     **L2.5**     | `tests/api/test_employee_profiles.py`                                                              | Pytest              |
| **Sec 8**      | Deactivation data retention (historical tests & audits preserve actor identity) |  **L2.5, L2.9**  | `tests/api/test_user_activity_logs.py`                                                             | Pytest              |
| **Sec 7 & 10** | User sessions tracking, device user-agent capture, active session revocation    |     **L2.8**     | `tests/security/test_session_and_security_policy.py`                                               | Pytest              |
| **Sec 12**     | Lab Admin user management UI & employee acceptance pages                        | **L2.10, L2.12** | `apps/web/e2e/lab-user-management.spec.ts`                                                         | Playwright          |
| **Sec 12**     | Roles, permissions matrix, and sections configuration UI                        |    **L2.11**     | `apps/web/e2e/lab-roles-and-sections.spec.ts`                                                      | Playwright          |
| **Sec 13**     | Automated emails (invitation, reminders, suspension, deactivation)              |  **L2.4, L2.8**  | `tests/acceptance/test_module2_acceptance.py`                                                      | Pytest + Mailpit    |

### Module 3 Requirements Coverage

| Spec Section    | Functional Requirement                                                           | Level ID  | Test File                                       | Verification Engine |
| :-------------- | :------------------------------------------------------------------------------- | :-------: | :---------------------------------------------- | :------------------ |
| **Sec 1 & 12**  | Platform master data vs. tenant data RLS separation                              | **L3.1**  | `tests/modules/test_module3_constraints.py`     | Pytest              |
| **Sec 7**       | Measurement units master & controlled unit conversion validation                 | **L3.2**  | `tests/unit/test_unit_conversions.py`           | Pytest              |
| **Sec 7**       | Standards & methods management (IS, ASTM, ISO)                                   | **L3.3**  | `tests/api/test_standards_and_methods.py`       | Pytest              |
| **Sec 4**       | Central master test catalogue (codes, names, methods, parameters)                | **L3.4**  | `tests/api/test_master_tests.py`                | Pytest              |
| **Sec 5**       | Safe formula calculation engine (AST whitelist, Decimal arithmetic, zero `eval`) | **L3.5**  | `tests/unit/test_formula_evaluator.py`          | Pytest              |
| **Sec 5**       | Formula versioning, approval workflow, publish lock, historical pinning          | **L3.6**  | `tests/api/test_formula_lifecycle.py`           | Pytest              |
| **Sec 6**       | Datasheet parameters builder & versioned templates                               | **L3.7**  | `tests/api/test_datasheets_builder.py`          | Pytest              |
| **Sec 10**      | Report template definitions, layout mapping, mandatory quality fields            | **L3.8**  | `tests/api/test_report_templates.py`            | Pytest              |
| **Sec 2 & 3**   | Laboratory profile, timezone, date format, operational sections                  | **L3.9**  | `tests/api/test_lab_settings.py`                | Pytest              |
| **Sec 9**       | Laboratory enabled tests selection & customer pricing configuration              | **L3.10** | `tests/api/test_lab_test_pricing.py`            | Pytest              |
| **Sec 8**       | Equipment & instrument inventory, section assignment, maintenance log            | **L3.11** | `tests/api/test_equipment_register.py`          | Pytest              |
| **Sec 8**       | Equipment calibration due date tracking, certificate upload to S3                | **L3.12** | `tests/security/test_calibration_governance.py` | Pytest              |
| **Sec 8**       | Calibration expiry restriction & authorized override governance                  | **L3.12** | `tests/security/test_calibration_governance.py` | Pytest              |
| **Sec 11**      | Concurrency-safe atomic numbering generator (`SELECT ... FOR UPDATE`)            | **L3.13** | `tests/unit/test_numbering_concurrency.py`      | Pytest              |
| **Sec 14**      | Platform Super Admin master configuration UI                                     | **L3.14** | `apps/web/e2e/super-admin-catalogues.spec.ts`   | Playwright          |
| **Sec 14**      | Lab Admin configuration, equipment, and pricing UI                               | **L3.15** | `apps/web/e2e/lab-configuration.spec.ts`        | Playwright          |
| **Sec 14 & 15** | Technical Manager operational test/equipment preview & Celery alerts             | **L3.16** | `tests/acceptance/test_module3_acceptance.py`   | Pytest + Playwright |
