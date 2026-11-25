# Roadmap & Specification Architecture: Module 7

## Testing Execution, Technician Datasheets & Result Calculations

**Organization:** Imperium Official
**Module:** 7
**Platform Version:** `v0.7.0-dev`
**Specification:** `docs/modules/Module_6_and_7.pdf` (Pages 19–32)
**Global Compliance:** Strict Zero Hardcoded Business Values (Rule Block 1–10)

---

## 1. Architectural Summary

Module 7 represents the core laboratory testing execution engine for the Imperium LIMS multi-tenant SaaS platform. It digitizes physical laboratory testing, observation recording, automatic calculation of results, and quality validation, eliminating manual arithmetic, untracked paper datasheets, and unverified data modifications.

```mermaid
flowchart TD
    JC["Module 6: Job Card Assigned\n(Technician Scoped)"] --> SV["Sample Verification Checklist\n(QR/Barcode, Condition, Quantity)"]
    SV -->|"Mismatch / Defect"| OH["Hold & Raise Issue\n(Reason Catalogue + Section Mgr Alert)"]
    SV -->|"Verification Passed"| EX["Start Physical Test\n(Server UTC Timestamp, Calibrated Instruments)"]
    EX --> DT["Resolve Pinned Dynamic Datasheet\n(Module 4 Pinned Template Version)"]
    DT --> OBS["Enter Observations\n(Repeating Specimen Rows, Attachments, Notes)"]
    OBS -->|"Autosave Draft"| DFT["Draft Version Saved\n(Optimistic Locking, Partial Validation)"]
    DFT --> OBS
    OBS --> CALC["Server-Side Safe Formula Evaluation\n(Module 4 Safe AST Engine, Pinned Formula Version)"]
    CALC --> VAL["Validation & Quality Assurance Checks\n(Ranges, Required Fields, Equipment Status)"]
    VAL -->|"Out of Range"| OOR["Policy Handling\n(Warn, Confirm, Reason, or Mandatory Approval)"]
    OOR --> SUB
    VAL -->|"Passed"| SUB["Submit Datasheet for Review\n(Idempotent, Version Locked, Immutable)"]
    SUB --> M8["Module 8: Technical Review & Approval\n(Review Queue, Approval Callback, or Return for Correction)"]
```

### 1.1 Core Execution Principles

1. **Dynamic Schema-Driven Rendering:** No datasheet structure, parameter, unit, range, or layout is hardcoded. The UI (Web and Mobile) dynamically renders schemas directly derived from the published Module 4 datasheet template version pinned to the test record.
2. **Server-Side Mathematical Integrity:** Technicians cannot edit or supply calculated values. All arithmetic is evaluated exclusively by the server using the Module 4 Safe AST Formula Evaluator with arbitrary-precision `Decimal` arithmetic.
3. **Four Independent Status Dimensions:** To decouple physical lab operations from digital paperwork, the system maintains strict separation between Job Card Status, Test Record Status, Test Execution Status, and Datasheet Status.
4. **Historical Immutability & Traceability:** Submissions lock versions. Corrections, returns, and retests produce append-only audit histories, field-value versioning, and linked records—never silent overwrites.
5. **Mobile Offline-First Architecture:** Technicians operating in Faraday-shielded or cellar laboratory environments download authorized assignments, store draft readings in encrypted storage, and reconcile upon reconnection via idempotent versioned sync batches.

---

## 2. Four Separate Status Dimensions & State Synchronization

The system enforces clear boundaries between operational dimensions:

| Dimension                    | Primary Owner / Entity         | Allowed Lifecycle States                                                                                                                                   | Primary Trigger / Meaning                                                |
| :--------------------------- | :----------------------------- | :--------------------------------------------------------------------------------------------------------------------------------------------------------- | :----------------------------------------------------------------------- |
| **1. Job Card Status**       | Module 6 (`job_cards`)         | `DRAFT`, `GENERATED`, `ASSIGNED`, `ACKNOWLEDGED`, `IN_PROGRESS`, `COMPLETED`, `ON_HOLD`, `CANCELLED`                                                       | High-level technician work packet tracking across shifts.                |
| **2. Test Record Status**    | Module 6 (`test_records`)      | `SCHEDULED`, `ASSIGNED`, `IN_PROGRESS`, `PENDING_REVIEW`, `COMPLETED`, `ON_HOLD`, `CANCELLED`                                                              | Technical status of the overall test assignment within the facility.     |
| **3. Test Execution Status** | Module 7 (`test_executions`)   | `ASSIGNED`, `ACKNOWLEDGED`, `IN_PROGRESS`, `PAUSED`, `ON_HOLD`, `COMPLETED`, `DATASHEET_DRAFT`, `SUBMITTED`, `REOPENED`                                    | Physical bench-testing progression conducted by the assigned technician. |
| **4. Datasheet Status**      | Module 7 (`datasheet_records`) | `NOT_STARTED`, `DRAFT`, `IN_PROGRESS`, `VALIDATION_FAILED`, `READY_TO_SUBMIT`, `SUBMITTED`, `RETURNED_FOR_CORRECTION`, `APPROVED`, `REOPENED`, `CANCELLED` | Document lifecycle of the observation data sheet and calculations.       |

### Synchronization Invariant:

Physical testing completion (`test_executions.status = COMPLETED`) is explicitly decoupled from datasheet submission (`datasheets.status = SUBMITTED`). When physical bench testing concludes, the execution is marked `COMPLETED` while the datasheet remains in `DRAFT` or `READY_TO_SUBMIT` until all observations, calculations, and attachments are finalized and submitted. Status propagation to Module 6 is mediated strictly through the Module 6 Service Interface (`update_job_card_execution_status`, `update_test_record_status`), never via direct cross-module database writes.

---

## 3. Level Plan: Parts L7.1 to L7.11

### Part L7.1 — Data Model, Migrations & Dynamic Configuration

- **Goal:** Author and execute Alembic migration `0012_module_7_schema.py` creating all Module 7 tables with PostgreSQL UUID primary keys, timezone-aware UTC timestamps, strict foreign keys, immutability constraints, and tenant RLS isolation. Seed dynamic metadata from versioned JSON files.
- **Key Tables:** `test_executions`, `test_execution_events`, `datasheet_records`, `datasheet_record_versions`, `datasheet_field_values`, `datasheet_observations`, `test_result_records`, `test_validation_records`, `test_attachments`, `test_equipment_usage`, `test_deviation_records`, `test_retest_records`, `datasheet_submission_history`, `testing_audit_logs`, `execution_settings`, `validation_policies`, `datasheet_field_value_history`, `sync_batches`, `sync_conflicts`. Extend `calculation_records`.
- **Reuse:** Reuse `workflow_state_definitions`, `workflow_transitions`, `reason_catalogue`, and `priority_definitions` from Module 6.
- **Verification:** Migration upgrade/downgrade clean, RLS isolation verified, table constraint integration tests passing.

### Part L7.2 — Job Card Access, Sample Verification & Test Execution

- **Goal:** Implement technician assignment-level access scoping, sample verification checklist engine, and bench execution state transitions (`ACKNOWLEDGED`, `IN_PROGRESS`, `PAUSED`, `ON_HOLD`, `COMPLETED`) with server-side UTC timestamps and Module 6 status synchronization.
- **Endpoints:**
  - `GET /api/v1/lab/technician/dashboard`: Personalized technician workbench (assigned cards, drafts, submitted, overdue).
  - `GET /api/v1/lab/job-cards/{id}/execution-context`: Full technical context for testing.
  - `POST /api/v1/lab/executions/start`: Idempotent start transition.
  - `POST /api/v1/lab/executions/{id}/pause`: Bench testing pause with reason.
  - `POST /api/v1/lab/executions/{id}/resume`: Resume execution.
  - `POST /api/v1/lab/executions/{id}/complete`: Complete physical testing.
  - `POST /api/v1/lab/executions/{id}/raise-issue`: Sample verification mismatch or deviation leading to hold.
