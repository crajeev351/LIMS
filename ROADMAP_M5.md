# Imperium LIMS — Module 5 Execution Roadmap & Audit

## Customer Management & Material Inward Management

**Document Version:** 1.0.0
**Status:** STEP 0 AUDIT COMPLETE — PENDING "GO" APPROVAL
**Branch:** `module5/roadmap-init`
**Specification:** `docs/modules/Module_4_and_5.pdf` (Pages 18–33)
**Target Module:** Module 5 — Customer Management & Material Inward Management

---

## 1. Executive Architecture Summary

Module 5 marks the beginning of active laboratory operational workflows. After establishing tenant infrastructure, user access control, and laboratory configuration (Modules 0–4), Module 5 establishes the authoritative chain of custody for all materials entering the laboratory facility.

```
+-------------------------------------------------------------------------------------------------+
|                                 MODULE 5 ARCHITECTURAL TOPOLOGY                                 |
+-------------------------------------------------------------------------------------------------+
                                                  |
                     +----------------------------+----------------------------+
                     |                                                         |
                     v                                                         v
         +-----------------------+                                 +-----------------------+
         |  CUSTOMER SUBSYSTEM   |                                 |   INWARD SUBSYSTEM    |
         +-----------------------+                                 +-----------------------+
         | • Profile & Addresses |                                 | • Inward Transaction  |
         | • Encrypted GSTIN/PAN |                                 | • Material Line Items |
         | • Blind Index Search  |                                 | • Individual Samples  |
         | • Duplicate Detection |                                 | • Enabled Test Select |
         | • Controlled Merge    |                                 | • Condition & Damage  |
         | • Excel Import/Export |                                 | • Formal Acceptance   |
         +-----------------------+                                 +-----------------------+
                     |                                                         |
                     +----------------------------+----------------------------+
                                                  |
                                                  v
                                      +-----------------------+
                                      |   SAMPLE TRACEABILITY |
                                      +-----------------------+
                                      | • Opaque QR Tokens    |
                                      | • Atomic Numbering    |
                                      | • Barcode Printing    |
                                      | • Thermal & A4 Labels |
                                      | • Print/Reprint Audit |
                                      | • Physical Custody    |
                                      +-----------------------+
```

### Core Architecture Invariants:

1. **Four-Tier Relational Hierarchy**: A customer has many inward entries; an inward transaction contains multiple material line items; each line item breaks down into individual physical samples/specimens; each sample references enabled tests. An inward transaction is **never** modeled as a single indivisible sample.
2. **Strict Status Decoupling**: Three completely independent status dimensions are maintained across distinct database entities:
   - `InwardEntry.status`: Transactional receipt & acceptance lifecycle (`DRAFT`, `RECEIVED`, `UNDER_REVIEW`, `ACCEPTED`, `PARTIALLY_ACCEPTED`, `REJECTED`, `ON_HOLD`, `CANCELLED`).
   - `Sample.operational_status`: Physical custody state (`AVAILABLE_FOR_TESTING`, `IN_TESTING`, `TESTED_RETAINED`, `CONSUMED_DISPOSED`, `RETURNED_TO_CUSTOMER`).
   - `InwardRequestedTest.status`: Analytical testing progress owned by downstream modules (`PENDING_SCHEDULING`, `SCHEDULED`, `IN_PROGRESS`, `COMPLETED`).
