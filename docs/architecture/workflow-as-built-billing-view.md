# As-Built Workflow & Billing Integration View (Modules 1–8)

Generated from direct inspection of `d:\LIMS platform` codebase and live HTTP/ASGI API verification against Alembic head `0023_notification_escalation_pipeline` (`Apex Diagnostic Central Laboratory`, tenant `d52d5cb6-4f31-4f39-8f19-090be57a09f8`).

---

## 1. End-to-End Operational Flow (Observed Code + Live API Probe)

```text
Customer (Module 5)
  └─> InwardEntry [DRAFT -> RECEIVED -> UNDER_REVIEW -> ACCEPTED / PARTIALLY_ACCEPTED | ON_HOLD | REJECTED | CANCELLED]
        └─> InwardItem -> Sample (custody: AVAILABLE_FOR_TESTING -> IN_TESTING -> TESTED_RETAINED -> CONSUMED_DISPOSED)
              └─> InwardRequestedTest [PENDING_SCHEDULING -> SCHEDULED -> IN_PROGRESS -> COMPLETED] (carries quoted_price)
                    └─> TestRequest (Module 6) [PENDING -> UNDER_REVIEW -> CONFIRMED / PARTIALLY_CONFIRMED | ON_HOLD | REJECTED | CANCELLED]
                          └─> TestRequestItem (is_confirmed, is_sample_suitable, quantity_confirmed, inward_requested_test_id)
                                └─> TestRecord [CREATED -> SCHEDULED -> ASSIGNED -> IN_PROGRESS -> COMPLETED | ON_HOLD | CANCELLED] (is_retest flag)
                                      └─> JobCard / JobCardItem [DRAFT -> GENERATED -> ASSIGNED -> ACKNOWLEDGED -> IN_PROGRESS -> COMPLETED]
                                            └─> TestExecution (Module 7) -> DatasheetRecord [DRAFT -> SUBMITTED -> RETURNED_FOR_CORRECTION / APPROVED -> QUALITY_VERIFIED]
                                                  └─> TestReport / TestReportVersion (Module 8) [DRAFT -> PENDING_SIGNATORY -> SIGNED -> PENDING_RELEASE -> RELEASED | REJECTED | WITHDRAWN | SUPERSEDED]
```

### Observed Live API Execution Trace (Step 0 Probe)

- `POST /api/v1/lab/auth/login` (`labadmin@apexlabs.com`): `200 OK`
- `GET /api/v1/lab/settings`: `200 OK` (returns `profile` with `legal_name`, `gst_number`, `pan_number`, `address_line1..`, `state`, `pincode` and `operational_settings` with `timezone`, `currency_code`, `financial_year_start_month`)
- `GET /api/v1/lab/numbering/sequences/INVOICE/preview`: `200 OK` (`APEX/INV/26-27/0001`, `reset_frequency="FINANCIAL_YEAR"`, `current_financial_year="2026-2027"`)
- `POST /api/v1/lab/customers`: `201 Created` (`customer_code="CUST-0005"`, `credit_limit="50000"`, `currency="INR"`, `category="TIER_1_CORPORATE"`)
- `POST /api/v1/lab/catalogue/calculate-quote`: `200 OK` (`master_test_code="TEST-CONC-CUBE"`, `pricing_source="STANDARD_RATE"`, `unit_rate="1500.00"`, `quantity=2`, `subtotal="3000.00"`, `sac_code="998346"`, `gst_rate_percent="18.00"`, `gst_amount="540.00"`, `total_price="3540.00"`)
- `POST /api/v1/lab/inward`: `201 Created` (`inward_number="INW-2026-0002"`, initial status `RECEIVED`)
- `POST /api/v1/lab/inward/{id}/acceptance` (`decision="ACCEPTED"`): `200 OK` (triggers `TestRequestService.create_from_inward`)
- `GET /api/v1/lab/test-requests`, `/api/v1/lab/job-cards`, `/api/v1/lab/datasheets/module8/review-queue?status=ALL`: `200 OK`; Module 8 release/portal workflow verified end-to-end in `tests/module8/test_module8_e2e_and_performance.py`.

---

## 2. Module-by-Module As-Built Findings & Billing Attachment Points

### 2.1 Module 1 — Platform SaaS Billing (`apps/api/app/modules/subscriptions/`)

- **Strict Separation Verified**: `Subscription`, `SubscriptionPlan`, `SubscriptionDurationOption`, `SubscriptionTransaction`, and `SubscriptionEvent` are Platform Super Admin tables (`AUDIENCE_SUPER_ADMIN`, routes `/super-admin/subscriptions`, `/super-admin/payments`, `recorded_by_admin_id -> platform_admins.id`). Laboratory customer billing (Module 9) must **never** read from or write to `subscription_transactions` or mix platform subscription revenue with customer balances.
- Reusable helper pattern observed: `apps/api/app/modules/subscriptions/billing_calculator.py` (`quantize_money`, `compute_derived_payment_status`).

