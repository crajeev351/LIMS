# ROADMAP_MODULE_9 — Billing, Invoicing, Payments, Customer Ledger & GST Management

**Project:** Multi-Tenant SaaS LIMS Platform (Imperium Official)
**Module:** 9 (`L9.1` – `L9.17`)
**Depends On:** Modules 1–8 (Database schema at Alembic head `0023_notification_escalation_pipeline`)
**Spec Reference:** `docs/modules/Module_8_and_9.pdf` (Pages 16–35)
**Related Step 0 Docs:**

- `docs/architecture/workflow-as-built-billing-view.md`
- `docs/architecture/reuse-matrix-module9.md`

---

## 1. Architecture & Scope Boundaries

### 1.1 Modular Monolith Layout

All Module 9 business logic resides inside `apps/api/app/modules/billing/` (with documented, minimal versioned extensions to `catalogues/`, `configuration/`, `customers/`, `inward/`, `access_control/`, `notifications/`, and `infrastructure/`). Every tenant-owned table enforces `tenant_id` NOT NULL + PostgreSQL Row-Level Security (`rls_tenant_isolation`), UTC timestamps, `Decimal(14, 2)` money precision, and server-side derivation of all monetary totals, taxes, balances, and document statuses.

### 1.2 Hard Boundaries

1. **Isolated from Module 1 SaaS Billing**: Platform subscription tables (`subscriptions`, `subscription_transactions`, `subscription_events`) govern Imperium SaaS revenue under `PlatformAdmin` JWT and are **never** linked to or mixed with laboratory customer billing.
2. **Not Full Accounting / Payroll / Statutory Filing**: Basic operational expense tracking (`L9.11`) is included; general ledger journals, statutory GST portal filing (GSTR-1/3B), and payroll are explicitly out of scope.
3. **Zero Static / Hardcoded Business Values**: No GST rate, SAC/HSN code, currency symbol, price, workflow status literal, ageing bucket, payment method, term text, template layout, or threshold appears in Python/TypeScript source. Everything is loaded from DB config tables, `LaboratoryOperationalSettings`, seed JSON files, i18n keys, or metadata APIs; tests use factories and dynamic `seed:demo`.

---

## 2. Architecture & Domain Decisions (For Confirmation)