3. **Sensitive Field Encryption with Blind Indexes**: Confidential customer financial identifiers (GSTIN, PAN, mobile number, credit limit) are encrypted at rest using AES-256-GCM. Exact-match searchability is preserved through HMAC-SHA256 blind indexes (`gstin_bidx`, `pan_bidx`, `mobile_bidx`). Display is masked unless granted elevated permission.
4. **Historical Reference Preservation on Merge**: When duplicate customers are merged, original foreign key relationships on historical inward records, sample certificates, and financial ledgers are permanently preserved. Merged records are soft-redirected to the survivor entity; zero silent mutation of historical records.
5. **Atomic, Concurrency-Safe Document Numbering**: Customer IDs (`CUST-2026-0001`), Inward Numbers (`INW-2026-0001`), and Sample Identifiers (`INW-2026-0001-01`) are generated via PostgreSQL row-level locks (`SELECT ... FOR UPDATE`) in the existing Module 4 `NumberingService`. Zero collisions, zero sequence gaps, and voided numbers are never recycled.
6. **Opaque QR Code Security**: Physical labels encode high-entropy opaque random tokens (`qr_token`), never sequential IDs or customer PII. Server-side token resolution enforces multi-tenant authentication and authorization.
7. **Downstream-Use Immutability & Controlled Amendments**: Once material inward records are referenced by downstream job cards, worksheets, or test reports, direct record mutation is strictly locked. Amendments require formal change-request justifications, authorization, and versioned audit snapshots.
8. **Rule 2 Non-Negotiable Compliance**: Zero hardcoded option lists, delivery modes, rejection reasons, payment terms, or status labels in application code. All dropdown options and operational states are database-backed and served dynamically via metadata APIs.

---

## 2. Coverage Matrix (Parts 5.1 to 5.13)

