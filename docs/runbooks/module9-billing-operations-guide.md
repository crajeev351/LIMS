# Module 9 Billing, GST & Financial Operations Runbook

Covers day-to-day workflows, administrator controls, GST regime governance, payment reconciliation, financial period closing, and troubleshooting for **Accounts Clerks / Accountants**, **Accounts Managers**, **Lab Directors / Admins**, **Auditors**, and **Platform Operations**.

---

## 1. End-to-End Billing & Collections Workflow (Web `/lab/billing` & Mobile)

### 1.1 Pricing & Customer Credit Controls

- **Service Pricing (`/lab/billing/pricing` & `/lab/billing/customer-pricing`):** Configure tenant test rate cards (`CUSTOMER_RATE`, `CONTRACT_RATE`, `SECTION_RATE`, `MATERIAL_RATE`, `BULK_DISCOUNT`, `CATEGORY_DISCOUNT`) and extra charges (`SAMPLE_COLLECTION`, `URGENT_TESTING`, `ADDITIONAL_SERVICE`, `RETESTING`). Once quoted, proforma'd, or billed, rates lock into immutable `service_pricing_snapshots`.
- **Customer Billing & Credit Tabs (`/lab/customers` & `/lab/customers/[id]`):** Manage customer GSTIN, billing address, `payment_term_code`, `credit_limit`, `credit_period_days_override`, and view real-time **Invoices**, **Payments**, **Ledger Statement**, and **Credit Controls**.
- **Inward Credit Policy Hook (`/lab/inward`):** When derived exposure (`ledger_outstanding + open_pending_inward_value`) exceeds `credit_limit`, `credit_policies` enforces `WARN`, `MOVE_TO_ON_HOLD`, or `BLOCK` cleanly. Authorized Managers can execute audited overrides with mandatory reason logging.

> [!IMPORTANT] > **ISO/IEC 17025 Non-Payment-Gating Rule:** Overdue receivables or customer `ON_HOLD` status apply ONLY to commercial intake/inward checks. Released Module 8 technical test reports are **NEVER** payment-gated.

### 1.2 Quotations & Proforma Invoices

1. **Quotations (`/lab/billing/quotations` & `/lab/billing/quotations/[id]`):**
   - Discounts exceeding configured thresholds route automatically to `QUOTATION_DISCOUNT` approval (maker-checker enforced).
   - Lifecycle: `DRAFT -> SENT -> ACCEPTED -> CONVERTED` (`PROFORMA_INVOICE` or `TAX_INVOICE`) or `EXPIRED`.
2. **Proforma Invoices (`/lab/billing/proformas`):**
   - Uses a separate sequence (`PROFORMA_INVOICE`), carries the mandatory protected notice (`PROFORMA INVOICE — NOT A TAX INVOICE`), and **never** posts ledger/revenue rows.

### 1.3 Tax Invoices & Gapless FY Numbering

1. **Creation (`/lab/billing/invoices/new`):** Select unbilled completed tests (`/api/v1/lab/billing/pricing/billable-items`) or custom items. Drafts receive temporary `DRAFT-...` identifiers; double-billing completed tests is blocked by unique `billing_links`.
2. **Atomic Issuance (`/lab/billing/invoices/[id]`):** Confirm step-up modal -> allocates gapless fiscal-year number (`NumberingService` `SELECT ... FOR UPDATE`), locks row (`is_locked=True` enforced by DB triggers), generates SHA-256 PDF, and appends `DEBIT` to `customer_ledger_entries`.
3. **Cancellation:** Issued tax invoices cannot be edited or deleted. Use authorized cancellation with mandatory reason (`INVOICE_CANCEL`) to post a reversing ledger entry cleanly.

### 1.4 Payments, Verification, Advances & Gateway Webhooks

- **Record Payment (`/lab/billing/payments/new`):** Supports partial, full, multi-invoice FIFO, and advance payments. Non-cash instruments (`NEFT`, `CHEQUE`) require bank/cheque instrument fields.
- **Verification Queue (`/lab/billing/payments/verification`):** Honors `payment_verification_policies` (second-person SoD where configured). Only `VERIFIED` payments can be allocated (`POST .../allocate`).
- **Gateway Webhooks (`POST /api/v1/lab/billing/payments/webhooks/{provider_code}`):** Verifies HMAC-SHA256 `X-Webhook-Signature`, enforces `provider_event_id` replay idempotency, and never trusts client callbacks alone.
- **Dishonour / Bounces (`POST .../bounce`):** Reverses allocations cleanly, restores invoice `outstanding_amount`, and sends `PAYMENT_FAILED_OR_BOUNCED` notifications.

