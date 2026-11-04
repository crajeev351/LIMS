# Runbook: Recover Primary Laboratory Administrator Email

## Purpose

Procedures for Platform Super Administrators to perform emergency identity recovery when a laboratory director loses access to their registered email address, adhering to Spec Sections 10 and Spec Ambiguity 3.1.

## Security Constraints & Mandates

1. **Never Revives License Keys**: Identity recovery strictly updates the user/tenant administrative email. If a license key was expired or redeemed, it **CANNOT** be reset or revived through recovery.
2. **Re-authentication**: Super Admin must re-authenticate prior to committing the email update.
3. **Dual Notification**: Both the old email address (warning of modification) and the new email address (confirmation with activation/reset link) receive cryptographic email notifications.

## Step-by-Step Procedure

### 1. Verification of Legal Authority

1. Confirm identity of requesting representative against registered legal lab owner documents.
2. Obtain signed authorization from the medical director or laboratory board.

### 2. Execute Admin Email Update

1. Navigate to **Super Admin Portal** -> **Laboratories** -> Select Laboratory (`/super-admin/laboratories/[id]`).
2. Click **Edit Laboratory**.
3. Under **Primary Laboratory Administrator Contact**:
   - Update **Administrator Email** to verified new email.
4. Click **Save Changes**.
5. When prompted, enter Super Admin password to authorize high-privilege credential update.

### 3. Issue Password Reset / Re-activation

1. Trigger **Send Password Reset Link** from the lab's administrator profile.
2. The new administrator receives the tokenized reset link valid for 60 minutes.
3. Laboratory director sets new password at `/lab/forgot-password`.

## Audit & Verification

- Check `/super-admin/audit-logs` for `ADMIN_EMAIL_RECOVERY` containing:
  - Actor ID: Super Admin UUID
  - Target Lab ID: Target laboratory UUID
  - Details: `{"old_email": "old@lab.com", "new_email": "new@lab.com"}`
- Ensure license status in database remains untouched (`REDEEMED` or `EXPIRED`).