| Part ID  | PDF Section & Scope                                                                                                            | Existing Repository Artifacts                                                        | Status      | Planned Action & Extension                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                               |
| :------- | :----------------------------------------------------------------------------------------------------------------------------- | :----------------------------------------------------------------------------------- | :---------- | :------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **5.1**  | **Data Model, RLS, Migrations, Seeds**<br>Customers, inward, items, samples, tests, acceptance, labels, history                | Models in `catalogues`, `configuration`, `users`. Numbering supports `SAMPLE`.       | **MISSING** | Create dedicated module `apps/api/app/modules/customers/` and `apps/api/app/modules/inward/`. Implement 17 entities: `Customer`, `CustomerContact`, `CustomerAddress`, `CustomerDocument`, `CustomerNote`, `MaterialCategory`, `InwardEntry`, `InwardItem`, `Sample`, `SampleIdentifier`, `InwardRequestedTest`, `InwardAcceptanceRecord`, `SampleAttachment`, `SampleLabel`, `InwardStatusHistory`, `CustomerMergeHistory`, `CustomerActivityLog`. Seed data for customer types, delivery modes, rejection reasons, inward statuses, material categories. Additive migration `0009_module_5_schema.py`. |
| **5.2**  | **Customer Core**<br>Add/edit/view profile, tax/billing, blind index search, duplicate detection                               | `TestPricingRule.customer_id` exists in `catalogues`.                                | **MISSING** | Implement `CustomerService` and router `/api/v1/lab/customers`. AES-256 field encryption + HMAC blind index. Multi-signal duplicate scoring (GSTIN, PAN, mobile, email, name similarity). Deactivation stops new transactions while keeping history. Customer dashboard data aggregation provider.                                                                                                                                                                                                                                                                                                       |
| **5.3**  | **Customer Documents, Import/Export, Controlled Merge**<br>File upload, malware hook, Excel template & dry-run, merge survivor | S3 private storage service in `app/infrastructure/storage/`.                         | **MISSING** | Implement customer document upload with size/type validation and virus scan hook. Excel import pipeline with two-step validation: dry-run inspection returning per-row errors followed by transactional commit. CSV/Excel injection sanitization. Controlled merge workflow preserving historical inward links.                                                                                                                                                                                                                                                                                          |
| **5.4**  | **Material Inward Core**<br>Multi-line inward, items, samples, enabled test catalogue binding, atomic numbering                | `NumberingService` in `configuration/numbering_service.py`, `LaboratoryEnabledTest`. | **MISSING** | Implement `InwardService` and router `/api/v1/lab/inward`. Multi-item, multi-sample hierarchy. Validates that requested tests exist in tenant's enabled test catalogue. Atomic inward and sample ID generation via row locks. Received-by locked to session identity.                                                                                                                                                                                                                                                                                                                                    |
| **5.5**  | **Inward & Sample Status Management**<br>Status transitions, history log, sample operational status decoupling                 | Status models in `access_control`.                                                   | **MISSING** | Implement data-driven inward state machine (`DRAFT`, `RECEIVED`, `UNDER_REVIEW`, `ACCEPTED`, `PARTIALLY_ACCEPTED`, `REJECTED`, `ON_HOLD`, `CANCELLED`). Record `InwardStatusHistory` on every transition. Separate physical `Sample.operational_status` from `InwardEntry.status` and future testing status.                                                                                                                                                                                                                                                                                             |
| **5.6**  | **Acceptance & Rejection Workflow**<br>Sample condition, rejection reasons, partial acceptance, evidence photos                | S3 upload pipeline, `ConfigurationAuditService`.                                     | **MISSING** | Implement `/inward/{id}/submit`, `/accept`, `/reject`, `/cancel`. Partial acceptance with quantity reconciliation (`accepted_qty + rejected_qty == received_qty`). Mandatory rejection reasons and photo uploads. Optional segregation of duties (creator cannot accept).                                                                                                                                                                                                                                                                                                                                |
| **5.7**  | **Samples, QR/Barcode & Label Printing**<br>Opaque QR token, printable labels, A4 & thermal templates, reprint audit           | PDF generation service, S3 bucket storage.                                           | **MISSING** | Generate cryptographic opaque QR tokens (`sample_identifiers.qr_token`). Thermal (2"x1", 4"x2") and A4 (24-up, 12-up) label rendering using headless PDF generator. Log every print and reprint in `sample_labels` with reason. Public token resolution route restricted to authenticated tenant staff.                                                                                                                                                                                                                                                                                                  |
| **5.8**  | **Inward Register, Search & Detail Page**<br>Server-side pagination, multi-criteria search, blind index queries, detail view   | `DataTable` component, filtering utilities in web.                                   | **MISSING** | Implement `/api/v1/lab/inward-register`, `/api/v1/lab/inward-search`, `/api/v1/lab/sample-search`. Blind index search for customer mobile/GSTIN. Comprehensive inward detail view aggregating receiving info, material items, samples, tests, audit trail, and attachments. Register export endpoint with masking.                                                                                                                                                                                                                                                                                       |
| **5.9**  | **Permissions & Employee Access**<br>RBAC integration, "Assigned" scope query filters, reception/tech gates                    | Role/permission engine in `access_control` (OWN, ASSIGNED, SECTION, ALL).            | **PARTIAL** | Register Module 5 permissions (`CUSTOMERS_VIEW`, `CUSTOMERS_CREATE`, `CUSTOMERS_EDIT`, `CUSTOMERS_MERGE`, `CUSTOMERS_EXPORT`, `INWARD_VIEW`, `INWARD_CREATE`, `INWARD_EDIT`, `INWARD_ACCEPT`, `INWARD_REJECT`, `INWARD_CANCEL`, `LABELS_PRINT`, `INWARD_EXPORT`). Enforce `ASSIGNED` scope filtering based on `user_section_assignments`.                                                                                                                                                                                                                                                                |
| **5.10** | **Security & Compliance**<br>Field encryption, malware scanning, signed URLs, immutable audit, downstream freeze               | S3 storage, RLS kernel context, audit helper.                                        | **PARTIAL** | Implement AES-256 field encryption service. Content-sniffing file validator and malware scanner integration. Downstream-use detector and controlled amendment workflow (`inward_amendments`) preventing silent history rewrites. Immutable append-only audit trigger on inward and sample tables.                                                                                                                                                                                                                                                                                                        |
| **5.11** | **Automations & Notifications**<br>Numbering triggers, QR generation, customer acknowledgement, acceptance alerts              | Celery background worker, notification service.                                      | **PARTIAL** | Scheduled Celery tasks for scheduled inward register exports. Event-driven triggers for customer acknowledgement generation, internal acceptance alerts, and rejection notices. Sanitize customer-facing templates to strictly exclude internal technical remarks.                                                                                                                                                                                                                                                                                                                                       |
| **5.12** | **Frontend Consoles**<br>Customer console (9 views), Inward console (12 views), touch-friendly tablet counter                  | Enterprise Pure White layout, Tailwind CSS, TanStack Query.                          | **MISSING** | Build Customer views (`/lab/customers`, `/new`, `/[id]`, `/history`, `/import`, `/duplicate-review`) and Inward views (`/lab/inward`, `/new`, `/[id]`, `/register`, `/acceptance`, `/labels`, `/samples/[id]`). Touch-friendly counter entry interface with camera capture and barcode scanner support.                                                                                                                                                                                                                                                                                                  |
| **5.13** | **Acceptance Tests, Security Review, Docs**<br>End-to-end acceptance suite, CI hardcode audit, configuration catalogue update  | Acceptance test patterns in `tests/acceptance/`, `hardcode_audit.py`.                | **MISSING** | Create `tests/module5/` suite covering all 16 PDF specification sections (duplicate detection, merge preservation, multi-line inward, 200 concurrent allocations, QR opacity, reprint logging, downstream amendments, cross-tenant isolation). Update `CONFIGURATION_CATALOGUE.md`.                                                                                                                                                                                                                                                                                                                      |

