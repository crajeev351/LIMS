# Module 9 — Billing, Invoicing, Payments, Customer Ledger & GST Entity-Relationship Diagram

Migration revision: `0024_module9_billing_schema` (revises `0023_notification_escalation_pipeline`).

## 1. Entity-Relationship Overview

```mermaid
erDiagram
    TENANTS ||--o{ TAX_CONFIGURATIONS : configures
    TAX_CONFIGURATIONS ||--o{ TAX_COMPONENTS : defines
    TAX_CONFIGURATIONS ||--o{ TAX_RULES : defines
    TAX_CONFIGURATIONS ||--o{ HSN_SAC_MASTER : defaults

    CUSTOMERS ||--o{ QUOTATIONS : receives
    CUSTOMERS ||--o{ PROFORMA_INVOICES : receives
    CUSTOMERS ||--o{ INVOICES : billed
    CUSTOMERS ||--o{ PAYMENTS : pays
    CUSTOMERS ||--o{ CUSTOMER_LEDGER_ENTRIES : posts_to
    CUSTOMERS ||--o{ OPENING_BALANCE_ENTRIES : opens_with
    CUSTOMERS ||--o{ COLLECTION_FOLLOW_UP_NOTES : tracked_by

    QUOTATIONS ||--o{ QUOTATION_ITEMS : contains
    QUOTATIONS ||--o{ PROFORMA_INVOICES : converts_to
    QUOTATIONS ||--o{ INVOICES : converts_to

    PROFORMA_INVOICES ||--o{ PROFORMA_INVOICE_ITEMS : contains
    PROFORMA_INVOICES ||--o{ INVOICES : converts_to

    INVOICES ||--o{ INVOICE_ITEMS : contains
    INVOICES ||--o{ CREDIT_NOTES : adjusted_down_by
    INVOICES ||--o{ DEBIT_NOTES : adjusted_up_by

    SERVICE_PRICING_SNAPSHOTS ||--o{ QUOTATION_ITEMS : freezes_rate
    SERVICE_PRICING_SNAPSHOTS ||--o{ PROFORMA_INVOICE_ITEMS : freezes_rate
    SERVICE_PRICING_SNAPSHOTS ||--o{ INVOICE_ITEMS : freezes_rate

    BILLING_LINKS }o--|| QUOTATION_ITEMS : optional_link
    BILLING_LINKS }o--|| PROFORMA_INVOICE_ITEMS : optional_link
    BILLING_LINKS }o--|| INVOICE_ITEMS : unique_active_bill

    PAYMENTS ||--o{ PAYMENT_ALLOCATIONS : settles
    INVOICES ||--o{ PAYMENT_ALLOCATIONS : receives_settlement
    PAYMENTS ||--o| PAYMENT_RECEIPTS : generates
    PAYMENTS ||--o{ REFUNDS : refunded_via

    EXPENSE_CATEGORIES ||--o{ EXPENSES : classifies
    VENDORS ||--o{ EXPENSES : supplies
    APPROVAL_POLICIES ||--o{ APPROVAL_REQUESTS : governs
    APPROVAL_REQUESTS ||--o{ APPROVAL_DECISIONS : logs
```

---

## 2. Database-Enforced Financial Guarantees (`0024_module9_billing_schema`)

1. **Row-Level Security (RLS)**: Enabled across all 47 Module 9 tables (`tenant_id = app.current_tenant_id` or `tenant_id IS NULL` for platform starter templates).
2. **Strict Append-Only Ledger (`customer_ledger_entries`)**:
   - PL/pgSQL trigger `trg_customer_ledger_entries_immutable` rejects every `UPDATE` or `DELETE`.
   - Check constraints `ledger_debit_nonneg`, `ledger_credit_nonneg`, and `ledger_single_side_nonzero` enforce positive single-sided accounting postings.
3. **Immutable Issued Financial Documents & Line Items**:
   - `trg_invoices_locked_immutable`, `trg_credit_notes_locked_immutable`, `trg_debit_notes_locked_immutable`, `trg_payment_receipts_locked_immutable` prevent `UPDATE`/`DELETE` once `is_locked = true` (permitting only controlled first-time PDF/IRN storage attachment or explicit cancellation metadata on `invoices` while keeping every monetary/party/number field immutable).
   - `trg_invoice_items_locked_immutable`, `trg_credit_note_items_locked_immutable`, and `trg_debit_note_items_locked_immutable` prevent line-item `INSERT`/`UPDATE`/`DELETE` when parent `is_locked = true`.
4. **Anti-Double-Billing Partial Unique Guard (`billing_links`)**:
   - Partial unique index `uq_billing_links_active_invoice_source` on `(tenant_id, source_type, source_id) WHERE is_active_invoice_bill = true AND invoice_item_id IS NOT NULL` guarantees at database level that no test/source item can be actively billed twice (even under concurrent API requests).
5. **Payment & Idempotency Guards**:
   - `uq_payments_tenant_method_ref` blocks duplicate `(tenant_id, payment_method_code, payment_reference)` when reference is present.
   - `uq_invoices_tenant_idempotency`, `uq_payments_tenant_idempotency`, `uq_refunds_tenant_idempotency`, and `uq_payment_webhook_provider_event` protect retries.
6. **Monetary Precision**:
   - All money fields use `NUMERIC(14, 2)` (rates/percentages `NUMERIC(5, 2)`, quantities `NUMERIC(12, 3)`). Zero `FLOAT`/`DOUBLE` columns exist anywhere in Module 9.
