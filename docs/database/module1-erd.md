# Imperium LIMS — Module 1 Entity-Relationship Diagram (ERD) & Schema Specification

This document details the database architecture, table definitions, relational constraints, and security invariants for **Module 1: Super Admin, Laboratory Onboarding & License Management**.

---

## 1. Entity-Relationship Diagram (ERD)

```mermaid
erDiagram
    PLATFORM_ROLES ||--o{ PLATFORM_ADMINS : "grants permissions to"
    PLATFORM_ADMINS ||--o{ SUBSCRIPTION_TRANSACTIONS : "records payments"

    LABORATORY_TYPES ||--o{ LABORATORIES : "classifies"
    LABORATORIES ||--|| TENANTS : "binds 1:1"
    LABORATORIES ||--o{ LAB_CONTACTS : "maintains"
    LABORATORIES ||--o{ LAB_USERS : "employs"
    LABORATORIES ||--o{ SUBSCRIPTIONS : "subscribes to"
    LABORATORIES ||--o{ LICENSE_KEYS : "receives"
    LABORATORIES ||--o{ ACTIVATION_ATTEMPTS : "targeted in"
    LABORATORIES ||--o{ EMAIL_LOGS : "addressed to"

    TENANTS ||--o{ LAB_CONTACTS : "isolates via RLS"
    TENANTS ||--o{ LAB_USERS : "isolates via RLS"
    TENANTS ||--o{ SUBSCRIPTIONS : "scopes"
    TENANTS ||--o{ LICENSE_KEYS : "activates"
    TENANTS ||--o{ REFRESH_SESSIONS : "authenticates"

    SUBSCRIPTION_PLANS ||--o{ SUBSCRIPTIONS : "specifies tier"
    SUBSCRIPTION_DURATION_OPTIONS ||--o{ SUBSCRIPTIONS : "specifies duration"
    SUBSCRIPTIONS ||--o{ SUBSCRIPTION_TRANSACTIONS : "billed through"
    SUBSCRIPTIONS ||--o{ SUBSCRIPTION_EVENTS : "logs lifecycle of"
    SUBSCRIPTIONS ||--o{ LICENSE_KEYS : "bound to"

    LICENSE_KEYS ||--o{ ACTIVATION_ATTEMPTS : "monitors"
    LICENSE_KEYS |o--o| LAB_USERS : "redeemed by initial admin"

    PLATFORM_ROLES {
        uuid id PK
        varchar name UK
        varchar description
        jsonb permissions
        boolean is_system
        timestamptz created_at
        timestamptz updated_at
    }

    PLATFORM_ADMINS {
        uuid id PK
        uuid role_id FK
        varchar full_name
        varchar email UK
        varchar password_hash
        varchar mfa_secret
        boolean is_mfa_enabled
        boolean is_active
        timestamptz last_login_at
        timestamptz created_at
        timestamptz updated_at
    }

    LABORATORY_TYPES {
        uuid id PK
        varchar code UK
        varchar name UK
        varchar description
        boolean is_active
        timestamptz created_at
        timestamptz updated_at
    }

    LABORATORIES {
        uuid id PK
        uuid lab_type_id FK
        varchar name
        varchar legal_name
        varchar gst_number
        varchar pan_number
        varchar contact_number
        varchar official_email
        varchar website
        varchar address_line1
        varchar address_line2
        varchar city
        varchar state
        varchar pincode
        varchar country
        varchar status
        timestamptz suspended_at
        varchar suspended_reason
        varchar internal_notes
        timestamptz created_at
        timestamptz updated_at
    }

    TENANTS {
        uuid id PK
        uuid laboratory_id FK,UK
        varchar slug UK
        boolean is_active
        timestamptz created_at
        timestamptz updated_at
    }

    LAB_CONTACTS {
        uuid id PK
        uuid tenant_id FK
        uuid laboratory_id FK
        varchar full_name
        varchar designation
        varchar email
        varchar phone
        boolean is_primary
        timestamptz created_at
        timestamptz updated_at
    }

    LAB_USERS {
        uuid id PK
        uuid tenant_id FK
        uuid laboratory_id FK
        varchar full_name
        varchar email
        varchar normalized_email
        varchar password_hash
        varchar mobile_number
        varchar designation
        varchar role
        boolean is_initial_admin
        boolean is_active
        boolean is_mfa_enabled
        varchar mfa_secret
        timestamptz last_login_at
        timestamptz created_at
        timestamptz updated_at
    }

    SUBSCRIPTION_PLANS {
        uuid id PK
        varchar code UK
        varchar name UK
        varchar description
        numeric base_price_monthly
        boolean is_active
        jsonb features
        timestamptz created_at
        timestamptz updated_at
    }

    SUBSCRIPTION_DURATION_OPTIONS {
        uuid id PK
        varchar code UK
        varchar name UK
        integer months
        numeric discount_percentage
        boolean is_active
        integer sort_order
        timestamptz created_at
        timestamptz updated_at
    }

    SUBSCRIPTIONS {
        uuid id PK
        uuid laboratory_id FK
        uuid tenant_id FK
        uuid plan_id FK
        uuid duration_option_id FK
        integer custom_duration_days
        varchar status
        timestamptz start_date
        timestamptz end_date
        timestamptz activation_deadline
        boolean is_trial
        boolean auto_renew
        varchar internal_notes
        timestamptz created_at
        timestamptz updated_at
    }

    SUBSCRIPTION_TRANSACTIONS {
        uuid id PK
        uuid subscription_id FK
        uuid laboratory_id FK
        varchar transaction_type
        numeric amount
        numeric tax_amount
        numeric discount_amount
        numeric total_amount
        varchar currency
        varchar payment_status
        varchar payment_method
        varchar payment_reference UK
        timestamptz payment_date
        uuid recorded_by_admin_id FK
        varchar notes
        timestamptz created_at
        timestamptz updated_at
    }

    SUBSCRIPTION_EVENTS {
        uuid id PK
        uuid subscription_id FK
        uuid laboratory_id FK
        varchar event_type
        varchar previous_status
        varchar new_status
        timestamptz effective_date
        varchar actor_type
        uuid actor_id
        jsonb metadata
        timestamptz created_at
    }

    LICENSE_KEYS {
        uuid id PK
        uuid laboratory_id FK
        uuid tenant_id FK
        uuid subscription_id FK
        varchar registered_email
        varchar normalized_email
        varchar key_hash UK
        varchar status
        timestamptz issued_at
        timestamptz expires_at
        timestamptz redeemed_at
        uuid redeemed_by_user_id FK
        timestamptz created_at
        timestamptz updated_at
    }

    ACTIVATION_ATTEMPTS {
        uuid id PK
        uuid license_id FK
        uuid laboratory_id FK
        varchar submitted_email
        varchar submitted_key_prefix
        varchar ip_address
        varchar user_agent
        varchar outcome
        varchar failure_reason
        timestamptz created_at
    }

    OTP_CHALLENGES {
        uuid id PK
        varchar email
        varchar otp_code_hash
        varchar purpose
        varchar reference_id
        timestamptz expires_at
        timestamptz consumed_at
        integer attempts_count
        integer max_attempts
        timestamptz created_at
        timestamptz updated_at
    }

    REFRESH_SESSIONS {
        uuid id PK
        varchar user_type
        uuid user_id
        uuid tenant_id
        varchar token_hash UK
        timestamptz expires_at
        boolean is_revoked
        varchar ip_address
        varchar user_agent
        timestamptz created_at
        timestamptz updated_at
    }

    EMAIL_LOGS {
        uuid id PK
        varchar recipient_email
        varchar template_name
        varchar subject
        uuid laboratory_id FK
        uuid tenant_id FK
        varchar status
        varchar provider_message_id
        varchar error_message
        timestamptz sent_at
        integer retry_count
        timestamptz created_at
        timestamptz updated_at
    }

    AUDIT_LOGS {
        uuid id PK
        varchar actor_type
        uuid actor_id
        varchar action
        varchar entity_type
        varchar entity_id
        uuid tenant_id
        uuid laboratory_id
        varchar ip_address
        varchar user_agent
        varchar correlation_id
        jsonb details
        timestamptz created_at
    }
```