| #      | Decision Topic                                        | Recommended Default & Design                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                   |
| :----- | :---------------------------------------------------- | :--------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **1**  | **Authoritative Ledger & Derived Balances**           | `customer_ledger_entries` is **append-only** (DB trigger + app role blocks `UPDATE`/`DELETE`). Reversals/adjustments insert new referencing rows. Invoice status (`UNPAID`, `PARTIALLY_PAID`, `PAID`, `OVERDUE`, `CANCELLED`), customer `outstanding_balance`, `overdue_balance`, `advance_balance`, and ageing are **100% derived** from `customer_ledger_entries` + `payment_allocations`, never from editable status fields. Reconciliation test verifies invoice allocations == ledger net. **Posting rules:** Tax Invoice issue = `DEBIT`; Verified Payment / Advance / Credit Note = `CREDIT`; Bounced Payment / Refund / Debit Note = `DEBIT` (or offset adjustment).                   |
| **2**  | **Single Source of Truth for Tax / GST**              | New tenant-editable, effective-dated `tax_configurations`, `tax_components`, `tax_rules`, `hsn_sac_master`, `gstin_validation_rules`, `rounding_rules` become the single tax authority. Module 4 `LaboratoryEnabledTest` migrates to reference `tax_configuration_id` / `hsn_sac_id` cleanly (L9.2). No starter tax rates ship active; sample tax JSON ships inactive (`is_active=false`) for review/activation by the lab's accounting professional.                                                                                                                                                                                                                                          |
| **3**  | **Pricing Extension & 8-Step Precedence**             | Extend Module 4 `catalogues` (`LaboratoryEnabledTest`, `TestPricingRule` + new pricing dimension/surcharge tables) rather than creating a parallel `customer_pricing_rules` store. Single `PricingService` executes the spec's 8 steps in exact deterministic order: (1) lab base price -> (2) customer-specific rate -> (3) contract/section/material rule -> (4) bulk/category discount -> (5) minimum charge floor + additional/collection/transport/urgent/retest/custom surcharges -> (6) Tax Engine -> (7) configured rounding -> (8) immutable `service_pricing_snapshots` stored per line. Later edits never mutate existing snapshots.                                                |
| **4**  | **Billing Trigger & Double-Billing Prevention**       | Lab-configurable `billing_trigger_policies` (`ON_INWARD_ACCEPTED`, `ON_TEST_CONFIRMED`, `ON_TEST_COMPLETED`, `ON_REPORT_RELEASED`, `MANUAL_SELECTION`). `billing_links` enforces partial unique indexes so a billable item (`InwardRequestedTest` / `TestRequestItem` / `TestRecord`) can link to at most **one active non-cancelled tax invoice line** (preserving trace across `QUOTATION -> PROFORMA -> TAX_INVOICE` conversion). Internal lab retests (`TestRecord.is_retest=True`) are non-billable by default unless customer-requested (`RETEST_BILLABLE` flag).                                                                                                                        |
| **5**  | **Document Numbering & Gapless GST Mode**             | Reuse `NumberingService` (`configuration`) with new entity types (`QUOTATION`, `PROFORMA_INVOICE`, `CREDIT_NOTE`, `DEBIT_NOTE`, `EXPENSE`), honoring `LaboratoryOperationalSettings.financial_year_start_month` and optional `section_id` sequences. Enable **GAPLESS mode** for `TAX_INVOICE`, `CREDIT_NOTE`, and `DEBIT_NOTE`: sequence allocation occurs strictly inside the atomic `issue` transaction (`SELECT ... FOR UPDATE`), so rollbacks leave zero gaps, and issued/cancelled numbers are permanently retained (never reused). Draft documents hold temporary `DRAFT-<uuid8>` refs until issue. _Note: Format & series must be validated with a qualified Indian tax professional._ |
| **6**  | **Tax Engine & E-Invoicing / IRN Boundary**           | Supports CGST+SGST, IGST, cess, tax-exempt, nil-rated, export, SEZ/other supply categories, and reverse charge using lab `laboratories.state_code` vs customer/ship-to `state_code` (place of supply). Configurable GSTIN regex + Mod-36 checksum validation, line-level vs invoice-level rounding (with optional round-off line item). E-invoicing/IRN ships as an **adapter interface + test stub only** (`EInvoiceAdapter`), never hardcoded IRP HTTP calls.                                                                                                                                                                                                                                |
| **7**  | **Payment Verification Policy**                       | Configurable `payment_verification_policies` per `(tenant_id, method, threshold_amount)`: e.g. Gateway verified webhook -> auto-`VERIFIED`; Cash/Cheque/NEFT -> `PENDING` until a second authorized verifier confirms (optional second-person rule). Only `VERIFIED` payments post `CREDIT` to ledger; `BOUNCED`/`FAILED` post a new reversal `DEBIT` entry and un-allocate affected invoices. Unique constraint on `(tenant_id, payment_method_code, payment_reference)` blocks duplicates (`idempotency_key` safe retries).                                                                                                                                                                  |
| **8**  | **Payment Allocation Strategy**                       | Supports both manual invoice-by-invoice allocation and configurable auto-allocation (`FIFO_OLDEST_DUE_FIRST` / `FIFO_ISSUE_DATE`). Executed under `SELECT ... FOR UPDATE` row locks on both payment unallocated balance and target invoices so concurrent allocations can never over-allocate. Unallocated payment remainder or pre-invoice payment stays as derived **Customer Advance Credit**, applicable to future invoices.                                                                                                                                                                                                                                                               |
| **9**  | **Payment Gateway Adapter**                           | Provider-agnostic `PaymentGatewayAdapter` interface + `MockPaymentGatewayAdapter` for tests/dev. Per-tenant gateway credentials stored encrypted at rest using existing `Fernet`/vault encryption pattern (`CustomerCrypto` / platform key), redacted from all logs. Verified webhook handler validates HMAC/provider signature + idempotency (`payment_webhook_events`) before marking `VERIFIED`; **never trusts frontend success callbacks**.                                                                                                                                                                                                                                               |
| **10** | **Credit Notes, Debit Notes & Refunds Approval**      | Linked to original `Invoice` / `Payment` with remaining creditable/refundable balance validation (`SUM <= remaining`). Routed through a **shared Generic Approval Engine** (`approval_requests` / `approval_decisions` reusable across refunds, notes, excess discounts, expenses, manual payment verification, period closing) with seeded default segregation rule: `Accountant` may create invoices/notes & record payments, **cannot approve refunds or modify tax rules** (`Accounts Manager` / `Lab Admin` approves). Refunds post to ledger and can credit customer advance balance when configured.                                                                                    |
| **11** | **Customer Credit Policy & Inward Hook**              | `credit_policies` configures `LIMIT_EXCEEDED_ACTION`: `NONE`, `WARN`, or `BLOCK` (or move inward to existing `ON_HOLD` status) evaluated dynamically via M5->M9 interface inside `InwardService.create_inward_entry` & `transition_inward_status`/`record_acceptance_decision`. Current exposure = derived `ledger_outstanding + open_pending_inward_quotes`. Override requires explicit permission (`Billing:override_credit:all`) + mandatory reason + audit entry; exceeding credit limit alerts `Accounts Manager`.                                                                                                                                                                        |
| **12** | **Ageing Buckets & Reminders**                        | `ageing_bucket_definitions` tenant-configurable (seeded with 4 starter buckets: `0–30`, `31–60`, `61–90`, `>90` days; editable). Due dates and overdue days computed in `LaboratoryOperationalSettings.timezone` relative to invoice `due_date`. Reminders & escalation tasks are read-only observers and **never** mutate invoice balances or payment statuses.                                                                                                                                                                                                                                                                                                                               |
| **13** | **Financial Periods & Closing**                       | `financial_periods` generated from `LaboratoryOperationalSettings.financial_year_start_month` (`OPEN`, `CLOSING_PENDING_APPROVAL`, `CLOSED`). Closing/reopening requires approval through the generic approval engine + audit log. A `CLOSED` period blocks issuing/posting with a transaction date inside that period; post-close corrections must post to an open period or use an explicit audited adjustment permission. Monthly closing triggers automated summary generation.                                                                                                                                                                                                            |
| **14** | **Currency & Locale Formatting**                      | Single active laboratory currency derived from `LaboratoryOperationalSettings.currency_code` (and default locale/date format from settings). Multi-currency FX conversion is **not** enabled by default (single lab currency per tenant unless explicitly added later); `Customer.currency` validates against lab currency. All money stored as `Decimal(14,2)` (`Numeric(14,2)`).                                                                                                                                                                                                                                                                                                             |
| **15** | **Opening Balances**                                  | Controlled `opening_balance_entries` workflow for migrating existing customers (`DEBIT` receivable or `CREDIT` advance as of cutover date), gated by approval (`Accounts Manager`/`Lab Admin`), posting atomically into `customer_ledger_entries` with full audit trail.                                                                                                                                                                                                                                                                                                                                                                                                                       |
| **16** | **Role & Permission Visibility Matrix (Seeded Data)** | Extend Module 3 RBAC seed data cleanly: `LAB_ADMIN` (full financial config & monitoring), `ACCOUNTS_MGR` (billing, issue, verify payments, approve refunds/notes/expenses, reports, period close), `ACCOUNTANT` (create drafts, record payments, receipts, expenses; **cannot** approve refunds or edit tax config), `REPORT_MGR` (read-only billing status where authorized — **no payment gating on report release**), `SECTION_HEAD` (read-only section test charges if permitted), `TECHNICIAN` (no financial permissions by default), `VIEWER_AUDITOR` (read-only financial/audit view where authorized).                                                                                 |
| **17** | **Mobile App Scope (7 Screens)**                      | Implement the 7 spec mobile screens on `apps/mobile` (`Accounts Dashboard`, `Invoice List`, `Invoice Details`, `Payment Entry`, `Payment Receipt`, `Customer Outstanding`, `Payment Notifications`). Backend policy `mobile_billing_policy` allows tenants to restrict sensitive operations (`issue_invoice`, `approve_refund`, `edit_tax_config`) to Web-only by default; mobile renders a clear Web-handoff notice when blocked. No unencrypted financial data cached locally.                                                                                                                                                                                                               |
| **18** | **PDF & Shared Cross-Cutting Consolidation**          | Extract shared WeasyPrint PDF renderer (`apps/api/app/infrastructure/pdf/`), shared CSV/XLSX formula-safe exporter (`app/common/exports.py`), shared Generic Approval Engine, and `S3StorageService` `"invoices"`/`"receipts"` categories so Module 8 & Module 9 share one implementation per concern (`docs/architecture/reuse-map.md`).                                                                                                                                                                                                                                                                                                                                                      |
| **19** | **Indian GST Legal & Accounting Review**              | Ship a formal **GST & Accounting Control Mapping** document (`docs/compliance/module9-gst-accounting-controls.md`) documenting invoice fields, gapless numbering, HSN/SAC treatment, tax breakups, credit/debit notes, IRN boundary, and 8-year/statutory retention policies for mandatory sign-off by a qualified Indian Chartered Accountant / Tax Professional before production go-live.                                                                                                                                                                                                                                                                                                   |