---

## 3. Spec Decisions & Architectural Proposals

The following 10 architectural decisions have been designed to resolve spec ambiguities with robust, enterprise-grade defaults:

### Decision 1: Sensitive Field Encryption and Searchable Blind Indexing

- **Spec Context:** PDF Section 16 Requirement 3 mandates encryption for sensitive stored information (GSTIN, PAN, primary mobile number, official email, credit limit).
- **Recommended Default:**
  1. **Storage Encryption**: AES-256-GCM authenticated encryption at rest using the application's secure master key. Stored in database columns: `encrypted_gstin`, `encrypted_pan`, `encrypted_mobile`, `encrypted_email`.
  2. **Blind Index for Search**: Compute HMAC-SHA256 of normalized values (`gstin.strip().upper()`, `mobile.strip()`) with a dedicated tenant-isolated blind index pepper. Stored in indexed columns: `gstin_bidx`, `pan_bidx`, `mobile_bidx`, `email_bidx`. Search queries compute the HMAC of the user's input and perform exact index lookups.
  3. **Display Masking**: API serializes masked representations by default (e.g. `27AAAAA****1Z5`, `+91 ******7112`) unless the calling session possesses the explicit `customers:view_sensitive` permission grant.

### Decision 2: Duplicate-Detection Scoring Algorithm and Review Workflow

- **Spec Context:** PDF Section 3 & Section 15 require detecting potential duplicate customers using GSTIN, email, mobile number, company name, and PAN without automatic merging.
- **Recommended Default:**
  1. **Weighted Match Scoring Engine**:
     - Exact match on GSTIN (active tenant scope): **100 points** (Definite match)
     - Exact match on PAN: **90 points**
     - Exact match on Primary Mobile (blind index): **80 points**
     - Exact match on Official Email: **75 points**
     - Fuzzy match on Normalized Name (Levenshtein distance / trigram similarity >= 0.85): **50 points**
  2. **Thresholds & Gates**:
     - Score >= 75: High confidence duplicate warning.
     - Score 50–74: Potential match advisory.
  3. **Workflow Options**:
     - `POST /api/v1/lab/customers` returns candidate matches if score >= 50.
     - User can select an existing matched customer, or choose "Create Anyway" by supplying a mandatory written justification (`override_reason`) logged in `customer_activity_logs`.

### Decision 3: Customer Merge Semantics and Historical Reference Preservation

- **Spec Context:** PDF Section 3 mandates controlled duplicate merging while strictly preserving original customer references and audit trails on historical inward entries, reports, and invoices.
- **Recommended Default:**
  1. **Survivor Selection & Soft Aliasing**:
     - User selects `survivor_customer_id` (record that remains operational) and `absorbed_customer_id`.
     - Field-level resolution: User selects which contact details, addresses, and credit limits survive.
  2. **Historical Integrity Rule**:
     - Existing historical inward entries, samples, test reports, and invoices permanently retain `customer_id = absorbed_customer_id`! They are **never** silently mutated or repointed in historical tables.
     - `absorbed_customer_id` is updated to `status = MERGED_INACTIVE`, `merged_into_customer_id = survivor_customer_id`.
     - Customer profile and ledger views dynamically aggregate transactions from both `survivor_customer_id` and any customers merged into it.
     - A full before/after snapshot is recorded in `customer_merge_history`. Merges are irreversible by standard users; platform admin snapshot rollback only.