---

## 2. Mandatory Architectural Constraints & Enforcement Rules

| Constraint # | Requirement                            | Database Enforcement Mechanism                                                                                                                                                            | Architectural Impact                                                                                                                    |
| :----------- | :------------------------------------- | :---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | :-------------------------------------------------------------------------------------------------------------------------------------- |
| **1**        | **Unique Normalized Activation Email** | Partial Unique Index on `lab_users(normalized_email)` WHERE `is_initial_admin = true`.                                                                                                    | Guarantees that the initial administrator email cannot be reused to activate another laboratory across the platform.                    |
| **2**        | **Unique License Verifier**            | `UNIQUE` constraint on `license_keys(key_hash)`.                                                                                                                                          | Plaintext 16-digit keys are never stored; verifiers (HMAC-SHA256) are guaranteed globally unique.                                       |
| **3**        | **One Tenant Per Laboratory**          | `UNIQUE` constraint on `tenants(laboratory_id)`.                                                                                                                                          | Enforces strict 1:1 binding between the laboratory customer profile and its isolated multi-tenant data space.                           |
| **4**        | **One Redemption & Immutability**      | PostgreSQL Trigger `trg_license_redemption_immutability` executing `check_license_redemption_immutability()`.                                                                             | Rejects any `UPDATE` or `DELETE` on rows where `status = 'REDEEMED'`. Enforces `redeemed_at` and `redeemed_by_user_id` upon redemption. |
| **5**        | **One Initial Activation Identity**    | Partial Unique Index on `lab_users(laboratory_id)` WHERE `is_initial_admin = true`.                                                                                                       | Enforces that each laboratory has exactly one primary administrator user created via license activation.                                |
| **6**        | **No Cascading Deletions**             | All foreign keys to laboratories, tenants, and subscriptions specify `ON DELETE RESTRICT`.                                                                                                | Accidental or malicious deletion of a laboratory is blocked if subscriptions, transactions, or audit records exist.                     |
| **7**        | **Financial & Timestamp Types**        | Money columns defined as `NUMERIC(12, 2)`. Timestamps defined as `TIMESTAMP WITH TIME ZONE` (UTC).                                                                                        | Prevents floating-point rounding errors in billing and ensures global timezone consistency.                                             |
| **8**        | **Status Separation**                  | `laboratories.status` (`PENDING_ACTIVATION`, `ACTIVE`, `SUSPENDED`, `DEACTIVATED`) is independent from `subscriptions.status` (`PENDING`, `ACTIVE`, `EXPIRED`, `CANCELLED`, `SUSPENDED`). | A laboratory can be suspended for administrative reasons while its subscription is technically active, and vice versa.                  |
| **9**        | **Payment Isolation**                  | Zero payment columns on `subscriptions`. All financial transactions reside in `subscription_transactions`.                                                                                | Supports partial payments, multiple installments, adjustments, and refunds without altering subscription validity fields.               |
| **10**       | **Append-Only Auditing**               | PostgreSQL Trigger `prevent_append_only_modification()` attached to `audit_logs` and `subscription_events`.                                                                               | Blocks `UPDATE` and `DELETE` at the database level. `lims_app` has zero mutation privileges on historical audit rows.                   |
| **11**       | **Row-Level Security (RLS)**           | `ALTER TABLE ... ENABLE ROW LEVEL SECURITY` with policies evaluating `current_setting('app.current_tenant_id', true)`.                                                                    | Blocks cross-tenant data leaks at the SQL engine level. Super Admin context (`app.is_super_admin = 'true'`) bypasses tenant scoping.    |