---

## 3. Implementation Plan (Parts L9.1 – L9.17)

Each part corresponds to a single focused branch (`feature/L9.<n>-<short-name>`) and PR, strictly executed in order after Step 0 confirmation.

### Part L9.1 — Data Model, Migrations, Reuse Mapping & Immutable Ledger

- **Goal**: Establish `app/modules/billing/` domain models, Alembic migration(s) with RLS & PostgreSQL immutability triggers (`customer_ledger_entries` append-only, issued financial docs immutable), generic `approval_requests`/`approval_decisions`, seed JSONs (`apps/api/data/seeds/module9_*.json`), `docs/architecture/reuse-map.md`, `docs/database/module9-erd.md`, `docs/modules/module9-configuration-catalog.md`, and dynamic metadata endpoints.
- **Dependencies**: Step 0 approval.
- **Tests**: Schema/constraints, RLS isolation, append-only ledger DB trigger failure-then-pass tests, double-billing `billing_links` uniqueness, metadata endpoints, `seed:demo` CLI skeleton.
- **DoD**: Clean `alembic upgrade/downgrade`, zero literals in hardcode audit, duplication check & RLS green.

### Part L9.2 — Tax and GST Configuration Engine

- **Goal**: Build tenant-editable `tax_configurations`, `tax_components`, `tax_rules`, `hsn_sac_master`, `gstin_validation_rules`, `rounding_rules` + `TaxEngineService` (`Decimal`, line/invoice rounding, CGST+SGST/IGST/cess/exempt/nil/export/reverse charge) + `EInvoiceAdapter` stub + migrate Module 4 `LaboratoryEnabledTest` tax fields to reference M9 single source of truth.
- **Dependencies**: L9.1.
- **Tests**: Factory-built tax rule tests across all supply categories, cess, rounding modes, effective dates, GSTIN checksum validation, snapshot immutability, permission gating, audit.
- **DoD**: Single tax truth across M4 & M9, zero tax literals in code, all tax tests green.

