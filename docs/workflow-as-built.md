# Workflow As-Built: Modules 4, 6, 7 (Current Implementation)

_Documenting the actual implemented workflow to inform Module 8 design decisions._

---

## 1. Module 4: Formula Management & Approval (`apps/api/app/modules/formulas/`)

### 1.1 Core Models (`models.py`)

**FormulaVersion** — Versioned formula definitions with immutability

- `id`, `formula_id`, `version_number`, `expression_json`, `variables_json`
- `is_locked` (boolean) — **critical**: once locked, expression cannot change
- `status`: `DRAFT` | `PENDING_VERIFICATION` | `VERIFIED` | `APPROVED` | `PUBLISHED` | `REJECTED` | `ARCHIVED`
- `published_at`, `published_by_id`, `effective_from`, `effective_to`

**FormulaApproval** — Generic multi-stage approval engine (reusable for Module 8/9)

- `entity_type`: `"FORMULA_VERSION"` | `"REPORT_TEMPLATE"` | `"DATASHEET"` | `"TEST_REPORT"` | `"JOB_CARD"`
- `entity_id`: UUID of the entity being approved
- `stage`: `SUBMITTED` → `VERIFIED` → `APPROVED` (or `REJECTED` at any stage)
- `submitted_by_id`, `verified_by_id`, `approved_by_id` (segregation of duties)
- `submitted_at`, `verified_at`, `approved_at`, `rejected_at`, `rejection_reason`
- **Audit trail**: JSONB `approval_chain` records every transition

**CalculationRecord** — Immutable execution ledger

- `formula_version_id`, `inputs_json`, `result_json`
- `execution_context`: `"DATASHEET"` | `"REPORT"` | `"QUALITY_CHECK"`
- `executed_by_id`, `execution_duration_ms`

### 1.2 Lifecycle Service (`lifecycle_service.py`)

**Key patterns for reuse:**

| Pattern                      | Implementation                                                                        | Reusable for Module 8?                                  |
| ---------------------------- | ------------------------------------------------------------------------------------- | ------------------------------------------------------- |
| **Segregation of duties**    | `publish_version()` lines 482-493: prevents author from approving their own formula   | ✅ Yes — same rule for test reports                     |
| **State machine**            | Hardcoded transitions in service; could be data-driven from `WorkflowStateDefinition` | ⚠️ Partially — Module 8 should use config-driven states |
| **Audit trail**              | `FormulaApproval` record created on every transition with `approval_chain` JSONB      | ✅ Yes — same pattern for `ReportApproval`              |
| **Immutability enforcement** | `is_locked` on FormulaVersion; publish creates new version                            | ✅ Yes — ReportTemplate uses same pattern               |
| **Version lineage**          | `version_number` auto-increment; `supersedes_version_id` not present but implied      | ✅ Yes — ReportTemplate has `version_number`            |

**publish_version() flow (lines 450-520):**

1. Verify formula version exists and is `VERIFIED`
2. Check segregation: `submitted_by_id != actor_id` (enforced via setting)
3. Lock current version (`is_locked = true`)
4. Create FormulaApproval record with stage `APPROVED`
5. Set `published_at`, `published_by_id`, `status = PUBLISHED`
6. Create new DRAFT version for future edits

---

## 2. Module 5: Customer Inward (`apps/api/app/modules/inward/`)

### 2.1 Acceptance Decision Pattern (`service.py` lines 1090-1281)

**`record_acceptance_decision()`** — Formal quality review with three outcomes:

- `ACCEPTED` — all samples approved
- `PARTIALLY_ACCEPTED` — some samples rejected (must specify which)
- `REJECTED` — all samples rejected

**Segregation of duties** (lines 1128-1142):

```python
prevent_self_acceptance = settings.custom_settings.get("prevent_self_acceptance", False)
if prevent_self_acceptance and entry.received_by_id == actor_id:
    raise ForbiddenError("Segregation of duties: You cannot approve an inward consignment that you received.")
```

**Section boundary enforcement** (lines 1145-1163): Users with `effective_scope="assigned"` can only approve consignments containing tests within their assigned sections.

**Audit trail**: Creates `InwardAcceptanceRecord` + `InwardStatusHistory` on every decision.

**Downstream trigger**: On `ACCEPTED`/`PARTIALLY_ACCEPTED`, calls `TestRequestService.create_from_inward()` to spawn Module 6 work.

---

## 3. Module 6: Scheduling & Dispatch (`apps/api/app/modules/scheduling/`)

### 3.1 Test Request Generation

**`TestRequestService.create_from_inward()`** (called from InwardService):

- Creates `TestRequest` records from accepted `InwardRequestedTest` items
- Assigns to sections based on `LaboratoryEnabledTest.section_id`
- Sets initial status `PENDING_DISPATCH`

### 3.2 Dispatch Flow

**`TestRequestDispatchService.dispatch_test_request()`**:

- Creates `TestExecution` (Module 7) for each test request
- Assigns `TEST_EXECUTION` workflow states: `DRAFT` → `IN_PROGRESS` → `COMPLETED` → `SUBMITTED`
- Links to `DatasheetRecord` (one per test execution)