### Decision 4: Excel Customer Import Pipeline

- **Spec Context:** PDF Section 3 allows bulk customer import through Excel.
- **Recommended Default:**
  1. Supports `.xlsx` and `.csv` files up to 5,000 rows / 10MB per batch.
  2. **Two-Stage Transactional Flow**:
     - Stage 1 (`POST /api/v1/lab/customers/import/dry-run`): Validates file headers, row data types, GSTIN/PAN/email formatting, and computes duplicate scores against the live database without committing. Returns:
       `{total_rows, valid_rows, error_rows, errors: [{row: 5, field: "gstin", message: "Invalid format"}], duplicate_warnings: [...]}`.
     - Stage 2 (`POST /api/v1/lab/customers/import/commit`): Commits validated rows in a single atomic database transaction, allocating sequential Customer IDs from the Module 4 numbering engine.
  3. **Security**: Sanitize export files against CSV formula injection (`=`, `+`, `-`, `@`). Disallow macro-enabled `.xlsm` files.

### Decision 5: The Three Decoupled Status Lifecycles

- **Spec Context:** PDF Section 8: "Inward status and testing status must remain separate. Do not use a single status field to represent the complete lifecycle of every sample."
- **Recommended Default:** Enforce three distinct status dimensions:
  1. `InwardEntry.status`: `DRAFT`, `RECEIVED`, `UNDER_REVIEW`, `ACCEPTED`, `PARTIALLY_ACCEPTED`, `REJECTED`, `ON_HOLD`, `CANCELLED`.
  2. `Sample.operational_status`: `AVAILABLE_FOR_TESTING`, `IN_TESTING`, `TESTED_RETAINED`, `CONSUMED_DISPOSED`, `RETURNED_TO_CUSTOMER`.
  3. `InwardRequestedTest.status`: `PENDING_SCHEDULING`, `SCHEDULED`, `IN_PROGRESS`, `COMPLETED` (ready for Modules 6+).
  - Inward status is derived from item decisions: if all accepted -> `ACCEPTED`; if mixed -> `PARTIALLY_ACCEPTED`; if all rejected -> `REJECTED`.
  - Sample operational status transitions independently as physical specimens move through testing benches without mutating the immutable inward receipt record.

### Decision 6: Downstream-Use Protection and Controlled Amendments

- **Spec Context:** PDF Section 16: "If an inward record has already been used by downstream operations, changes should be restricted and handled through controlled amendments rather than silently rewriting its history."
- **Recommended Default:**
  1. **Downstream-Use Indicator**: An inward entry is marked as "used downstream" if any of its samples have been scheduled into a job card, added to a worksheet, had test observations recorded, or been invoiced.
  2. **Immutability Enforcement**: Direct `PUT /inward/{id}` is blocked once downstream usage begins. Critical fields (Customer ID, Material Types, Sample Quantities, Test Selections) are locked.
  3. **Controlled Amendment Mechanism**:
     - User submits an amendment request `POST /api/v1/lab/inward/{id}/amendments` with modified values and mandatory `justification`.
     - Quality Manager or Technical Head approves the amendment.
     - The system stores an immutable revision record in `inward_amendments` and increments `amendment_version` (e.g. `Rev 1`), preserving complete before/after audit traceability.

### Decision 7: "Assigned" Scope Definition for Section Managers and Technicians

- **Spec Context:** PDF Section 11 access matrix specifies `Assigned` permission scope for Section Managers and Technicians.
- **Recommended Default:**
  1. `Assigned` scope is evaluated against the employee's active section assignments (`user_section_assignments` from Module 3).
  2. **Inward Visibility**: A Section Manager or Technician can view an inward transaction if at least one requested test or material item belongs to their assigned section(s).
  3. **Acceptance Actions**: A Section Manager can only accept or reject material items and tests routed to their assigned section. Items outside their section require the corresponding Section Manager or Lab Admin.
  4. **Customer Visibility**: Staff with `Assigned` scope can view customers who have active or past inward transactions in their assigned section(s), or who are assigned to them as Account Manager.

