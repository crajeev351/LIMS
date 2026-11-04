# Runbook: Issue Laboratory License Key

## Purpose

This runbook guides Platform Super Administrators through issuing a new 16-digit cryptographic license key to onboard a new laboratory tenant in compliance with Spec Sections 5, 7, and 11.

## Prerequisites

- Active Super Admin credentials with hardware TOTP (MFA) enabled.
- Super Admin portal access at `/super-admin/login`.
- Registered legal entity name, unique lab code, contact email, and operational location.

## Step-by-Step Procedure

### 1. Super Admin Authentication

1. Navigate to `/super-admin/login`.
2. Enter your authorized platform admin email and password.
3. On prompt, enter your 6-digit TOTP authentication code.
4. Verify redirection to `/super-admin/dashboard`.

### 2. Enter Laboratory Details

1. In the sidebar, navigate to **Laboratories** -> **Add Laboratory** (`/super-admin/laboratories/new`).
2. Fill Section 1 (Laboratory Info):
   - Legal Laboratory Name
   - Unique Lab Code (e.g., `APOLLO-METRO`)
   - Primary Contact Email & Telephone
   - Physical Address, City, State, and PIN Code.
3. Click **Next: Admin Setup**.

### 3. Configure Primary Lab Administrator

1. Enter Primary Administrator Full Name.
2. Enter Administrator Email (this email receives the activation key and OTP).
3. Enter Administrator Mobile Number.
4. Click **Next: Subscription**.

### 4. Select Subscription & Duration

1. Select Subscription Tier (`Clinical Enterprise` or `Diagnostic Standard`).
2. Select Subscription Duration (e.g., `12 Months (Annual)`).
3. Set Activation Deadline (Default: 14 days from issuance).
4. Click **Next: Review**.

### 5. Review & Confirm

1. Verify all lab details, administrator contacts, and financial calculations.
2. Click **Confirm & Issue License**.

### 6. Copy-Once Key Handling

1. A modal dialog will appear displaying the raw 16-digit license key formatted in 4-digit groups (e.g., `4829-1736-2058-4197`).
2. **SECURITY NOTICE**: The raw key is displayed **EXACTLY ONCE**. The database only stores an Argon2id / SHA-256 cryptographic hash. It can never be retrieved or re-displayed by the platform.
3. Copy the key or download the encrypted activation receipt.
4. Close the modal. The laboratory status will display as `PENDING_ACTIVATION`.

## Verification & Audit

- Check `/super-admin/audit-logs` to confirm the `CREATE_LABORATORY` and `ISSUE_LICENSE` events are recorded with your actor UUID, timestamp, and target laboratory ID.
- Check the laboratory's **Emails** tab to confirm the activation invitation email was queued in Celery.