---

## 4. Module 7: Testing Execution (`apps/api/app/modules/testing_execution/`)

### 4.1 Core Models (`models.py`)

| Model                        | Purpose                               | Key Fields                                                                                                                                  |
| ---------------------------- | ------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------- |
| `TestExecution`              | Execution instance per test request   | `status` (TEST_EXECUTION states), `datasheet_id`, `assigned_technician_id`, `started_at`, `completed_at`, `submitted_at`, `submitted_by_id` |
| `DatasheetRecord`            | Master datasheet for a test           | `status` (DATASHEET states), `test_execution_id`, `current_version_id`, `formula_version_id`                                                |
| `DatasheetRecordVersion`     | Immutable version snapshots           | `version_number`, `data_json`, `computed_results_json`, `is_locked`, `submitted_by_id`, `submitted_at`, `approved_by_id`, `approved_at`     |
| `TestResultRecord`           | Individual parameter results          | `datasheet_version_id`, `parameter_name`, `value`, `unit`, `pass_fail`, `formula_applied`                                                   |
| `DatasheetSubmissionHistory` | Audit trail for datasheet submissions | `datasheet_id`, `version_number`, `action` (`SUBMITTED`/`RETURNED`/`APPROVED`/`REOPENED`/`RETTEST_INITIATED`), `actor_id`, `reason`         |
| `TestingAuditLog`            | Generic audit log                     | `entity_type`, `entity_id`, `action`, `old_values`, `new_values`, `actor_id`                                                                |

### 4.2 Workflow States (from `docs/modules/module7-configuration-catalog.md`)

**TEST_EXECUTION** (linear):

```
DRAFT → IN_PROGRESS → COMPLETED → SUBMITTED
```

**DATASHEET** (with review loop):

```
DRAFT → IN_PROGRESS → SUBMITTED → [TECH_REVIEW → APPROVED] or [RETURNED → IN_PROGRESS]
```

### 4.3 Submission Service (`submission_service.py`) — **Already Implements Module 8 Review Queue Pattern**

| Method                          | Module 8 Equivalent          | Notes                                                         |
| ------------------------------- | ---------------------------- | ------------------------------------------------------------- |
| `get_review_queue()`            | L8.1 Review Queue API        | Filters by section, status=SUBMITTED, pagination              |
| `get_review_datasheet_detail()` | L8.1 Detail View             | Full datasheet with versions, results, formula lineage        |
| `submit_datasheet()`            | L8.2 Technical Review Submit | Creates version, locks it, sets status=SUBMITTED, audit trail |
| `return_for_correction()`       | L8.2 Return for Correction   | Requires reason from catalogue, creates new version, audit    |
| `approve_datasheet()`           | L8.3 Quality Manager Verify  | Segregation of duties (approver ≠ submitter), locks version   |
| `reopen_datasheet()`            | L8.9 Reopen                  | Only from APPROVED, requires reason, creates new version      |
| `get_datasheet_versions()`      | L8.4 Version Comparison      | Lists all versions with metadata                              |
| `get_version_snapshot()`        | L8.4 Version Detail          | Full data_json + computed_results_json for a version          |
| `initiate_retest()`             | L8.9 Retest                  | Creates new TestExecution linked to original                  |

**Segregation of duties in `approve_datasheet()` (lines 280-290):**

```python
if datasheet.current_version.submitted_by_id == actor_id:
    raise ForbiddenError("Segregation of duties: You cannot approve a datasheet you submitted.")
```

---

## 5. Module 7 → Module 8 Handoff Points

### 5.1 What Triggers Module 8 Entry

| Event                                                        | Source                       | Module 8 Entry Point                               |
| ------------------------------------------------------------ | ---------------------------- | -------------------------------------------------- |
| `TestExecution.status = SUBMITTED`                           | Technician completes testing | L8.1 Review Queue — appears for Technical Reviewer |
| `DatasheetRecord.status = SUBMITTED`                         | Technician submits datasheet | L8.1 Review Queue — appears for Technical Reviewer |
| `DatasheetRecord.status = APPROVED`                          | Technical Reviewer approves  | L8.3 Quality Manager Verification Queue            |
| `DatasheetRecord.status = APPROVED` (all datasheets for job) | All tests approved           | L8.5 Report Generation eligibility                 |

### 5.2 Data Available at Handoff

From `DatasheetRecordVersion` (locked, immutable snapshot):

- `data_json` — raw parameter entries
- `computed_results_json` — formula-calculated results with `CalculationRecord` links
- `formula_version_id` — exact formula version used (immutable reference)
- `submitted_by_id`, `submitted_at` — author & timestamp
- `version_number` — sequential version

From `TestExecution`:

- Sample metadata (inward number, sample number, customer, test name)
- Equipment usage (`TestEquipmentUsage` records)
- Deviations (`TestDeviationRecord` records)
- Environmental conditions

---

## 6. Cross-Cutting Infrastructure (Reusable)

