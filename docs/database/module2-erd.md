# Imperium LIMS — Module 2 Entity-Relationship Diagram (ERD) & Schema Specification

This document details the database architecture, table definitions, relational constraints, and security invariants for **Module 2: User Management, Roles, Permissions, and Access Control**.

---

## 1. Entity-Relationship Diagram (ERD)

```mermaid
erDiagram
    USERS ||--o{ USER_TENANT_MEMBERSHIPS : "holds global identity for"
    TENANTS ||--o{ USER_TENANT_MEMBERSHIPS : "scopes tenant context"
    LABORATORIES ||--o{ USER_TENANT_MEMBERSHIPS : "associated facility"

    USER_TENANT_MEMBERSHIPS ||--|| EMPLOYEE_PROFILES : "1:1 HR & employee record"
    USER_TENANT_MEMBERSHIPS ||--|| USER_SECURITY_SETTINGS : "1:1 security & MFA state"
    USER_TENANT_MEMBERSHIPS ||--|| PERMISSION_VERSIONS : "1:1 permission cache version"
    USER_TENANT_MEMBERSHIPS ||--o{ USER_ROLES : "assigned roles"
    USER_TENANT_MEMBERSHIPS ||--o{ USER_PERMISSIONS : "custom overrides"
    USER_TENANT_MEMBERSHIPS ||--o{ USER_SECTION_ASSIGNMENTS : "assigned sections"
    USER_TENANT_MEMBERSHIPS ||--o{ USER_SESSIONS : "browser & device sessions"
    USER_TENANT_MEMBERSHIPS ||--o{ USER_INVITATIONS : "originated from"

    TENANTS ||--|| LAB_SECURITY_POLICIES : "governs security policy"
    LABORATORIES ||--|| LAB_SECURITY_POLICIES : "bound to"

    ROLES ||--o{ ROLE_PERMISSIONS : "grants permissions"
    PERMISSIONS ||--o{ ROLE_PERMISSIONS : "defined in"
    ROLES ||--o{ USER_ROLES : "assigned to memberships"
    PERMISSIONS ||--o{ USER_PERMISSIONS : "overrides on memberships"

    LABORATORIES ||--o{ LABORATORY_SECTIONS : "operates sections"
    TENANTS ||--o{ LABORATORY_SECTIONS : "scopes via RLS"
    LABORATORY_SECTIONS ||--o{ USER_SECTION_ASSIGNMENTS : "maps to employees"
    EMPLOYEE_PROFILES ||--o{ LABORATORY_SECTIONS : "manages section"

    EMPLOYEE_PROFILES ||--o{ EMPLOYEE_PROFILES : "reports to manager"

    USER_TENANT_MEMBERSHIPS ||--o{ USER_ACTIVITY_LOGS : "logs operational actions"
    USERS ||--o{ ACCESS_AUDIT_LOGS : "administrative actor"
    USER_TENANT_MEMBERSHIPS ||--o{ ACCESS_AUDIT_LOGS : "target affected membership"

    USERS {
        uuid id PK
        varchar email
        varchar normalized_email UK
        varchar password_hash
        boolean is_active
        boolean is_global_admin
        timestamptz created_at
        timestamptz updated_at
    }

    USER_TENANT_MEMBERSHIPS {
        uuid id PK
        uuid user_id FK
        uuid tenant_id FK
        uuid laboratory_id FK
        varchar status
        boolean is_initial_admin
        integer permission_version
        uuid created_by_user_id FK
        uuid updated_by_user_id FK
        timestamptz created_at
        timestamptz updated_at
    }

    EMPLOYEE_PROFILES {
        uuid id PK
        uuid tenant_id FK
        uuid membership_id FK,UK
        varchar employee_id
        varchar full_name
        varchar official_email
        varchar mobile_number
        varchar designation
        varchar department
        timestamptz joining_date
        varchar employment_status
        uuid reporting_manager_id FK
        varchar profile_photo_url
        timestamptz last_login_at
        varchar security_status
        timestamptz created_at
        timestamptz updated_at
    }

    ROLES {
        uuid id PK
        uuid tenant_id FK
        varchar name
        varchar code
        varchar description
        boolean is_system_template
        boolean is_active
        boolean can_approve_work
        boolean can_access_sensitive
        uuid created_by_user_id FK
        uuid updated_by_user_id FK
        timestamptz created_at
        timestamptz updated_at
    }

    PERMISSIONS {
        uuid id PK
        varchar module
        varchar action
        varchar scope
        varchar code UK
        varchar name
        varchar description
        boolean is_active
        timestamptz created_at
        timestamptz updated_at
    }

    ROLE_PERMISSIONS {
        uuid id PK
        uuid tenant_id FK
        uuid role_id FK
        uuid permission_id FK
        uuid granted_by_user_id FK
        timestamptz created_at
        timestamptz updated_at
    }

    USER_ROLES {
        uuid id PK
        uuid tenant_id FK
        uuid membership_id FK
        uuid role_id FK
        uuid assigned_by_user_id FK
        timestamptz created_at
        timestamptz updated_at
    }

    USER_PERMISSIONS {
        uuid id PK
        uuid tenant_id FK
        uuid membership_id FK
        uuid permission_id FK
        boolean is_granted
        uuid assigned_by_user_id FK
        timestamptz created_at
        timestamptz updated_at
    }

    LABORATORY_SECTIONS {
        uuid id PK
        uuid tenant_id FK
        uuid laboratory_id FK
        varchar name
        varchar code
        varchar description
        uuid section_manager_id FK
        boolean is_active
        uuid created_by_user_id FK
        uuid updated_by_user_id FK
        timestamptz created_at
        timestamptz updated_at
    }

    USER_SECTION_ASSIGNMENTS {
        uuid id PK
        uuid tenant_id FK
        uuid membership_id FK
        uuid section_id FK
        uuid assigned_by_user_id FK
        timestamptz created_at
        timestamptz updated_at
    }

    USER_INVITATIONS {
        uuid id PK
        uuid tenant_id FK
        uuid laboratory_id FK
        uuid membership_id FK
        varchar email
        varchar normalized_email
        varchar token_hash UK
        varchar status
        uuid role_id FK
        timestamptz expires_at
        timestamptz accepted_at
        uuid invited_by_user_id FK
        timestamptz created_at
        timestamptz updated_at
    }

    USER_SESSIONS {
        uuid id PK
        uuid tenant_id FK
        uuid membership_id FK
        uuid user_id FK
        varchar refresh_token_hash UK
        varchar ip_address
        varchar user_agent
        varchar device_info
        boolean is_active
        timestamptz last_activity_at
        timestamptz expires_at
        timestamptz created_at
        timestamptz updated_at
    }

    USER_SECURITY_SETTINGS {
        uuid id PK
        uuid tenant_id FK
        uuid membership_id FK,UK
        boolean is_mfa_enabled
        varchar mfa_secret
        integer failed_login_attempts
        timestamptz locked_until
        timestamptz password_changed_at
        timestamptz created_at
        timestamptz updated_at
    }

    PERMISSION_VERSIONS {
        uuid id PK
        uuid tenant_id FK
        uuid membership_id FK,UK
        integer version
        timestamptz updated_at
    }

    LAB_SECURITY_POLICIES {
        uuid id PK
        uuid tenant_id FK,UK
        uuid laboratory_id FK,UK
        boolean mfa_enforced
        jsonb mfa_enforced_roles
        boolean approval_required_for_new_users
        integer invitation_ttl_hours
        integer max_active_sessions_per_user
        integer session_idle_timeout_minutes
        uuid created_by_user_id FK
        uuid updated_by_user_id FK
        timestamptz created_at
        timestamptz updated_at
    }

    USER_ACTIVITY_LOGS {
        uuid id PK
        uuid tenant_id FK
        uuid membership_id FK
        uuid user_id FK
        varchar actor_employee_id
        varchar actor_name
        varchar module
        varchar action
        varchar entity_type
        varchar entity_id
        varchar ip_address
        varchar user_agent
        jsonb details
        timestamptz created_at
    }

    ACCESS_AUDIT_LOGS {
        uuid id PK
        uuid tenant_id FK
        uuid actor_user_id FK
        varchar actor_name
        uuid target_membership_id FK
        varchar target_user_name
        varchar event_type
        jsonb details
        varchar ip_address
        varchar user_agent
        timestamptz created_at
    }
```