### Part L9.3 — Pricing & Charge Calculation

- **Goal**: Extend Module 4 `catalogues` (`PricingService`) for section-wise, material-specific, contract-based rates, bulk discounts, minimum charges, sample collection/transport/urgent/retest/custom charges, 8-step lookup order, `service_pricing_snapshots`, and `billing_trigger_policies` + `billing_links` guard.
- **Dependencies**: L9.1, L9.2.
- **Tests**: Precedence matrix across all 8 steps, effective-date backdating, minimum price floor, snapshot freeze after price changes, billing trigger variants, retest non-billable default, double-billing constraint.
- **DoD**: Single pricing service powering quotes/proformas/invoices cleanly, zero price literals.

### Part L9.4 — Customer Credit Settings & Inward Credit Policy Hook

- **Goal**: Extend Module 5 `customers` (`billing_name`, `state_code`, `credit_period_days_override`, `credit_hold_status`, fix `payment_term_code` update/response), derived credit summary service (`limit`, `outstanding`, `overdue`, `advance`), `InwardService` credit-limit check/override hook, and backend APIs feeding customer profile billing tabs.
- **Dependencies**: L9.1, L9.3.
- **Tests**: Warn vs block vs `ON_HOLD` modes, audited permission-gated override, derived exposure accuracy, customer adapter endpoints, RLS isolation.
- **DoD**: M5 inward hook integrated safely through service interface, tests green.