### 6.1 Configuration-Driven State Machines (`apps/api/app/modules/configuration/`)

**`WorkflowStateDefinition`** — Defines states per workflow code:

- `workflow_code`: `"TEST_EXECUTION"` | `"DATASHEET"` | `"JOB_CARD"` | `"REPORT"` | `"REPORT_TEMPLATE"`
- `code`, `display_name`, `display_order`, `is_terminal`, `is_initial`
- `allowed_transitions` JSONB — list of target state codes
- `required_roles` JSONB — roles allowed to transition TO this state
- `entry_actions` / `exit_actions` JSONB — configurable hooks

**`WorkflowTransition`** — Defines valid transitions:

- `from_state_code`, `to_state_code`, `workflow_code`
- `required_role`, `requires_reason`, `reason_category`

**`ReasonCatalogue`** — Standardized reason codes:

- `category`: `"REJECTION"` | `"RETURN_CORRECTION"` | `"RETEST"` | `"APPROVAL"` | `"REOPEN"` | `"ESCALATION"`
- `code`, `display_name`, `description`, `is_active`

### 6.2 Numbering Sequences (`NumberingService`)

**`NumberingEntityType`** enum includes:

- `INWARD`, `TEST_REQUEST`, `TEST_EXECUTION`, `DATASHEET`, `REPORT`, `JOB_CARD`

Concurrency-safe via DB `SELECT FOR UPDATE` on `NumberingSequence` row.

### 6.3 Audit Logging (`ConfigurationAuditLog`)

Append-only, immutable log for all configuration changes:

- `entity_type`, `entity_id`, `action` (`CREATE`/`UPDATE`/`DELETE`/`VERSION`/`PUBLISH`/`APPROVE`/`REJECT`)
- `old_values`, `new_values` JSONB
- `actor_id`, `ip_address`, `user_agent`

### 6.4 Notifications (`EmailService`)

Jinja2 template rendering, SMTP delivery, database audit in `email_logs` table.
Template categories: `"DISPATCH"`, `"REVIEW"`, `"APPROVAL"`, `"REPORT_READY"`, `"ESCALATION"`

### 6.5 Quality Invariants (`ReportTemplateService`)

**`CORE_MANDATORY_QUALITY_FIELDS`** (tuple, enforced on every report):

```python
("ULR", "JOB_CARD_NO", "SAMPLE_ID", "TEST_DATE", "AUTHORIZED_SIGNATORY")
```

**`normalize_and_validate_quality_fields()`** — Validates these fields present in template placeholders and in report data.

---

## 7. Missing Pieces for Module 8

| Capability                        | Current Status                                         | Module 8 Part    |
| --------------------------------- | ------------------------------------------------------ | ---------------- |
| **Report generation engine**      | Not implemented                                        | L8.5             |
| **PDF rendering library**         | None installed (reportlab/weasyprint/fpdf not present) | L8.5             |
| **AuthorizedSignatory model**     | Referenced in quality fields but no dedicated model    | L8.7             |
| **ReportApproval entity**         | FormulaApproval exists but not specialized for reports | L8.3, L8.8, L8.9 |
| **ReportTemplate versioning UI**  | Service exists, no router/UI                           | L8.6             |
| **Customer portal report access** | Not implemented                                        | L8.11            |
| **Escalation pipeline**           | EmailService exists, no scheduled escalation logic     | L8.12            |
| **Compliance export (ISO 17025)** | Audit logs exist, no structured export                 | L8.13            |

---

## 8. Key Design Decisions Inferred from As-Built

1. **Versioning is immutable snapshots** — `DatasheetRecordVersion.is_locked`, `FormulaVersion.is_locked`, `ReportTemplate.version_number` all follow append-only versioning.

2. **Approval engine is generic** — `FormulaApproval.entity_type` discriminator allows reuse for `REPORT_TEMPLATE`, `TEST_REPORT`, `DATASHEET`, `JOB_CARD`.

3. **Segregation of duties is configurable** — `LaboratoryOperationalSettings.custom_settings.prevent_self_acceptance` pattern used in Inward and Submission services.

4. **State machines are configuration-driven** — `WorkflowStateDefinition` + `WorkflowTransition` tables; services should read from these, not hardcode.

5. **Audit trail is mandatory everywhere** — Every state transition creates typed audit record (`InwardStatusHistory`, `DatasheetSubmissionHistory`, `FormulaApproval`, `ConfigurationAuditLog`, `TestingAuditLog`).

6. **Section boundary enforcement** — Users with `effective_scope="assigned"` restricted to their sections via `LaboratoryEnabledTest.section_id`.

7. **Quality invariants are non-negotiable** — `ULR`, `JOB_CARD_NO`, `SAMPLE_ID`, `TEST_DATE`, `AUTHORIZED_SIGNATORY` must appear on every report.

8. **Downstream triggers are event-driven** — Acceptance → TestRequest creation; Datasheet approval → Report eligibility; all via direct service calls with `contextlib.suppress(Exception)`.

---

_End of workflow-as-built.md_