---

## 2. Table Specifications & Column Definitions

### 2.1 `users` (Global Identity)

Stores global user credentials. Uniqueness is enforced on `normalized_email`.

- `id` (UUID PK): `gen_random_uuid()`
- `email` (VARCHAR 255): Raw email address
- `normalized_email` (VARCHAR 255, UNIQUE): Lower-case trimmed email
- `password_hash` (VARCHAR 255): Argon2id password hash
- `is_active` (BOOLEAN): Master kill-switch for global identity
- `is_global_admin` (BOOLEAN): Platform oversight flag

### 2.2 `user_tenant_memberships` (Tenant Relationship)

Binds global identities to laboratory tenants.

- `id` (UUID PK): `gen_random_uuid()`
- `user_id` (UUID FK -> users.id): Global user identity
- `tenant_id` (UUID FK -> tenants.id): Scoped tenant
- `laboratory_id` (UUID FK -> laboratories.id): Facility
- `status` (VARCHAR 30): `INVITED`, `PENDING_VERIFICATION`, `PENDING_APPROVAL`, `ACTIVE`, `SUSPENDED`, `DEACTIVATED`, `INVITATION_EXPIRED`
- `is_initial_admin` (BOOLEAN): Exactly 1 per lab
- `permission_version` (INTEGER): Monotonically incremented counter for JWT revocation
- Unique Index: `(tenant_id, user_id)`
- Partial Unique Index: `(laboratory_id)` WHERE `is_initial_admin = true`
- Partial Unique Index: `(user_id)` WHERE `is_initial_admin = true`