### Part L9.5 — Financial Numbering & Period Management

- **Goal**: Extend `NumberingService` (`QUOTATION`, `PROFORMA_INVOICE`, `CREDIT_NOTE`, `DEBIT_NOTE`, `EXPENSE`, `settings.financial_year_start_month`, optional `section_id`, strict transactional gapless mode) and implement `financial_periods` (`OPEN`, `CLOSING_PENDING_APPROVAL`, `CLOSED`) gated by the generic approval engine + retention/backup policy hooks.
- **Dependencies**: L9.1.
- **Tests**: 200 concurrent gapless issuances, rollback leaves zero gaps, FY rollover per configured start month, period close blocks posting, audited approval-gated reopen.
- **DoD**: Concurrency & period controls verified, reuse of M4 numbering complete.

### Part L9.6 — Quotations & Proforma Invoices

- **Goal**: Implement `QuotationService` (links inward/test request, expiry tracking, excessive-discount approval, PDF generation & delivery via shared pipelines, convert -> Proforma/Invoice preserving snapshots) and `ProformaInvoiceService` (separate sequence, payment instructions/bank details, mandatory protected `"PROFORMA INVOICE — NOT A TAX INVOICE"` label, no tax-invoice ledger posting).
- **Dependencies**: L9.2, L9.3, L9.5.
- **Tests**: Lifecycle transitions, expiry job, conversion without double billing, protected proforma marking, discount approval, PDF assertions, audit.
- **DoD**: Quotation & proforma APIs + shared PDF outputs green.

### Part L9.7 — Tax Invoices

- **Goal**: Implement draft invoice assembly from inward/test request/test records/completed services/quotation/proforma (`billing_links`), atomic idempotent issuance (gapless number + snapshot freeze + WeasyPrint PDF + S3 checksum + `customer_ledger_entries` `DEBIT` + audit), DB immutability triggers, derived status queries, search/filter, and customer delivery.
- **Dependencies**: L9.2–L9.6.
- **Tests**: Supply category breakups, atomic rollback leaving no number/ledger row, double-issue idempotency, DB/API immutability enforcement, derived status accuracy, concurrency, permission gates.
- **DoD**: Atomic invoice issuance & immutability verified.

### Part L9.8 — Payments, Verification, Allocation, Advances & Receipts

- **Goal**: Implement multi-method payment recording, configurable verification policy (`PENDING -> VERIFIED | FAILED | BOUNCED`), duplicate reference detection + idempotency keys, row-locked manual/FIFO allocation (partial, split, multi-invoice), advance customer credit & application, immutable PDF receipts, and `PaymentGatewayAdapter` + signed idempotent webhook reconciliation + mock gateway.
- **Dependencies**: L9.1, L9.5, L9.7.
- **Tests**: Verification policy variants, unverified excluded from ledger, duplicate ref detection, concurrent allocation lock safety (no over-allocation), cheque bounce reversal, advance retention & reuse, webhook HMAC + replay safety.
- **DoD**: Payment lifecycle, allocation concurrency, and gateway security verified.

### Part L9.9 — Customer Ledger, Outstanding & Collections

- **Goal**: Implement chronological `customer_ledger_entries` statement queries with derived running balance, approved `opening_balance_entries`, downloadable statement PDF & formula-safe Excel export, email statement delivery, configurable ageing buckets in laboratory TZ, collection statuses, follow-up notes, commitment dates, and ledger-to-allocation reconciliation job/assertion.
- **Dependencies**: L9.7, L9.8.
- **Tests**: Running balance across mixed docs/reversals, ageing bucket math across lab TZ, statement PDF/XLSX/email, opening balance approval, reminder read-only safety, full reconciliation test.
- **DoD**: Ledger reconciliation 100% consistent.

### Part L9.10 — Credit Notes, Debit Notes & Refunds