### 2.2 Module 3 — Permissions & Roles (`apps/api/app/modules/access_control/`)

- **Permission Format**: `"{module}:{action}:{scope}"` stored in `permissions`, granted via `roles` -> `role_permissions` and user overrides `user_permissions`, evaluated by `PermissionEngine.get_effective_permissions` (cached in Redis DB 0 as `lims:perm:{membership_id}:{permission_version}`) and enforced via `require_permission(module, action, min_scope)`.
- **Seeded System Role Templates** (`0003_module_2_schema.py:1511-1613`): `LAB_DIRECTOR`, `LAB_ADMIN`, `QUALITY_MGR`, `TECHNICAL_MGR`, `SECTION_HEAD`, `SENIOR_TECH`, `JUNIOR_TECH`, `SAMPLE_RECEIVER`, `BILLING_EXEC`.
- **Gaps / Needed Extensions**:
  - `Accounts Manager`, `Accountant` (distinct from `BILLING_EXEC`), `Report Manager`, and `Viewer/Auditor` are **not** seeded yet.
  - `PermissionModule` (`access_control/enums.py:28-45`) includes `Payments`, `Settings`, `Master Data`, etc., but `0003_module_2_schema.py` seeded `Billing` (`view/create/edit/delete/approve/export`) and `Laboratory Configuration` (`view/edit/configure`) without `Payments` rows. Module 9 must seed granular permission rows cleanly for invoices, payments/verification, refunds, credit/debit notes, tax configuration, pricing, expenses, customer ledger/credit overrides, financial reports, and period close.

### 2.3 Module 4 — Configuration, Numbering & Test Pricing

- **Settings** (`LaboratoryOperationalSettings`, `apps/api/app/modules/configuration/models.py:366-503`):
  - Provides `timezone` (default `'Asia/Kolkata'`), `date_format`, `time_format`, `currency_code` (default `'INR'`), `financial_year_start_month` (default `4`), `custom_settings` (`JSONB`).
  - Lab legal/tax profile sits on `laboratories` (`legal_name`, `gst_number`, `pan_number`, `address_line1..`, `state`, `pincode`). Note: **No lab `state_code`** numeric/GST column exists yet on `laboratories` — only free-text `state`.
- **Numbering Engine** (`NumberingService`, `apps/api/app/modules/configuration/numbering_service.py:88-476`):
  - Entity types already include `INVOICE`, `RECEIPT`, `INWARD`, `SAMPLE`, `TEST_REQUEST`, `TEST_RECORD`, `JOB_CARD`, `WORKSHEET`, `REPORT`, `CUSTOMER`.
  - Uses `INSERT ... ON CONFLICT DO NOTHING` + `SELECT ... FOR UPDATE` inside caller transaction + `await db.flush()` (no internal `commit()`), so failed transactions roll back without consuming numbers. `void_number(...)` logs voided numbers in `voided_number_records` to prevent reuse.
  - **Gaps / Needed Extensions**:
    1. Needs new document types (`QUOTATION`, `PROFORMA_INVOICE`, `CREDIT_NOTE`, `DEBIT_NOTE`, `EXPENSE`, and optional `ADVANCE_RECEIPT` or `RECEIPT`).
    2. Unique constraint `uq_numbering_sequences_tenant_entity` on `(tenant_id, entity_type)` currently blocks multiple section-specific sequences per entity type if section-based numbering is enabled, and `compute_financial_year` ignores `LaboratoryOperationalSettings.financial_year_start_month` (hardcodes April–March).
    3. Needs explicit documented `gapless` / transactional-lock mode guidance for GST tax documents.
- **Test Pricing & Quote Lookup** (`apps/api/app/modules/catalogues/models.py` & `lab_test_service.py:751-824`):
  - `LaboratoryEnabledTest` (`laboratory_enabled_tests`): `standard_price`, `minimum_price`, `sac_code`, `gst_rate_percent`, `section_id`, `is_accredited`, `is_enabled`.
  - `TestPricingRule` (`test_pricing_rules`): `laboratory_enabled_test_id`, `customer_id` (nullable), `rate`, `effective_from`, `effective_to`, `is_active`.
  - `LabTestService.calculate_price_quote`: retrieves `standard_price`, checks active `TestPricingRule` matching `customer_id` and `effective_from <= exec_date <= effective_to`, multiplies by `quantity`, applies flat `gst_rate_percent` (tax-exclusive).
  - **Gaps / Needed Extensions**:
    - Uses `.scalar_one_or_none()` (can crash on overlapping active rules).
    - Does **not** evaluate section-wise, material-specific, contract-based, bulk discount, minimum testing charge, additional/collection/transport/urgent/retest/custom charges, or `CustomerCategoryMaster.discount_rate_default`.
    - Has no `gst_category` / tax rule link (CGST+SGST vs IGST vs cess vs exempt/nil/export/reverse-charge) and no immutable snapshot table (`service_pricing_snapshots`).