### 1.5 Credit Notes, Debit Notes, Refunds & Basic Expenses

- **Credit & Debit Notes (`/lab/billing/credit-notes`, `/lab/billing/debit-notes`):** Linked to original issued invoices, recompute GST proportionally using original invoice tax rules, require `CREDIT_NOTE` / `DEBIT_NOTE` reason catalogue entries & manager approval before allocating gapless numbers and updating ledger.
- **Refunds (`/lab/billing/refunds`):** Permitted only on `VERIFIED` / `PARTIALLY_REFUNDED` unallocated or advance balances; requires approval + attachment key before processing.
- **Vendors & Basic Expenses (`/lab/billing/vendors`, `/lab/billing/expenses`):** Scope-bounded operational expense register with vendor registry and `expense_approval_policies` limits (explicitly excludes full GL, AP/AR sub-ledgers, payroll, and statutory tax filings).

---

## 2. Tax / GST Regime & Financial Period Governance

### 2.1 GST Configuration (`/lab/billing/gst-configuration`)

- Starter GST profiles ship strictly **INACTIVE** (`is_active=false`). A qualified Accounts Manager / tax advisor must review rates, HSN/SAC mappings, and rounding rules (`LINE_LEVEL` vs `INVOICE_LEVEL`) and activate via `POST /tax/configurations/{id}/activate`.
- Active tax versions are immutable; rate changes require cloning a new version (`POST /tax/configurations/{id}/versions`) with an effective date so historical invoices preserve past rates accurately.
- Supports `INTRA_STATE` (CGST+SGST), `INTER_STATE` (IGST), `CESS`, `EXEMPT`, `NIL_RATED`, `EXPORT`, `SEZ`, and `REVERSE_CHARGE`, plus Mod-36 GSTIN checksum validation.

### 2.2 Financial Period Close, Reopen & Retention (`/lab/billing/audit-history`)

- Generate monthly fiscal periods aligned to `LaboratoryOperationalSettings.financial_year_start_month`.
- Closing a period requires `BILLING:configure` request + distinct `BILLING:approve` decision and blocks backdated financial mutations inside closed dates.
- Reopening a `CLOSED` period requires `LAB_DIRECTOR` authorization and mandatory justification persisted to `ConfigurationAuditLog`.

---

## 3. Financial Reports, Exports & Mobile App

- **Accounts Dashboard & 14 Reports (`/lab/billing`, `/lab/billing/reports`):** Execute all 14 configurable financial reports (`SALES_REGISTER` through `MONTHLY_REVENUE_REPORT`) with lab timezone/FY alignment, formula-safe CSV/XLSX exports (CWE-1236 neutralized), PDF exports, and audited email dispatch (`BILLING:export`).
- **Mobile App (`apps/mobile/app/billing/`):** Provides 7 read/field workflows (`Accounts Dashboard`, `Invoice List`, `Invoice Details`, `Payment Entry`, `Payment Receipt`, `Customer Outstanding`, `Payment Notifications`). Sensitive operations (invoice issuance, GST config, refund approvals, credit/debit notes, period closing) are restricted by `GET /metadata/mobile-policy` with explicit web-portal handoff notices.

---

## 4. Background Automation & Celery Operations

- **Celery Beat Tasks (`apps/api/app/infrastructure/celery/app.py`):**
  - `billing.check_quotation_expiries`: Warns expiring quotations and expires past-validity `SENT` quotes.
  - `billing.send_overdue_reminders`: Dispatches read-only overdue reminders per ageing cooldown policy without mutating balances.
  - `billing.reconcile_gateway_webhooks`: Flags stalled/unmatched webhook payloads for manual review.
  - `billing.send_monthly_closing_summary`: Sends idempotent monthly billing/collection/expense summaries to Accounts Managers.
- **Verification & Audits:**
  - Run `pnpm audit:hardcode` (`infrastructure/scripts/hardcode_audit.py`) and `pnpm audit:duplication` (`infrastructure/scripts/duplication_check.py`) in CI on every commit.
  - Run `pnpm seed:demo` (`apps/api/scripts/seed_demo.py`) for zero-literal dynamic demo customers, quotations, proformas, invoices, payments, and expenses across active labs.