- **Goal**: Implement controlled `CreditNote` & `DebitNote` (tax-engine adjustment, separate sequences, invoice linkage, remaining-balance cap, immutable PDF, ledger credit/debit) and `Refund` workflow (full/partial refunds against verified payments, optional convert-to-credit, approval-engine gated so `Accountant` cannot approve, PDF + audit).
- **Dependencies**: L9.7–L9.9.
- **Tests**: GST adjustments on notes, remaining-balance double-credit prevention, refund approval SoD, ledger effects, `REFUNDED`/`PARTIALLY_REFUNDED` transitions, audit.
- **DoD**: Notes & refunds green.

### Part L9.11 — Expenses & Vendors (Basic Tracking Only)

- **Goal**: Implement `expense_categories`, `vendors`, `expenses` (`NumberingService` expense IDs, attachment policy, optional link to Module 4 `Instrument`, approval thresholds via generic approval engine, explicit boundary docs confirming no GL/payroll).
- **Dependencies**: L9.1, L9.5.
- **Tests**: Category/vendor config, threshold approval variants, equipment link, permission gating, RLS isolation.
- **DoD**: Basic expense tracker verified within strict scope boundary.

### Part L9.12 — Financial Reports, Analytics & Dashboard API

- **Goal**: Implement Accounts Manager dashboard KPIs (in lab TZ/currency) and all 14 configurable financial reports (Sales, Purchase/Expense, Payment, Outstanding, Customer Ledger, Ageing, GST Summary, Credit Note, Debit Note, Refund, Collection, Test Revenue, Section Revenue, Monthly Revenue) with filters, shared PDF/formula-safe Excel exports, async large export support, email dispatch, and indexed performance tuning.
- **Dependencies**: L9.7–L9.11.
- **Tests**: All 14 reports, filter combinations, dashboard-to-ledger reconciliation, permission & export audit, TZ/FY boundaries, benchmark on generated dataset.
- **DoD**: All 14 reports reconcile exactly with ledger/dashboard.

### Part L9.13 — Roles, Security, Retention & Integrity Hardening

- **Goal**: Seed Module 9 permission rows + system role templates (`ACCOUNTS_MGR`, `ACCOUNTANT`, `REPORT_MGR`, `VIEWER_AUDITOR`, updated `LAB_ADMIN`/`SECTION_HEAD`), router-generated endpoint-permission matrix test, rate limiting on payment/webhook/export/statement routes, idempotency enforcement verification, log redaction verification, read-only billing status on M8 reports (no gating), retention/backup policy hooks, and `docs/compliance/module9-gst-accounting-controls.md`.
- **Dependencies**: L9.1–L9.12.
- **Tests**: Security test suite covering all 14 controls from Spec Section 20 + cross-tenant RLS direct-DB tests + audit completeness tests.
- **DoD**: Security & permission matrix 100% green.

### Part L9.14 — Notifications & Automations

- **Goal**: Implement all 13 event automations from Spec Section 19 + Celery Beat tasks (quotation expiry, overdue ageing refresh & reminders, gateway webhook reconciliation, monthly closing summaries) using `task_idempotency_guard`, explicit tenant context, injected clock, and reusable notification templates/channels (in-app, email, configured WhatsApp stub) without ever leaking internal notes or changing balances on reminder.
- **Dependencies**: L9.6–L9.13.
- **Tests**: Every trigger in Spec Sec. 19, Celery task idempotency on replay, simulated clock monthly closing, tenant isolation, customer-facing note stripping.
- **DoD**: All automations idempotent and test-verified.

### Part L9.15 — Web Frontend (22 Pages + Customer Tabs)

- **Goal**: Build shared Web helpers (`formatCurrency`/`formatDate` from settings, `usePermissions()`, reusable `HtmlPdfPreviewFrame`), extend `/lab/customers` with Invoice/Payment/Ledger/Credit tabs, and build all 22 Module 9 web pages cleanly under `(lab)/lab/billing/*` wired to `@lims/api-client`, React Hook Form + Zod, TanStack Query, `DataTable`, `ConfirmationDialog` step-up auth (for issuance/refunds/tax edits/period close), plus Playwright E2E suite driven by `seed:demo`.
- **Dependencies**: L9.1–L9.14.
- **Tests**: `@lims/web` strict `tsc`, ESLint, `next build`, `hardcode_audit.py`, and Playwright E2E full lifecycle tests.
- **DoD**: All 22 pages + customer tabs functional & Playwright E2E green.

