# Runbook: Laboratory Suspension and Reactivation

## Purpose

Governs emergency suspension and administrative reactivation of laboratory tenants under Spec Sections 6.3, 10, and 11.

## Grounds for Suspension

- Unpaid delinquent subscription invoices exceeding grace period.
- Clinical malpractice, regulatory sanction, or license invalidation.
- Confirmed credential compromise or persistent anomaly detection.
- Tenant request during facility migration or structural remodeling.

## Step-by-Step Procedure

### Laboratory Suspension

1. Navigate to **Super Admin Portal** -> **Laboratories** (`/super-admin/laboratories`).
2. Search and click on the target laboratory.
3. In the top action bar, click **Suspend Laboratory**.
4. A high-risk confirmation modal will appear:
   - Provide mandatory suspension justification (minimum 10 characters).
   - Enter your Super Admin account password to re-authenticate the privileged action.
5. Click **Confirm Suspension**.

### System Actions upon Suspension

- Laboratory `is_active` set to `false`, status set to `SUSPENDED`.
- Active JWT access tokens and refresh tokens for all laboratory users are immediately revoked via Redis denylist.
- Any attempt by laboratory personnel to access laboratory routes redirects to `/lab/suspended`.
- Data is strictly preserved (PostgreSQL Row-Level Security ensures no data is deleted or purged).
- Immutable audit entry `SUSPEND_LABORATORY` is written with actor ID, reason, and timestamp.

---

### Laboratory Reactivation

1. Navigate to the suspended laboratory's detail view (`/super-admin/laboratories/[id]`).
2. In the top action bar, click **Reactivate Laboratory**.
3. Complete confirmation modal:
   - Provide reactivation reason (e.g., "Arrears resolved via invoice wire reference #WR-9821").
   - Enter Super Admin password.
4. Click **Confirm Reactivation**.

### System Actions upon Reactivation

- Laboratory `is_active` set to `true`, status set to `ACTIVE`.
- Laboratory users can log in again at `/lab/login`.
- Audit entry `REACTIVATE_LABORATORY` is recorded.