### 2.4 Module 5 — Customers & Material Inward

- **Customer Model** (`customers`, `apps/api/app/modules/customers/models.py:147-347`):
  - Existing billing/credit fields: `payment_term_id` (FK `payment_terms`: `ADVANCE`, `NET_15`, `NET_30`, `NET_45`, `NET_60`), `credit_limit` (`Numeric(14,2)`), `currency`, `encrypted_gstin` + `gstin_bidx`, `encrypted_pan` + `pan_bidx`, `billing_address`, `city`, `state`, `postal_code`, `country`, `status` (`ACTIVE`, `ON_HOLD`, `SUSPENDED`, `MERGED_INACTIVE`).
  - `CustomerAddress` supports `BILLING`/`SHIPPING`/`SITE_OFFICE`/`HEAD_OFFICE` with branch GSTIN.
  - **Gaps Observed**:
    - Missing `billing_name` and `state_code` on `customers` / `customer_addresses`.
    - `CustomerService.update_customer` ignores `payment_term_code` from `CustomerUpdateRequest`, and `CustomerResponse` omits `payment_term_id` / `payment_term_code`.
    - **Customer Profile Tabs Check**: Verified `apps/web/app/(lab)/lab/customers/page.tsx` and `apps/web/app/customer/dashboard/page.tsx` have **no** invoice/payment/outstanding placeholder tabs yet; UI customer profile tabs must be added in `/lab/customers` without duplicating customer management pages.
- **Inward Credit-Limit Hook Points** (`apps/api/app/modules/inward/service.py`):
  - `InwardService.create_inward_entry` (`service.py:213-471`) currently checks `customer.is_active` and `MERGED_INACTIVE`, resolves item prices (`valid_test_price_map`), and does **not** enforce credit limits or `ON_HOLD`/`SUSPENDED` customer billing status yet.
  - Secondary state gates exist at `InwardService.transition_inward_status` (`service.py:870-951`) and `record_acceptance_decision` (`service.py:1091-1281`).
  - `inward_statuses.json` already defines `ON_HOLD` (_"Awaiting customer clarification, payment advance, or amended DC"_). `InwardEntry.is_downstream_locked` explicitly anticipates invoice generation.

### 2.5 Modules 6, 7, 8 — Billable Source Items, Approval, PDF, Storage & Delivery

- **Billable Charge Sources**:
  1. `InwardRequestedTest` (`quoted_price`, `priority`: `REGULAR`/`URGENT`/`TAT_CRITICAL`)
  2. `TestRequestItem` (`is_confirmed`, `is_sample_suitable`, `quantity_confirmed`, linked to `inward_requested_test_id`)
  3. `TestRecord` (`is_retest` boolean — essential so internal retests are distinguishable from customer-chargeable retests, status `COMPLETED`)
  4. `DatasheetRecord` (`QUALITY_VERIFIED`) / `TestReport` (`RELEASED`)
  - **Critical Check**: There is currently **no** `billing_links` table or billing status FK tracking whether an `InwardRequestedTest` / `TestRequestItem` / `TestRecord` has already been quoted, proforma-billed, or invoiced.
- **Shared Cross-Cutting Engines Ready for Reuse**:
  - **Workflow State Definitions & Reason Catalogue**: `WorkflowStateDefinition`, `WorkflowTransition`, `ReasonCatalogue` (`apps/api/app/modules/scheduling/models.py`).
  - **Approval Engine**: `FormulaApproval` (`formulas/models.py`) only tracks formula/datasheet entities; `ReportReleaseWorkflowService` implements state + SoD policy checks. Module 9 needs a decoupled subject-generic approval record/service (or extended `WorkflowStateDefinition` + approval table) usable across refunds, credit/debit notes, discounts, expenses, payment verification, and period closing without FK coupling to `datasheet_records`.
  - **PDF Engine**: `ReportGenerationService._render_html` + `_generate_pdf` (WeasyPrint + pure-Python `%PDF-1.4` fallback, Jinja2 templates).
  - **Storage & Signed URLs**: `S3StorageService` (`upload_file`, `download_file`, `generate_presigned_download_url` with `validate_tenant_key_access` and magic-byte validation). Note `ALLOWED_CATEGORIES` in `infrastructure/storage/policy.py` already includes `receipts` and `exports`; needs `"invoices"` (or consolidated billing document categories).
  - **Notifications & Delivery**: `EmailService` (`notifications/email_service.py`), `NotificationEscalationService` (`notifications/escalation_service.py`), Celery `task_idempotency_guard` (`apps/api/app/infrastructure/celery/idempotency.py`), and `ConfigurationAuditService` / `record_audit_log`.
- **Seeding / Demo State**:
  - Baseline scripts (`apps/api/scripts/seed.py`, `seed_demo_accounts.py`, `seed_sample_lab_workflow.py`, `seed_complete_test_run.py`) exist, but there is **no** dynamic `seed:demo` CLI driven by Faker + config cleanly invoking real APIs/services.