### Part L9.16 — Mobile Application Screens (7 Screens)

- **Goal**: Add clean mobile auth session flow (if absent) and implement all 7 Expo mobile billing screens (`Accounts Dashboard`, `Invoice List`, `Invoice Details`, `Payment Entry`, `Payment Receipt`, `Customer Outstanding`, `Payment Notifications`) reusing `mobileApi` and `SecureTokenStorage`, honoring backend `mobile_billing_policy` & permissions (sensitive web-only handoff), idempotency keys on payment entry, expiring receipt links, and zero unencrypted financial cache.
- **Dependencies**: L9.13–L9.15.
- **Tests**: Jest/Expo screen tests, restricted web-only policy tests, offline/idempotency tests, `hardcode_audit.py`.
- **DoD**: All 7 mobile screens verified against real API.

### Part L9.17 — Acceptance Suite, Audits, Load Tests, Docs & Sign-Off

- **Goal**: Implement `apps/api/tests/acceptance/module9/` covering all **31 named acceptance scenarios**, run expanded `hardcode_audit.py` + duplication check across backend/web/mobile/packages, execute load benchmarks (concurrent gapless issuance, concurrent payment allocation, large statements & report exports), complete Module 9 operational runbooks + `module9-acceptance-report.md`, verify `seed:demo` end-to-end, remove any dev-only routes, and run full Modules 1–9 regression.
- **Dependencies**: L9.1–L9.16.
- **DoD**: 31/31 acceptance tests + full M1–M9 regression green, zero critical/high findings, both audits green.

---

## 4. Top 10 Risk Register

| #      | Risk                                                                                                      | Impact   | Mitigation                                                                                                                                                                      |
| :----- | :-------------------------------------------------------------------------------------------------------- | :------- | :------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| **1**  | Concurrency race causing duplicate gaps or lock contention on gapless GST invoice numbers                 | High     | Allocate `INVOICE`/`CREDIT_NOTE`/`DEBIT_NOTE` strictly at final atomic `issue` step (short locked transaction `SELECT ... FOR UPDATE`), keep drafts unnumbered (`DRAFT-...`).   |
| **2**  | Concurrent payment allocations over-allocating one payment or over-paying one invoice                     | High     | Lock both `payments` row and target `invoices` rows in deterministic UUID order (`FOR UPDATE`) and validate DB check constraints + remaining sums before commit.                |
| **3**  | Double billing when converting `Inward -> Quote -> Proforma -> Invoice`                                   | High     | `billing_links` unique partial constraint per source billable entity for active tax invoices + explicit lineage transfer on conversion.                                         |
| **4**  | Editable status/balance drift away from authoritative `customer_ledger_entries`                           | High     | DB triggers block `UPDATE`/`DELETE` on ledger entries & issued docs; all balances/statuses derived dynamically + nightly/CI reconciliation invariant test.                      |
| **5**  | Tax or pricing rule changes retroactively altering issued quotes/proformas/invoices                       | High     | Freeze full `service_pricing_snapshots` and tax breakdown JSON on every issued line item; never recompute historical documents from live master tables.                         |
| **6**  | Payment gateway webhook replay or spoofed frontend payment success                                        | Critical | Reject any client-side "paid" flags; verify provider HMAC signature, record unique provider reference in `payment_webhook_events` + `task_idempotency_guard`.                   |
| **7**  | Floating-point rounding drift across CGST+SGST split vs invoice totals                                    | Medium   | Strict `Decimal` arithmetic (`ROUND_HALF_UP` configurable in `rounding_rules`) end-to-end from DB `Numeric(14,2)` through Pydantic/TS string serialization.                     |
| **8**  | Module 5 customer fields missing `state_code` / `billing_name` causing wrong CGST vs IGST                 | High     | Add & validate state code on `laboratories` and `customers` in L9.1/L9.4 before enabling inter-state/intra-state rules in L9.2.                                                 |
| **9**  | Inadvertent cross-tenant leakage or SaaS subscription leakage in reports/exports                          | Critical | PostgreSQL RLS on 100% of M9 tables, tenant key validation in `S3StorageService`, explicit `set_tenant_context` in Celery tasks, strict schema separation from `subscriptions`. |
| **10** | Hardcoded GST percentages (`18%`), currency symbols (`₹`), or spec example literals leaking into UI/tests | Medium   | Expand `hardcode_audit.py` to `apps/web`, `apps/mobile`, and `packages/`, wire into CI, and generate demo data strictly via dynamic Faker `seed:demo`.                          |

