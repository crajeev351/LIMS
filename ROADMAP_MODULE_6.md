# ROADMAP_MODULE_6: Test Request Management, Test Scheduling & Job Card Generation

**Project**: Imperium Official LIMS SaaS
**Module**: Module 6 (Parts L6.1 – L6.12)
**Standard**: Modular Monolith, Multi-Tenant PostgreSQL (RLS), FastAPI, Next.js, Celery, TanStack Query, React Hook Form, Zod.
**Compliance**: ISO/IEC 17025:2017 Cl 7.1, 7.2, 7.4; Global Rule Block (Zero Hardcoded Business Values).

---

## 1. Architecture Summary

Module 6 forms the operational bridge between **Customer Material Inward (Module 5)** and **Testing Execution & Datasheets (Module 7)**.

```
┌─────────────────────────────────────────────────────────────────────────────┐
│ Customer & Inward Consignment (Module 5)                                    │
│ InwardEntry ──► InwardItem ──► Sample (Physical Specimen)                   │
│                                   │                                         │
│                                   ▼                                         │
│                       InwardRequestedTest                                  │
└───────────────────────────────────┬─────────────────────────────────────────┘
                                    │ Acceptance Hook
                                    ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│ Module 6: Test Request & Lifecycle Verification                             │
│ TestRequest ──► TestRequestItem (Verified method, standard, suitability)   │
└───────────────────────────────────┬─────────────────────────────────────────┘
                                    │ Confirmation Hook (Generates Test ID)
                                    ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│ Module 6: Test Records (Specimen-Mapping Engine)                            │
│ TestRecord (Unique Test ID, pinned version of method, standard, formula)    │
│ └── Join: TestRecordSample (1:1, N:1, 1:N, or Custom specimen mapping)       │
└───────────────────────────────────┬─────────────────────────────────────────┘
                                    │ Scheduling
                                    ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│ Module 6: Scheduling & Conflict Detection                                   │
│ TestSchedule (Date, time range, expected duration, priority, section)       │
│ ├── EquipmentReservation (Exclusion constraint / Range check)               │
│ └── TestAssignment (Technician, section, workload validation)               │
└───────────────────────────────────┬─────────────────────────────────────────┘
                                    │ Daily Job Card Run / Manual Generation
                                    ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│ Module 6: Job Cards & Custody Tracking                                      │
│ JobCard ──► JobCardItem (Grouping: Individual, Technician, Section, Daily) │
│ └── SampleHandoverRecord (Physical chain of custody, QR scan, verify)      │
│       └── SampleCustodyHistory (Append-only custody lifecycle trail)         │
└───────────────────────────────────┬─────────────────────────────────────────┘
                                    │ Service Interface Hook
                                    ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│ Module 7: Testing Execution & Datasheets (Separate Subsequent Module)       │
│ TestExecution ──► DatasheetRecord ──► Results Calculation                   │
└─────────────────────────────────────────────────────────────────────────────┘
```

### Key Architectural Tenets

1. **Separation of Status Dimensions**:
   - **Test Request Status**: Customer request review (`PENDING`, `UNDER_REVIEW`, `CONFIRMED`, `PARTIALLY_CONFIRMED`, `ON_HOLD`, `REJECTED`, `CANCELLED`).
   - **Test Record Status**: Lifecycle of the laboratory test (`CREATED`, `SCHEDULED`, `ASSIGNED`, `IN_PROGRESS`, `COMPLETED`, `ON_HOLD`, `CANCELLED`).
   - **Schedule Status**: Planning dimension (`SCHEDULED`, `RESCHEDULED`, `CANCELLED`, `COMPLETED`).
   - **Assignment Status**: Work distribution (`ASSIGNED`, `REASSIGNED`, `ACKNOWLEDGED`, `CANCELLED`).
   - **Job Card Lifecycle**: Official work instruction (`DRAFT`, `GENERATED`, `ASSIGNED`, `ACKNOWLEDGED`, `IN_PROGRESS`, `COMPLETED`, `ON_HOLD`, `CANCELLED`).
   - **Sample Custody Status**: Physical custody trail (`RECEIVED_AT_LAB`, `IN_STORAGE`, `RESERVED_FOR_TEST`, `HANDED_OVER`, `WITH_TECHNICIAN`, `RETURNED_TO_STORAGE`, `CONSUMED`, `RETAINED`, `DISPOSED`).
   - **Module 5 Operational Status**: Maintained in `samples.operational_status` via synchronization triggers.