- **Verification:** Access boundary tests (technician blocked from other technicians' cards), sample verification mismatch hold flow, idempotent transitions.

### Part L7.3 — Dynamic Datasheet Engine, Observation Entry & Drafts

- **Goal:** Dynamically resolve the published Module 4 datasheet template version pinned to the test record. Serve dynamic rendering schemas (supporting all field types: Text, Integer, Decimal, Date/Time, Dropdown, Yes/No, Checkbox, Attachment, Repeating Table, Calculated Field) and implement optimistic-locking autosave draft handling.
- **Endpoints:**
  - `GET /api/v1/lab/test-records/{test_id}/datasheet-schema`: Dynamic JSON rendering schema.
  - `GET /api/v1/lab/datasheets/{datasheet_id}`: Retrieve current datasheet draft & values.
  - `POST /api/v1/lab/datasheets/{datasheet_id}/draft`: Autosave draft with version/ETag conflict detection.
  - `GET /api/v1/lab/datasheets/{datasheet_id}/history`: Field-level version history.
- **Verification:** Dynamic schema generation without hardcoded forms, rejection of client-supplied calculated values, concurrent write collision detection (`409 Conflict`).

### Part L7.4 — Calculation Engine Integration, Validation & Out-of-Range Handling

- **Goal:** Connect the Module 4 Safe AST Formula Evaluator to execute pinned formula versions. Enforce strict input validation, decimal precision, rounding rules, explicit unit conversion, and multi-tier out-of-range policy handling (`WARN`, `CONFIRM`, `REQUIRE_REASON`, `MANDATORY_APPROVAL`).
- **Endpoints:**
  - `POST /api/v1/lab/datasheets/{datasheet_id}/calculate`: Evaluate formulas server-side and create `calculation_records`.
  - `POST /api/v1/lab/datasheets/{datasheet_id}/validate`: Comprehensive quality gate check before submission.
- **Verification:** Formula execution with pinned versions, protection of historical calculation records upon formula changes, out-of-range policy enforcement, division-by-zero handling.

### Part L7.5 — Submission, Versioning, Return/Reopen, Retests & Corrections

- **Goal:** Implement the final datasheet submission gate, locking submitted versions as immutable. Expose Module 8 review queue and callback interfaces, authorized return-for-correction flows, and observation-level/whole-test retest workflows linking back to original records.
- **Endpoints:**
  - `POST /api/v1/lab/datasheets/{datasheet_id}/submit`: Idempotent submission locking.
  - `POST /api/v1/lab/datasheets/{datasheet_id}/return-for-correction`: Authorized return workflow with mandatory reason.
  - `POST /api/v1/lab/datasheets/{datasheet_id}/reopen`: Controlled reopening.
  - `POST /api/v1/lab/test-records/{test_id}/request-retest`: Request observation or full-test retest.
  - `GET /api/v1/lab/datasheets/module8/review-queue`: Queue interface for Module 8.
- **Verification:** Immutability of submitted versions at API and DB trigger level, new version incrementation on resubmission, full-test retest linking via Numbering Service.

### Part L7.6 — Equipment Integration, Attachments, Deviations & Device-Adapter Contract

- **Goal:** Snapshot equipment calibration status at test execution time, enforce ISO 17025 calibration lockouts with permission-gated overrides, manage secure file/photo uploads with malware scanning, and establish a clean decoupled device-adapter contract for future instrument telemetry.
- **Components:**
  - Calibration snapshot and lockout enforcement via Module 4 Equipment Service.
  - `TestAttachment` service with byte inspection, magic number verification, and tenant S3 path isolation.
  - `DeviceAdapterInterface` abstract contract and Mock Test Adapter for instrument readings.
- **Verification:** Blocked execution on expired instrument without override, audit logging on override, file scanner hook execution, adapter telemetry parsing.

### Part L7.7 — Security Hardening, RLS & Permission Matrix

- **Goal:** Verify all 12 spec security and integrity controls. Seed Module 7 permissions into the Module 3 engine (`EXECUTE_ASSIGNED_TESTS`, `ENTER_OBSERVATIONS`, `SUBMIT_DATASHEETS`, `RETURN_DATASHEET_FOR_CORRECTION`, `REOPEN_DATASHEET`, `REQUEST_RETEST`, `AUTHORIZE_RETEST`, `OVERRIDE_CALIBRATION_LOCKOUT`, `VIEW_ALL_TESTING_RECORDS`).
- **Verification:** Automated endpoint permission dependency reflection test, tenant cross-isolation direct SQL assertions, PII redaction checks.

### Part L7.8 — Celery Notifications & Background Automations

- **Goal:** Implement idempotent background workers for lifecycle notifications (assignment alerts, hold escalations, submission notifications to reviewers, return alerts, overdue testing scanners) with timezone-aware calendar calculations.
- **Verification:** Celery idempotency key deduplication, tenant context verification in tasks, mock email/in-app alert dispatch.

### Part L7.9 — Next.js Web Frontend Testing Consoles (13 Screens)

- **Goal:** Build the full suite of responsive, tablet-friendly Next.js App Router interfaces for technicians, section managers, and technical reviewers with zero hardcoded business options or layout fields.
- **Screens:**
  1. `apps/web/app/(lab)/lab/technician/page.tsx` (Technician Dashboard)
  2. `apps/web/app/(lab)/lab/job-cards/page.tsx` (Assigned Job Cards)
  3. `apps/web/app/(lab)/lab/job-cards/[id]/page.tsx` (Job Card Details)
  4. `apps/web/app/(lab)/lab/executions/[id]/verify/page.tsx` (Sample Verification)
  5. `apps/web/app/(lab)/lab/executions/[id]/page.tsx` (Test Execution Screen)
  6. `apps/web/app/(lab)/lab/datasheets/[id]/page.tsx` (Dynamic Datasheet Screen)
  7. `apps/web/app/(lab)/lab/datasheets/[id]/observations/page.tsx` (Observation Entry Screen)
  8. `apps/web/app/(lab)/lab/datasheets/[id]/results/page.tsx` (Calculation Results Preview)
  9. `apps/web/app/(lab)/lab/datasheets/[id]/validation/page.tsx` (Datasheet Validation & Quality Gate)
  10. `apps/web/app/(lab)/lab/datasheets/[id]/submit/page.tsx` (Submission Confirmation)
  11. `apps/web/app/(lab)/lab/test-records/[id]/history/page.tsx` (Testing History & Audit Trail)
  12. `apps/web/app/(lab)/lab/test-records/[id]/retests/page.tsx` (Retest & Correction History)
  13. `apps/web/app/(lab)/lab/section-testing/page.tsx` (Section Testing Overview)
- **Verification:** Strict TypeScript compliance (`tsc --noEmit`), Playwright E2E verification flows.

### Part L7.10 — React Native / Expo Mobile Application with Offline Sync

- **Goal:** Build technician mobile screens (Expo SDK 51) featuring offline cached job cards, hardware-encrypted token and draft storage via `expo-secure-store`, camera photo capture queue, and idempotent batch reconciliation.
- **Screens:** Technician Home, Assigned Jobs, QR/Barcode Scanner, Job Card Details, Sample Verification, Test Execution, Dynamic Datasheet, Camera/Attachment Upload, Results Preview, Drafts & Pending Sync, Submission Status.
- **Verification:** Offline draft storage, conflict detection UI on stale writes, pending-sync submission state, zero plaintext storage.

### Part L7.11 — Full Acceptance Suite, Hardcode Audit & Formal Sign-Off

- **Goal:** Execute comprehensive acceptance suite (32 named scenarios in `tests/acceptance/module7/`), run hardcode audit scan across 100% of codebase, author `module7-configuration-catalog.md` and NABL ISO/IEC 17025 control mapping, run full multi-module regression, and commit final deliverables.

---

## 4. Key Architectural Decisions & Recommended Defaults

|   #    | Topic                                      | Dilemma / Context                                                                                         | Recommended Default                                                                                                                                                                                                                                                                                                            |
| :----: | :----------------------------------------- | :-------------------------------------------------------------------------------------------------------- | :----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **1**  | **API Conventions & Route Mapping**        | Spec proposes conventions (`GET /technician/dashboard`, `POST /test-executions/start`).                   | Standardize under RESTful `/api/v1/lab/...` family: `/api/v1/lab/technician/dashboard`, `/api/v1/lab/executions/...`, `/api/v1/lab/datasheets/...`. Mount cleanly in FastAPI routers.                                                                                                                                          |
| **2**  | **Template Resolution & Immutability**     | When and how does a datasheet bind to its template version?                                               | The datasheet binds strictly to the `pinned_datasheet_template_id` and `pinned_datasheet_template_version` recorded on the Module 6 `TestRecord`. Upon initial draft save, the template binding becomes completely immutable.                                                                                                  |
| **3**  | **Field-Type Parity (Module 4 Extension)** | Spec lists `Integer`, `Decimal`, `Calculated Field` etc.; Module 4 has `NUMBER`, `NUMERIC`, `CALCULATED`. | Minimally extend Module 4 `DatasheetFieldType` with explicit aliases: `INTEGER`, `DECIMAL`, `DATETIME`, `CHECKBOX`, `ATTACHMENT`. Calculated fields are read-only for technicians and computed strictly on the server.                                                                                                         |
| **4**  | **Four Status Dimensions Consistency**     | Spec mixes `DATASHEET_DRAFT` and `SUBMITTED` inside execution status.                                     | Separate entities: `test_executions.status` tracks physical testing (`IN_PROGRESS`, `PAUSED`, `COMPLETED`); `datasheet_records.status` tracks digital document lifecycle (`DRAFT`, `READY_TO_SUBMIT`, `SUBMITTED`). Physical completion does NOT automatically submit the datasheet.                                           |
| **5**  | **Boundary with Module 8**                 | Technical review and approval belongs to Module 8.                                                        | Module 7 implements up to `SUBMITTED`. It provides the Module 8 Review Queue endpoint (`GET /api/v1/lab/datasheets/module8/review-queue`) and exposes authorized return/reopen endpoints with reasons and notifications. `APPROVED` status is set only via the Module 8 callback.                                              |
| **6**  | **Out-of-Range Handling Policy**           | How to handle unusual test readings without auto-correcting.                                              | Configured per laboratory, section, or test via `validation_policies`: `WARN`, `CONFIRM`, `REQUIRE_REASON`, or `MANDATORY_APPROVAL`. Original readings and corrections are immutably logged in `datasheet_field_value_history`. Auto-correction is strictly prohibited.                                                        |
| **7**  | **Concurrency & Timestamps**               | Handling simultaneous edits and untrusted client clocks.                                                  | Optimistic locking on `datasheet_records` using integer `version` and HTTP ETags. Redis-backed idempotency keys on mutations. Official records use server-side UTC timestamps; client-reported device timestamps are recorded separately as untrusted metadata.                                                                |
| **8**  | **Retest Architecture Model**              | Relationship between original results and replacement tests.                                              | Single observation repeat updates the repeating table in a new datasheet version. Full test repeat creates a linked, new `TestRecord` via the Module 4 Numbering Service (`retest_of_test_record_id`), preserving original results and audit trails permanently.                                                               |
| **9**  | **Historical Configuration Protection**    | What happens when a formula or template is updated in Module 4?                                           | Existing completed or submitted datasheets retain their original pinned formula and template versions permanently. Recalculation is triggered only through controlled administrative actions, producing a new versioned calculation record without overwriting history.                                                        |
| **10** | **Equipment & Device Adapters**            | Instrument calibration enforcement and direct telemetry.                                                  | Testing snapshots equipment calibration status. Non-compliant instruments are blocked from testing unless an authorized user provides a permission-gated override with reason and audit. Telemetry is mediated exclusively through an abstract `DeviceAdapterInterface`; no physical hardware drivers are coupled to the core. |
| **11** | **Mobile Offline Storage & Sync**          | Offline data protection on mobile devices.                                                                | Downloaded job cards and draft observations are stored in encrypted SQLite using keys managed by `expo-secure-store`. Local drafts sync via versioned batches upon reconnection. Offline submissions remain in `PENDING_SYNC` status until confirmed by server-side validation. Stale writes trigger conflict resolution UI.   |
| **12** | **File & Attachment Handling**             | Photographs and supporting test files security.                                                           | Uploads pass through byte-level magic number inspection and malware scanning hooks. Stored with tenant-isolated S3 keys (`tenants/<tenant_id>/tests/...`). Files are accessible only via short-lived signed URLs.                                                                                                              |
| **13** | **Notifications Pipeline**                 | Dispatching alerts across multiple channels.                                                              | Event-driven Celery tasks with Redis deduplication keys. Notifications support in-app alerts, email, and WhatsApp hooks where enabled. Overdue alerts respect laboratory operating calendars and time zones.                                                                                                                   |
| **14** | **Illustrative Spec Data Prohibition**     | Spec contains example names, dates, web titles, and IDs.                                                  | Under the Global Rule Block, all example strings (e.g. `TST-2026-001`, `Concrete Cube 150mm`, web URLs) are strictly excluded from code, seeds, and fixtures. All review and test data is generated dynamically via `seed:demo` factory routines.                                                                              |
| **15** | **NABL ISO/IEC 17025 Compliance Review**   | Software controls alone do not equal accreditation.                                                       | Deliver a comprehensive, documented Control-to-Requirement Mapping matrix mapping Module 7 technical controls to ISO/IEC 17025:2017 clauses (7.2 Selection and verification of methods, 7.5 Technical records, 7.7 Ensuring validity of results, 7.11 Control of data and information management).                             |

---

## 5. Risk Register (Top 10 Architectural & Operational Risks)

|    #    | Risk Description                                                                                                                 | Severity | Likelihood | Architectural Mitigation Strategy                                                                                                                                                                  |
| :-----: | :------------------------------------------------------------------------------------------------------------------------------- | :------: | :--------: | :------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **R1**  | **Concurrent Offline Sync Overwrites**<br>Technician A edits draft offline while Manager B returns or modifies it online.        |   High   |   Medium   | Optimistic locking with base version check. If the server version has advanced, the sync batch rejects the mutation with `409 Conflict` and presents a client-side field-by-field merge UI.        |
| **R2**  | **Floating-Point Arithmetic Drift**<br>Standard IEEE-754 floats produce subtle rounding errors in accreditation tests.           | Critical |    Low     | Strict enforcement of Python `decimal.Decimal` throughout the AST Formula Evaluator and database numeric columns with configurable rounding modes (`ROUND_HALF_UP`).                               |
| **R3**  | **Unauthorized Results Tampering**<br>Malicious actor modifies submitted results in the database.                                | Critical |  Very Low  | Database triggers enforcing immutability on submitted datasheet versions. Any change produces a new version record accompanied by audit logs and cryptographic hashes.                             |
| **R4**  | **Expired Instrument Usage**<br>Technician performs tests using uncalibrated or expired equipment.                               |   High   |   Medium   | Module 4 calibration restriction check executed at start and submission. Operations are hard-blocked unless an authorized supervisor records a permission-gated override with audit justification. |
| **R5**  | **Mobile Data Leakage on Shared Devices**<br>Technician loses or shares device containing proprietary client test data.          |   High   |    Low     | Data wipe trigger on user logout or session revocation. Sensitive local cache encrypted via hardware Keystore / Keychain. Zero storage of tokens in unencrypted AsyncStorage.                      |
| **R6**  | **Formula Division-by-Zero / Domain Crashes**<br>Technician inputs `0` or negative values into mathematical parameters.          |  Medium  |    High    | AST Evaluator pre-evaluates divisors and mathematical domains, returning graceful field-level validation errors (`DIV_BY_ZERO`, `DOMAIN_ERROR`) without process exceptions.                        |
| **R7**  | **Accidental Silent Overwrite of Historical Results**<br>Super admin updates a master formula, mutating prior test calculations. | Critical |    Low     | Database foreign keys bind to immutable `FormulaVersion` records. The application logic forbids dynamic re-evaluation of historical calculation records upon master formula updates.               |
| **R8**  | **Malicious File Upload Payload**<br>Attacker uploads executable masquerading as a test sample photograph.                       |   High   |    Low     | Multi-tier file inspection: extension check, MIME type sniffing, deterministic magic bytes inspection, ClamAV scanning hook, and randomized storage key paths.                                     |
| **R9**  | **Cross-Tenant Data Leakage via QR Lookup**<br>Technician scans QR code belonging to a competitor laboratory.                    | Critical |  Very Low  | QR tokens resolve to opaque identifiers that are validated strictly against the authenticated session's `tenant_id` and PostgreSQL RLS boundary before data is returned.                           |
| **R10** | **Celery Redelivery Duplicate Submissions**<br>Worker crash causes task retry, triggering duplicate submission events.           |  Medium  |   Medium   | Redis-backed distributed locks and idempotency keys with unique submission tokens prevent re-execution of completed workflows.                                                                     |

---

## 6. Test Matrix: Spec Requirements to Module 7 Parts

| Spec Section | Spec Topic & Requirements                               | Implementation Part | Target Test Suite                                         |
| :----------: | :------------------------------------------------------ | :-----------------: | :-------------------------------------------------------- |
|   **§ 3**    | Technician Dashboard & Personalized Scoping             |      **L7.2**       | `apps/api/tests/module7/test_technician_dashboard.py`     |
|   **§ 4**    | Job Card Access & Sample Verification Checklist         |      **L7.2**       | `apps/api/tests/module7/test_sample_verification.py`      |
|   **§ 5**    | Test Execution Management (Start/Pause/Resume/Complete) |      **L7.2**       | `apps/api/tests/module7/test_execution_lifecycle.py`      |
|   **§ 6**    | Dynamic Datasheet Schema Resolution & Observations      |      **L7.3**       | `apps/api/tests/module7/test_dynamic_datasheet.py`        |
|   **§ 6**    | Drafts Autosave & Concurrent Edit Conflict Handling     |      **L7.3**       | `apps/api/tests/module7/test_datasheet_drafts.py`         |
|   **§ 7**    | Safe Formula Engine Integration & Decimal Arithmetic    |      **L7.4**       | `apps/api/tests/module7/test_formula_calculation.py`      |
|   **§ 8**    | Result Validation & Quality Checks                      |      **L7.4**       | `apps/api/tests/module7/test_datasheet_validation.py`     |
|   **§ 8**    | Out-of-Range Handling Policy Variants                   |      **L7.4**       | `apps/api/tests/module7/test_out_of_range_policies.py`    |
|   **§ 9**    | Datasheet Submission & Version Immutability             |      **L7.5**       | `apps/api/tests/module7/test_datasheet_submission.py`     |
|   **§ 9**    | Module 8 Review Queue & Approval Callback Interface     |      **L7.5**       | `apps/api/tests/module7/test_module8_interface.py`        |
|   **§ 10**   | Repeat Testing, Retests & Corrections History           |      **L7.5**       | `apps/api/tests/module7/test_retests_and_corrections.py`  |
|   **§ 11**   | Equipment Calibration Snapshot & Lockout Policy         |      **L7.6**       | `apps/api/tests/module7/test_equipment_integration.py`    |
|   **§ 11**   | Future Direct Instrument Telemetry Adapter Interface    |      **L7.6**       | `apps/api/tests/module7/test_device_adapter_interface.py` |
|   **§ 12**   | Mobile React Native App & Offline Encrypted Storage     |      **L7.10**      | `apps/mobile/src/__tests__/test_offline_sync.test.ts`     |
|   **§ 13**   | Database Entities, RLS & Migration Integrity            |      **L7.1**       | `apps/api/tests/module7/test_schema_and_constraints.py`   |
|   **§ 14**   | Role Permissions, Scoping & Security Enforcement        |      **L7.7**       | `apps/api/tests/module7/test_security_and_permissions.py` |
|   **§ 16**   | Celery Notifications & Background Automations           |      **L7.8**       | `apps/api/tests/module7/test_notifications_automation.py` |
|   **§ 17**   | End-to-End Acceptance Suite & Quality Review            |      **L7.11**      | `apps/api/tests/acceptance/module7/test_scenarios.py`     |