---

## 5. Module 9 Requirements & Test Traceability Matrix

| Spec Section            | Requirement Area                                                                    | Target Part(s)      | Verification Test File(s)                                                                         |
| :---------------------- | :---------------------------------------------------------------------------------- | :------------------ | :------------------------------------------------------------------------------------------------ |
| **Sec. 1, 16**          | Database rules, RLS, immutability, append-only ledger, reuse map                    | L9.1, L9.17         | `tests/module9/test_schema_rls_and_ledger.py`, `test_module9_acceptance.py`                       |
| **Sec. 2, 20**          | Roles, configurable RBAC, SoD (Accountant vs Accounts Mgr), 14 controls             | L9.13, L9.17        | `tests/module9/test_security_and_permissions.py`, `test_module9_acceptance.py`                    |
| **Sec. 3, 15**          | Accounts Dashboard + all 14 financial reports, filters, PDF/Excel/email             | L9.12, L9.15, L9.17 | `tests/module9/test_financial_reports_and_dashboard.py`                                           |
| **Sec. 4**              | Pricing dimensions, 8-step order, immutable snapshots, charge sources               | L9.3, L9.17         | `tests/module9/test_pricing_engine_and_snapshots.py`                                              |
| **Sec. 5, 6**           | Quotations lifecycle/conversion, Proforma protected marking & seq                   | L9.6, L9.17         | `tests/module9/test_quotations_and_proformas.py`                                                  |
| **Sec. 7**              | Tax/GST engine (CGST/SGST/IGST/cess/exempt/nil/export/RCM), HSN/SAC, IRN stub       | L9.2, L9.7, L9.17   | `tests/module9/test_tax_gst_engine.py`, `test_tax_invoices.py`                                    |
| **Sec. 8**              | Gapless financial-year numbering, separate sequences, no edit/delete                | L9.5, L9.7, L9.17   | `tests/module9/test_numbering_and_periods.py`, `test_tax_invoices.py`                             |
| **Sec. 9**              | Payment methods, verification policy, dup ref, partial/multi payments, gateway      | L9.8, L9.17         | `tests/module9/test_payments_allocations_and_gateway.py`                                          |
| **Sec. 10**             | Advance payments/customer credit, credit limit/period/inward warn-restrict hook     | L9.4, L9.8, L9.17   | `tests/module9/test_credit_policy_and_inward_hook.py`, `test_payments_allocations_and_gateway.py` |
| **Sec. 11, 12**         | Customer ledger running balance, statements, configurable ageing, reminders/notes   | L9.9, L9.17         | `tests/module9/test_ledger_ageing_and_collections.py`                                             |
| **Sec. 13**             | Credit notes, debit notes, full/partial refunds with approval & limits              | L9.10, L9.17        | `tests/module9/test_notes_and_refunds.py`                                                         |
| **Sec. 14**             | Vendors, expense categories, basic expense tracking, threshold approval             | L9.11, L9.17        | `tests/module9/test_expenses_and_vendors.py`                                                      |
| **Sec. 17, 19**         | REST API contracts, idempotency, all 13 event automations & Celery tasks            | L9.6–L9.14, L9.17   | `tests/module9/test_notifications_and_automations.py`                                             |
| **Sec. 18 (Web)**       | All 22 web pages + M5 customer billing tabs + step-up auth                          | L9.4, L9.15, L9.17  | Playwright E2E (`apps/web/e2e/module9/*.spec.ts`)                                                 |
| **Sec. 18 (Mobile)**    | All 7 Expo screens + web-only policy restrictions + offline idempotency             | L9.16, L9.17        | `apps/mobile/__tests__/billing/*.test.tsx`                                                        |
| **Sec. 20 #14 & Rules** | Period close/reopen, opening balance, `seed:demo`, hardcode/dup audit, 31 scenarios | L9.5, L9.9, L9.17   | `tests/acceptance/module9/test_module9_scenarios.py`                                              |