### Decision 8: Opaque QR and Barcode Payload Architecture

- **Spec Context:** PDF Section 6 & 16: QR contains a secure reference or opaque identifier, not sensitive customer information. Scanning resolves server-side to authorized employees only.
- **Recommended Default:**
  1. **Token Structure**: The physical QR code encodes a 128-bit high-entropy unguessable token string: `SMP-TOKEN:{random_uuid_v4}` stored in `sample_identifiers.qr_token`.
  2. **Zero Information Leakage**: The QR payload contains zero customer names, mobile numbers, test results, or predictable sequential integers.
  3. **Server-Side Resolution**: Scanning the QR code triggers `GET /api/v1/lab/samples/by-token/{token}`. The API enforces session authentication and verifies tenant isolation. Unauthenticated or foreign tenant scans receive generic `404 Not Found`.
  4. **Token Rotation**: Supports revocation and re-generation if a physical label is lost or reprinted.

### Decision 9: Inward Acceptance Approval Gate (Tenant Setting)

- **Spec Context:** PDF Section 9: "Submits for acceptance if approval is required."
- **Recommended Default:**
  1. Configurable setting in `LaboratoryOperationalSettings.custom_settings`: `require_inward_acceptance_approval: bool = True` (default).
  2. When `True`: After receiving staff records sample condition and saves material details, the inward enters `UNDER_REVIEW`. An authorized Section Manager or Quality Head must formally review and accept/reject the entry.
  3. When `False` (Direct Counter Receipt): Receiving staff with `inward:accept` permission can mark materials accepted immediately upon entry creation, transitioning directly to `ACCEPTED`.
  4. Segregation of Duties Setting: `prevent_self_acceptance: bool = False`. When enabled, the employee who received the material cannot approve their own entry.

### Decision 10: Tablet & Mobile Counter UX Scope

- **Spec Context:** PDF Section 14: New Material Inward page must work seamlessly on tablets and mobile devices for employees receiving materials at the laboratory counter.
- **Recommended Default:**
  1. Responsive touch-first UI with minimum 44px touch targets, sticky bottom action bars, and multi-step progressive disclosure.
  2. **Device Camera Integration**: Direct HTML5 camera integration for capturing and attaching photographs of sample condition, packaging seals, and delivery challans directly from the counter tablet.
  3. **Counter Barcode Scanner**: In-browser QR/barcode scanner utilizing device camera for rapid lookup of existing customer cards and sample tracking.
  4. **Draft Autosave**: Real-time local draft caching to safeguard against network interruptions or accidental counter navigation.

---

## 4. Risk Register