2. **Transactional Conflict Detection**:
   - Double-booking prevention via PostgreSQL `tsrange` exclusion constraints and transactional validation.
   - Comprehensive diagnostic checks (technician availability/section, equipment calibration/maintenance, sample availability).
3. **Idempotent Daily Automation**:
   - Daily job card batch generation uses deterministic idempotency keys (`SHA256(tenant_id + target_date + grouping_mode + sorted_ids)`).
4. **Append-Only Immutability**:
   - Historical schedules, priorities, statuses, assignments, custody trails, and audit logs are strictly append-only.

---

## 2. Master Decisions & Recommended Defaults

| #       | Topic                                                | Decision & Recommendation                                                                                                                                                                                                                                                                                                 |
| ------- | ---------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **D1**  | **API Route Family**                                 | Use `/api/v1/lab/test-records` and `/api/v1/lab/test-records/{test_id}` for individual test records. This avoids any conflict with `/api/v1/lab/catalogue/tests` and cleanly distinguishes transactional test records from catalogue definitions.                                                                         |
| **D2**  | **Test Record vs Specimen Cardinality**              | Configurable per test method via `test_specimen_mapping_rules` attached to the test catalogue version with association table `test_record_samples`. Supported rules: `ONE_PER_SPECIMEN`, `ONE_PER_SAMPLE`, `MANY_SPECIMENS_TO_ONE_TEST`, `ONE_SAMPLE_MANY_TESTS`, `CUSTOM`. Module 4 is extended with this configuration. |
| **D3**  | **State Machines & Multi-Dimension Consistency**     | Each dimension maintains its own workflow table (`workflow_state_definitions`). Dedicated sync services update related dimensions (e.g. sample custody handover updating `samples.operational_status` to `IN_TESTING`) without conflating custody with testing status.                                                    |
| **D4**  | **Module 6 & Module 7 Boundary**                     | Module 6 owns job-card generation, technician assignment, acknowledgement, and sample handover. Execution statuses (`IN_PROGRESS`, `COMPLETED`, `ON_HOLD`) are updated by Module 7 via `IJobCardExecutionService` interface.                                                                                              |
| **D5**  | **Double-Booking & Conflict Detection**              | Enforce PostgreSQL range exclusion constraints (`EXCLUDE USING gist`) on technician and equipment reservation time ranges. Application pre-checks return structured conflict diagnostics and alternative time slots. Overrides require `LAB_ADMIN` or `TECHNICAL_MANAGER` with mandatory reason.                          |
| **D6**  | **Suggested Scheduling & Assignment Algorithm**      | Rule-based scoring engine with configurable weights in `scheduling_settings`. Hard filters: active employee, section match, valid competence (if enabled), not on leave. Soft weights: workload balance, experience. Suggestions never auto-apply.                                                                        |
| **D7**  | **Technician Competencies Enforcement**              | Governed by tenant setting `enforce_technician_competencies: bool` (default: `False`). If enabled, only technicians with active competency records can be assigned. If disabled, any technician in the section is eligible.                                                                                               |
| **D8**  | **Daily Job Card Automation**                        | Runs via Celery Beat at a configurable laboratory time (in lab's timezone). Deterministic idempotency key on `job_cards` ensures repeated runs do not duplicate cards. Draft cards can be regenerated; assigned cards cannot be silently overwritten.                                                                     |
| **D9**  | **Rescheduling / Cancelling Started Tests**          | Controlled process: once testing is `IN_PROGRESS`, standard cancellation is blocked. Requires `TECHNICAL_MANAGER` / `LAB_ADMIN` authorization with deviation reason; triggers Module 7 abort hook and records custody return.                                                                                             |
| **D10** | **Delay Handling & Due Date Preservation**           | Original requested and planned completion dates are permanently preserved. Revisions are logged in `test_schedule_history` with delay reason, revised date, responsible section, and `customer_notification_required` flag.                                                                                               |
| **D11** | **Document Numbering & Sequence Formats**            | Test IDs (e.g., `TST/2026/0001`) and Job Card Numbers (e.g., `JC/2026/0001`) are generated strictly by `NumberingService`. Voided numbers are tracked in `voided_number_records` and never silently reused.                                                                                                               |
| **D12** | **Role Scopes & Section Manager / Technician Views** | Section Manager has `SECTION` scope (sees only assigned sections). Technician has `ASSIGNED` scope (sees only directly assigned work). Lab Admin / Technical Manager have `ALL` scope.                                                                                                                                    |
| **D13** | **Permission Matrix Seed Defaults**                  | Seed role templates according to the spec: Lab Admin and Technical Manager have full scheduling access; Section Manager has section-level creation/assignment and configurable verification/cancellation; Technician has view and acknowledge-only access.                                                                |

---

## 3. Level Plan (L6.1 – L6.12)

### Part L6.1: Data Model, Migrations & Dynamic Configuration Tables

- **Goal**: Create all 17 Module 6 spec tables, workflow state tables, priority definitions, reason catalogues, and scheduling settings with PostgreSQL RLS.
- **Key Tables**: `test_requests`, `test_request_items`, `test_records`, `test_record_samples`, `test_specimen_mapping_rules`, `test_schedule`, `test_schedule_history`, `test_assignments`, `technician_availability`, `technician_competencies`, `job_cards`, `job_card_items`, `job_card_history`, `sample_handover_records`, `sample_custody_history`, `equipment_reservations`, `test_priority_history`, `test_status_history`, `scheduling_audit_logs`, `workflow_state_definitions`, `workflow_transitions`, `priority_definitions`, `reason_catalogue`, `scheduling_settings`, `job_card_templates`, `notification_templates`.
- **Files**: `apps/api/app/modules/scheduling/models.py`, `apps/api/migrations/versions/0010_module_6_schema.py`, `apps/api/data/seeds/*.json`.
- **DoD**: Upgrade/downgrade clean; constraints tested; RLS isolation verified; append-only enforcement confirmed.

### Part L6.2: Test Request Management

- **Goal**: Implement test request creation from accepted inward consignments, verification workflow, hold, reject, and amendment tracking.
- **Endpoints**: `/api/v1/lab/test-requests`, `/{request_id}`, `/{request_id}/verify`, `/{request_id}/confirm`, `/{request_id}/hold`, `/{request_id}/amend`.
- **Files**: `apps/api/app/modules/scheduling/test_request_service.py`, `test_request_router.py`, `test_request_schemas.py`.
- **DoD**: Idempotent creation from inward; only accepted samples eligible; disabled tests blocked; amendments audited.

### Part L6.3: Test ID Generation & Test Records

- **Goal**: Generate unique Test IDs via NumberingService and create TestRecord entities according to specimen-mapping rules.
- **Endpoints**: `/api/v1/lab/test-records`, `/{test_id}`, `/{test_id}/history`, `/{test_id}/status`.
- **Files**: `apps/api/app/modules/scheduling/test_record_service.py`, `test_record_router.py`, `test_record_schemas.py`.
- **DoD**: Specimen mappings (1:1, N:1, 1:N) verified; 200 concurrent creations generate unique IDs; configuration version pins immutable.

### Part L6.4: Scheduling Engine, Conflict Detection & Calendar

- **Goal**: Core scheduling engine with multi-resource conflict detection (technician, equipment, sample, configuration), rescheduling history, and calendar views.
- **Endpoints**: `/api/v1/lab/schedules`, `/{schedule_id}`, `/reschedule`, `/cancel`, `/conflicts`, `/calendar`.
- **Files**: `apps/api/app/modules/scheduling/schedule_service.py`, `conflict_service.py`, `calendar_service.py`.
- **DoD**: Double-booking blocked; conflict diagnostics return valid alternatives; calendar correctly handles lab time zones.

### Part L6.5: Section Allocation, Technician Availability & Workload

- **Goal**: Section-level test routing, technician availability tracking, workload calculation, and assignment management.
- **Endpoints**: `/api/v1/lab/assignments`, `/{assignment_id}`, `/reassign`, `/acknowledge`, section dashboard metrics.
- **Files**: `apps/api/app/modules/scheduling/assignment_service.py`, `workload_service.py`.
- **DoD**: Workload bands dynamic; unauthorized assignment rejected; technician acknowledgement verified; section scoping strictly enforced.

### Part L6.6: Job Card Generation, Grouping, Printing & Daily Automation

- **Goal**: Job card generation with all grouping modes (individual, technician, section, daily consolidated), PDF rendering, and Celery daily batch automation.
- **Endpoints**: `/api/v1/lab/job-cards`, `/{job_card_id}`, `/generate`, `/{job_card_id}/print`, `/{job_card_id}/cancel`.
- **Files**: `apps/api/app/modules/scheduling/job_card_service.py`, `job_card_pdf_service.py`, `daily_job_card_task.py`.
- **DoD**: All 5 grouping modes tested; duplicate generation blocked via idempotency key; daily batch respects lab working calendar.

### Part L6.7: Sample Handover & Chain of Custody

- **Goal**: Physical sample handover to technicians, QR token verification, custody status updates, and append-only custody trail.
- **Endpoints**: `/api/v1/lab/sample-handovers`, `/{handover_id}`, `/{handover_id}/acknowledge`, `/samples/{sample_id}/custody-history`.
- **Files**: `apps/api/app/modules/scheduling/custody_service.py`, `custody_router.py`.
- **DoD**: Handover without assignment blocked; quantity tracking enforced; custody lifecycle configurable; history append-only.

### Part L6.8: Permissions & Security Hardening

- **Goal**: Seed Module 6 permission catalogue and role templates, enforce scope helpers (OWN/ASSIGNED/SECTION/ALL), and rate limits.
- **Files**: `apps/api/app/modules/access_control/seeds.py`, `security_tests.py`.
- **DoD**: Endpoint permission matrix complete; RLS verified; PII masked in logs; no security bypasses.

### Part L6.9: Automations, In-App Notifications & Background Pipeline

- **Goal**: Background automation pipeline with Celery, in-app notification engine, reminder triggers, and overdue alerts in lab time zone.
- **Files**: `apps/api/app/modules/notifications/in_app_service.py`, `apps/api/app/modules/scheduling/automation_tasks.py`.
- **DoD**: In-app alerts delivered; notifications deduplicated; clock injection verified; tenant context preserved in Celery.

### Part L6.10: Frontend: Lab Admin & Technical Manager Consoles

- **Goal**: Implement all 17 Lab Admin / Technical Manager pages in Next.js with TanStack Query and strict dynamic metadata rendering.
- **Pages**: Test Request Dashboard, Pending Requests, Request Details, Test Register, Calendar, Create Schedule, Section/Tech/Equipment Schedules, Conflicts, Tech Assignment, Job Card Dashboard/Register/Details, Daily Generation, Handover Register, History.
- **DoD**: Zero hardcoded strings; dynamic options; E2E Playwright tests passing.

### Part L6.11: Frontend: Section Manager & Technician Consoles

- **Goal**: Build 8 Section Manager pages and 8 Technician mobile/shop-floor optimized pages.
- **Pages**: Section Dashboard, Pending Tests, Section Schedule, Tech Availability, Tech Assignment, Section Job Cards, Sample Handover, Delayed Tests, Technician My Work, Today's Job Cards, Assigned Tests, Job Card Details, Handover Acknowledge, Upcoming Assignments, Delayed Tests, Work History.
- **DoD**: Technician sees only assigned work; Section Manager restricted to authorized sections; mobile responsive.

### Part L6.12: Acceptance Testing, Hardcode Audit, Security Review & Sign-Off

- **Goal**: 30 comprehensive acceptance test scenarios, CI hardcode audit scan, load testing, runbooks, and Module 7 handoff contract.
- **Files**: `apps/api/tests/acceptance/module6/`, `docs/runbooks/module6_operations.md`, `docs/contracts/module7_interface.md`.
- **DoD**: All 30 scenarios green; hardcode audit passed with 0 violations; security review complete.

---

## 4. Top 10 Risk Register

| Risk ID | Risk Description                                      | Severity | Mitigation Strategy                                                                                                  |
| ------- | ----------------------------------------------------- | -------- | -------------------------------------------------------------------------------------------------------------------- |
| **R1**  | **Double-Booking Under High Concurrency**             | Critical | Use PostgreSQL exclusion constraints with `tsrange` and transactional row-level locking (`SELECT ... FOR UPDATE`).   |
| **R2**  | **Duplicate Job Cards from Repeated Celery Runs**     | High     | Deterministic idempotency key constraint on `(tenant_id, date, grouping_key, source_set_hash)`.                      |
| **R3**  | **Hardcoded Business Literals Violating Rule Block**  | High     | CI Hardcode Audit scanner with strict rules against inline options, prefixes, and status literals.                   |
| **R4**  | **Time Zone Mismatches in Daily Runs & Due Dates**    | High     | UTC database storage with localized date math using laboratory settings and clock injection in tasks.                |
| **R5**  | **Tenant Data Leakage via Background Jobs**           | Critical | Enforce `set_tenant_context` in every Celery task using a mandatory `@with_tenant_context` decorator.                |
| **R6**  | **Uncoupling of Physical Specimen vs Test Record**    | High     | Dedicated specimen mapping engine (`test_record_samples` join) supporting 1:1, N:1, and 1:N cardinalities.           |
| **R7**  | **Unauthorized Schedule Override / Conflict Bypass**  | Medium   | Server-side permission check requiring explicit `CAN_OVERRIDE_CONFLICTS` grant and mandatory reason logging.         |
| **R8**  | **Premature Cancellation of Testing In Progress**     | Medium   | Separate controlled process for started tests requiring Technical Manager approval and Module 7 hook.                |
| **R9**  | **Scope Bypass by Section Manager or Technician**     | Critical | Server-side query filtering enforcing `assigned_section_id IN (authorized_sections)` and `technician_id == user_id`. |
| **R10** | **Historical Configuration Drift on Published Tests** | High     | Immutable version pinning of test catalogue, method, standard revision, formula, and template on each test record.   |

---

## 5. Requirement-to-Test Traceability Matrix

| Requirement                                    | Spec Section | Part ID | Primary Test File                                   |
| ---------------------------------------------- | ------------ | ------- | --------------------------------------------------- |
| Auto-creation from accepted inward items       | Sec 2        | L6.2    | `tests/module6/test_test_requests.py`               |
| Block unaccepted / rejected samples            | Sec 2        | L6.2    | `tests/module6/test_test_requests.py`               |
| Test request verification & amendment history  | Sec 2        | L6.2    | `tests/module6/test_test_requests.py`               |
| Unique Test ID generation via NumberingService | Sec 3        | L6.3    | `tests/module6/test_test_records.py`                |
| Specimen-to-test mapping (1:1, N:1, 1:N)       | Sec 3        | L6.3    | `tests/module6/test_test_records.py`                |
| Immutable configuration version pinning        | Sec 3        | L6.3    | `tests/module6/test_test_records.py`                |
| Technician scheduling conflict detection       | Sec 10       | L6.4    | `tests/module6/test_scheduling_conflicts.py`        |
| Equipment calibration & maintenance conflict   | Sec 10       | L6.4    | `tests/module6/test_scheduling_conflicts.py`        |
| Exclusion constraint double-booking prevention | Sec 10       | L6.4    | `tests/module6/test_scheduling_concurrency.py`      |
| Reschedule history & reason capture            | Sec 11       | L6.4    | `tests/module6/test_rescheduling.py`                |
| Preservation of original due date on delay     | Sec 9, 11    | L6.4    | `tests/module6/test_delays.py`                      |
| Section routing from Module 4 mapping          | Sec 5        | L6.5    | `tests/module6/test_section_allocation.py`          |
| Workload calculation & non-authorized block    | Sec 6        | L6.5    | `tests/module6/test_technician_assignment.py`       |
| Job card generation (all 5 grouping modes)     | Sec 7        | L6.6    | `tests/module6/test_job_cards.py`                   |
| Idempotent daily job card Celery automation    | Sec 7, 16    | L6.6    | `tests/module6/test_daily_job_cards.py`             |
| Sample physical handover & QR lookup           | Sec 8        | L6.7    | `tests/module6/test_sample_handover.py`             |
| Append-only sample custody trail               | Sec 8        | L6.7    | `tests/module6/test_sample_custody.py`              |
| Role-based permission matrix & scopes          | Sec 12       | L6.8    | `tests/module6/test_scheduling_permissions.py`      |
| Multi-tenant RLS isolation                     | Sec 17       | L6.8    | `tests/module6/test_scheduling_rls.py`              |
| Automated notifications (in-app, email)        | Sec 16       | L6.9    | `tests/module6/test_scheduling_notifications.py`    |
| Full 30-scenario end-to-end acceptance         | Sec 1-17     | L6.12   | `tests/acceptance/module6/test_acceptance_suite.py` |