### 2.3 `employee_profiles` (HR and Operations)

Detailed employee operational profile.

- `id` (UUID PK): `gen_random_uuid()`
- `tenant_id` (UUID FK -> tenants.id): Scoped tenant
- `membership_id` (UUID FK, UNIQUE -> user_tenant_memberships.id)
- `employee_id` (VARCHAR 50): Tenant-scoped employee code (e.g., `EMP-001`)
- `full_name` (VARCHAR 100): Full name
- `official_email` (VARCHAR 255): Official laboratory email
- `mobile_number` (VARCHAR 20): Contact mobile
- `designation` (VARCHAR 100): Job title
- `department` (VARCHAR 100): Department name
- `joining_date` (TIMESTAMPTZ): Date of joining
- `employment_status` (VARCHAR 30): `FULL_TIME`, `PART_TIME`, `CONTRACTOR`, `INTERN`
- `reporting_manager_id` (UUID FK -> employee_profiles.id): Self-referential hierarchy
- `security_status` (VARCHAR 30): `HEALTHY`, `SUSPICIOUS`, `LOCKED`
- Unique Index: `(tenant_id, employee_id)`
- Unique Index: `(tenant_id, official_email)`

### 2.4 `roles` & `role_permissions`

Laboratory roles and role template definitions.

- When `tenant_id IS NULL`: Platform system template (read-only for all tenants)
- When `tenant_id IS NOT NULL`: Tenant-specific customized role
- Unique Index: `(code)` WHERE `tenant_id IS NULL`
- Unique Index: `(tenant_id, name)` WHERE `tenant_id IS NOT NULL`
- Unique Index: `(tenant_id, code)` WHERE `tenant_id IS NOT NULL`

### 2.5 `permissions`

Immutable Platform Permission Catalogue:

- `module`: Functional subsystem (`Dashboard`, `Customers`, `Material Inward`, etc.)
- `action`: Verb (`view`, `create`, `edit`, `delete`, `approve`, `download`, `export`, `configure`)
- `scope`: Boundary (`own`, `assigned_section`, `all`)
- `code` (UNIQUE): e.g. `Datasheets:approve:assigned_section`

### 2.6 `laboratory_sections` & `user_section_assignments`

Operational laboratory testing departments:

- Default sections seeded: `Building Materials`, `Soil Testing`, `Water Chemical`, `Metal Chemical`, `NDT`
- Unique Index: `(tenant_id, code)`
- Unique Index: `(tenant_id, name)`
- Multi-section mapping supported via `user_section_assignments`

### 2.7 `user_invitations`

Single-use onboarding invitations:

- `token_hash` (VARCHAR 64, UNIQUE): SHA-256 hash of single-use token (raw token never stored)
- `status`: `PENDING`, `ACCEPTED`, `REVOKED`, `EXPIRED`
- Partial Unique Index: `(tenant_id, normalized_email)` WHERE `status = 'PENDING'`

### 2.8 `user_sessions`, `user_security_settings`, `permission_versions`, `lab_security_policies`

- `user_sessions`: Refresh token rotation tracking with IP, User-Agent, device info, and last activity
- `user_security_settings`: AES-256-GCM encrypted TOTP secret, failed login counters, locked until timestamps
- `permission_versions`: Instantaneous O(1) cache invalidation token versioning
- `lab_security_policies`: Tenant security policy for MFA roles, session limits, and approval gates

### 2.9 `user_activity_logs` & `access_audit_logs` (Append-Only)

- Protected with PostgreSQL trigger `prevent_append_only_modification()`: `UPDATE` and `DELETE` throw exceptions
- Snapshots actor names and employee IDs to ensure historical traceability even after account deactivation

---

## 3. Row-Level Security (RLS) Policies

All tenant-owned tables implement strict PostgreSQL RLS:

```sql
ALTER TABLE <table> ENABLE ROW LEVEL SECURITY;
CREATE POLICY <table>_tenant_isolation ON <table>
FOR ALL
USING (
    tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid
    OR current_setting('app.is_super_admin', true) = 'true'
);
```

For `roles` and `role_permissions` (hybrid template & tenant tables):

```sql
ALTER TABLE <table> ENABLE ROW LEVEL SECURITY;
CREATE POLICY <table>_template_and_tenant_isolation ON <table>
FOR ALL
USING (
    tenant_id IS NULL
    OR tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid
    OR current_setting('app.is_super_admin', true) = 'true'
);
```