| Risk ID | Risk Description                                                                                                                                        | Severity                        | Likelihood | Mitigation Strategy                                                                                                                                                                                    |
| :------ | :------------------------------------------------------------------------------------------------------------------------------------------------------ | :------------------------------ | :--------- | :----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **R1**  | **Sequence Collision under High Inward Concurrency**<br>Simultaneous counter submissions generate identical inward or sample IDs.                       | **CRITICAL**                    | Medium     | PostgreSQL row-level locking (`SELECT ... FOR UPDATE`) in `NumberingService`. Tested under 200 concurrent parallel worker tasks.                                                                       |
| **R2**  | **Cross-Tenant Customer or Sample Data Exposure**<br>Tenant A queries, scans, or exports Tenant B's customers or samples.                               | **CRITICAL**                    | Low        | Kernel-level PostgreSQL Row-Level Security (RLS) on all Module 5 tables (`tenant_id = current_tenant_id`). Dedicated cross-tenant security test suite.                                                 |
| **R3**  | **Historical Test Record Mutation via Customer Merge**<br>Merging customer A into B alters the customer name printed on historical test certificates.   | **HIGH**                        | Medium     | Soft-aliasing merge architecture: historical inward and report records permanently preserve original `customer_id`. Merged entities are flagged `MERGED_INACTIVE` without historical record rewriting. |
| **R4**  | **Unencrypted Sensitive Financial Identifiers Leaked**<br>GSTIN, PAN, or mobile numbers exposed in database backups, logs, or unmasked exports.         | **HIGH**                        | Low        | AES-256-GCM field encryption at rest; HMAC-SHA256 blind indexes for search; strict display masking; zero plaintext sensitive attributes in audit logs or exceptions.                                   |
| **R5**  | **Silent History Alteration on Inward Used Downstream**<br>Technician modifies sample dimensions or requested tests after testing has commenced.        | **HIGH**                        | Medium     | Downstream-use verification gate: records referenced by job cards or worksheets are locked against direct `PUT`. Controlled amendment workflow with formal justification and Quality Head sign-off.    |
| **R6**  | **Unauthorized Sample Access via QR Code Sniffing**<br>Unauthorized visitor scans sample QR label and views confidential client testing data.           | **HIGH**                        | Low        | QR codes encode opaque random tokens only (`SMP-TOKEN:...`). Token resolution API requires authenticated session belonging to the matching tenant.                                                     |
| **R7**  | **Spreadsheet Formula Injection via Excel Import/Export**<br>Malicious customer company name contains spreadsheet formula (`=cmd                        | ...`) executing in admin Excel. | **MEDIUM** | Medium                                                                                                                                                                                                 | Sanitization of all exported and imported string cells: leading formula triggers (`=`, `+`, `-`, `@`) are stripped or escaped with single quotes (`'`). |
| **R8**  | **Quantity Reconciliation Drift on Partial Acceptance**<br>Sum of accepted samples and rejected samples does not equal received quantity.               | **MEDIUM**                      | Low        | Server-side validation invariant: `accepted_quantity + rejected_quantity == total_received_quantity`. Partial acceptance rejected if reconciliation fails.                                             |
| **R9**  | **Hardcoded Business Literals Regressing Codebase**<br>Developers introduce inline lists for delivery modes, customer categories, or rejection reasons. | **MEDIUM**                      | Medium     | Automated CI hardcode audit script (`infrastructure/scripts/hardcode_audit.py`) scans code on every commit. Dynamic metadata endpoints serve all dropdown options.                                     |
| **R10** | **Physical Counter Data Loss on Connectivity Glitch**<br>Counter technician enters 10 samples and loses data due to Wi-Fi drop.                         | **LOW**                         | High       | Client-side autosave draft persistence in IndexedDB / local storage, coupled with backend draft saving (`status = DRAFT`).                                                                             |

---

## 5. Requirement-to-Test Matrix

