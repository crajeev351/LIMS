# Runbook: Renew Laboratory Subscription

## Purpose

Procedures for Platform Super Administrators to record renewal payments and extend laboratory subscriptions per Spec Sections 6, 8, and 11.

## Prerequisites

- Super Admin login with MFA authenticated session.
- Validated renewal payment confirmation (wire transfer, credit instrument, or cheque receipt).

## Step-by-Step Procedure

### 1. Locate the Expiring or Expired Laboratory

1. Navigate to **Super Admin Portal** -> **Renewals** (`/super-admin/renewals`).
2. Search by laboratory code, name, or filter by:
   - `Expiring Soon (30 Days)`
   - `Expiring Critical (7 Days)`
   - `Expired`
3. Click on the target laboratory name to view the laboratory details page.

### 2. Record Inbound Payment

1. Navigate to the **Payments** tab or open `/super-admin/payments`.
2. Click **Record Payment**.
3. Fill required fields:
   - Laboratory: Select target laboratory.
   - Invoice Reference: Enter invoice number (e.g., `INV-2026-0089`).
   - Amount: Enter gross amount paid.
   - Payment Method: Select `BANK_TRANSFER`, `CREDIT_CARD`, or `CHEQUE`.
   - Payment Date: Effective timestamp of transaction.
4. Submit the payment record.

### 3. Extend Subscription Term

1. Return to the laboratory's **Subscription** tab.
2. Click **Renew Subscription**.
3. Select renewal duration:
   - 12 Months (Annual renewal)
   - 24 Months (Biennial renewal)
   - Custom term (requires executive authorization)
4. Confirm effective date:
   - If current subscription is ACTIVE: New end date = Current end date + Duration.
   - If current subscription is EXPIRED: New end date = Renewal timestamp + Duration.
5. Click **Confirm Renewal**.

## Verification & Post-Checks

- Verify subscription status updates to `ACTIVE`.
- Verify Celery scheduled beat jobs clear any pending expiry reminders.
- Audit log entry `RENEW_SUBSCRIPTION` must appear in `/super-admin/audit-logs` recording old end date, new end date, and recorded transaction UUID.