| Requirement / Section                       | Target Test Module                                   | Key Assertions & Scenarios                                                                                                                                                                    |
| :------------------------------------------ | :--------------------------------------------------- | :-------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Part 5.1: Schema, RLS & Migrations**      | `tests/module5/test_schema_and_migrations.py`        | Additive migration up/down idempotency, RLS isolation across 17 tables, unique constraint enforcement, seed file integrity.                                                                   |
| **Part 5.2: Customer Core & Blind Indexes** | `tests/module5/test_customer_core.py`                | Atomic customer ID generation, AES-256 encryption at rest, HMAC blind index search, multi-signal duplicate scoring (GSTIN/mobile/name), deactivation blocks new inward while keeping history. |
| **Part 5.3: Documents, Import & Merge**     | `tests/module5/test_customer_documents_and_merge.py` | S3 document upload with virus check hook, Excel import dry-run validation with row errors, formula injection sanitization, merge preserves historical references and audit trail.             |
| **Part 5.4: Material Inward Core**          | `tests/module5/test_material_inward_core.py`         | Multi-line inward with multiple samples and tests, enabled test catalogue enforcement, 200 concurrent creations without duplicate IDs, voided number retention, received-by session binding.  |
| **Part 5.5: Status Decoupling**             | `tests/module5/test_status_decoupling.py`            | Independence of inward status, sample operational status, and testing status; state machine transition validation; immutable `inward_status_history` logging.                                 |
| **Part 5.6: Acceptance & Rejection**        | `tests/module5/test_acceptance_and_rejection.py`     | Full, partial, and rejected workflows; sample quantity reconciliation (`accepted + rejected == received`); rejection reasons and photo attachments; segregation of duties.                    |
| **Part 5.7: QR Tokens & Labels**            | `tests/module5/test_sample_qr_and_labels.py`         | Cryptographic opaque QR token generation, cross-tenant scan failure, A4 and thermal label PDF rendering, mandatory reprint logging with justification.                                        |
| **Part 5.8: Inward Register & Search**      | `tests/module5/test_inward_register_and_search.py`   | Multi-filter search (inward number, sample ID, blind-indexed mobile, status, date range), server-side pagination, export permissions and sensitive field masking.                             |
| **Part 5.9: Permissions & Assigned Scopes** | `tests/module5/test_permissions_and_scopes.py`       | Full RBAC matrix (Lab Admin, Reception, Section Manager, Technician), `Assigned` scope enforcement restricting staff to assigned sections, IDOR attempt rejection.                            |
| **Part 5.10: Security & Downstream Freeze** | `tests/module5/test_security_and_amendments.py`      | Field encryption verification, downstream-use detection blocking direct `PUT`, controlled amendment creation and approval, immutable audit triggers.                                          |
| **Part 5.11: Automations & Notifications**  | `tests/module5/test_module5_automations.py`          | Idempotent Celery tasks, customer acknowledgement generation, internal acceptance alerts, customer notification sanitization excluding internal remarks.                                      |
| **Part 5.12: Frontend Counter Consoles**    | `apps/web` / Playwright                              | Customer management views (9), Inward management views (12), touch-optimized counter layout, camera attachment integration, Rule 2 compliance.                                                |
| **Part 5.13: Full Acceptance Suite**        | `tests/module5/test_module5_acceptance.py`           | Comprehensive end-to-end integration covering PDF sections 1–16, CI hardcode audit script green across all files, configuration catalogue sign-off.                                           |

---

## 6. Execution Protocol (Parts 5.1 to 5.13)

Upon receiving user **"go"**, implementation will proceed sequentially across focused branches and commits without pausing between parts:

1. **Part 5.1**: Data Models, PostgreSQL RLS Policies, Alembic Migrations, Starter Seeds (`module5/part-5.1-schema`)
2. **Part 5.2**: Customer Core Service, AES-256 Encryption, Blind Indexing, Duplicate Detection (`module5/part-5.2-customer-core`)
3. **Part 5.3**: Customer Documents, Excel Import Pipeline, Controlled Merge (`module5/part-5.3-documents-merge`)
4. **Part 5.4**: Material Inward Core, Multi-Item/Sample Hierarchy, Enabled Test Validation (`module5/part-5.4-inward-core`)
5. **Part 5.5**: Inward & Sample Status Decoupled State Machines (`module5/part-5.5-status-machines`)
6. **Part 5.6**: Material Acceptance, Rejection, Quantity Reconciliation, Photo Evidence (`module5/part-5.6-acceptance`)
7. **Part 5.7**: Opaque QR Token Generation, Thermal & A4 Label Printing, Reprint Audit (`module5/part-5.7-labels-qr`)
8. **Part 5.8**: Inward Register, Multi-Criteria Search, Detail Views, Export Pipeline (`module5/part-5.8-register-search`)
9. **Part 5.9**: Role & Permission Engine Integration with `Assigned` Section Scopes (`module5/part-5.9-permissions`)
10. **Part 5.10**: Downstream-Use Protection, Controlled Inward Amendments, Security Review (`module5/part-5.10-security`)
11. **Part 5.12**: Frontend Consoles (Customer 9 views, Inward 12 views, Tablet Counter UX) (`module5/part-5.12-frontend`)
12. **Part 5.11**: Celery Automations, Customer Acknowledgements, Sanitized Notifications (`module5/part-5.11-automations`)
13. **Part 5.13**: Comprehensive Acceptance Suite, CI Hardcode Audit, Final Sign-off (`module5/part-5.13-acceptance`)
