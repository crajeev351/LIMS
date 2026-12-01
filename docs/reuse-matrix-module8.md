# Module 8 Reuse Matrix

_Mapping existing code to Module 8 requirements (L8.1–L8.14). Green = reuse as-is, Yellow = extend/adapt, Red = build new._

---

## Reuse Matrix Summary

| Module 8 Part | Requirement                        | Existing Asset                                                           | Reuse Level           | Effort Estimate |
| ------------- | ---------------------------------- | ------------------------------------------------------------------------ | --------------------- | --------------- |
| **L8.1**      | Review Queue & Worklist API        | `SubmissionService.get_review_queue()`, `get_review_datasheet_detail()`  | 🟢 **Reuse**          | Low             |
| **L8.2**      | Technical Review Decision API      | `SubmissionService.submit_datasheet()`, `return_for_correction()`        | 🟢 **Reuse**          | Low             |
| **L8.3**      | Quality Manager Verification API   | `SubmissionService.approve_datasheet()` + `FormulaApproval` engine       | 🟡 **Extend**         | Medium          |
| **L8.4**      | Datasheet Version Comparison View  | `SubmissionService.get_datasheet_versions()`, `get_version_snapshot()`   | 🟢 **Reuse**          | Low             |
| **L8.5**      | Test Report Generation Engine      | **None** — `ReportTemplateService` exists but no PDF generation          | 🔴 **New**            | High            |
| **L8.6**      | Report Template Configuration API  | `ReportTemplateService` (CRUD, versioning, quality validation)           | 🟢 **Reuse**          | Low             |
| **L8.7**      | Authorized Signatory Management    | **None** — referenced in quality fields but no model                     | 🔴 **New**            | Medium          |
| **L8.8**      | Report Preview & Digital Signature | `FormulaApproval` pattern + **new** PDF preview                          | 🟡 **Extend**         | High            |
| **L8.9**      | Final Approval & Release API       | `SubmissionService.approve_datasheet()` pattern + `FormulaApproval`      | 🟡 **Extend**         | Medium          |
| **L8.10**     | Report Archival & Versioning       | `ReportTemplate` versioning pattern + **new** report versions            | 🟡 **Extend**         | Medium          |
| **L8.11**     | Customer Portal Report Access      | **None** — customer portal exists for login only                         | 🔴 **New**            | High            |
| **L8.12**     | Notification & Escalation Pipeline | `EmailService` + **new** Celery scheduled tasks                          | 🟡 **Extend**         | Medium          |
| **L8.13**     | Audit Trail & Compliance Export    | `TestingAuditLog`, `ConfigurationAuditLog`, `DatasheetSubmissionHistory` | 🟢 **Reuse/Extend**   | Low-Medium      |
| **L8.14**     | Integration Tests & Documentation  | Existing test patterns in `tests/api/test_unified_identity_auth.py`      | 🟢 **Reuse patterns** | Medium          |

---

## Detailed Mapping by Part

### L8.1: Review Queue & Worklist API 🟢 REUSE

**Existing:**

- `SubmissionService.get_review_queue(db, tenant_id, section_id, status, page, page_size)` — returns paginated `DatasheetRecord` with `status=SUBMITTED`
- `SubmissionService.get_review_datasheet_detail(db, tenant_id, datasheet_id)` — returns full datasheet with versions, results, formula lineage, equipment, deviations

**Needed additions:**

- Filter by review stage: `TECHNICAL_REVIEW` vs `QUALITY_VERIFICATION`
- Include `TestExecution` metadata (sample, customer, test name, dates)
- Role-based queue: Technical Reviewer sees `TECHNICAL_REVIEW` queue; Quality Manager sees `QUALITY_VERIFICATION` queue
- WebSocket/real-time updates (optional, Phase 2)

**Files to extend:**

- `apps/api/app/modules/testing_execution/submission_service.py` — add stage filter
- `apps/api/app/modules/testing_execution/schemas.py` — add `ReviewQueueItem`, `ReviewStage` enum
- `apps/api/app/modules/testing_execution/router.py` — add `/review/queue`, `/review/{datasheet_id}` endpoints

---

### L8.2: Technical Review Decision API 🟢 REUSE

**Existing:**

- `SubmissionService.submit_datasheet(db, tenant_id, datasheet_id, data, actor_id)` — creates locked version, sets `SUBMITTED`, audit trail
- `SubmissionService.return_for_correction(db, tenant_id, datasheet_id, reason_id, remarks, actor_id)` — requires reason from catalogue, creates new version, sets `RETURNED`

**Needed additions:**

- Decision enum: `APPROVE` | `RETURN_FOR_CORRECTION` | `REQUEST_CLARIFICATION`
- `REQUEST_CLARIFICATION` — new action: adds comment without version change, notifies technician
- Reason catalogue integration: `ReasonCatalogue.category = "RETURN_CORRECTION"` for returns, `"CLARIFICATION"` for clarifications
- Segregation of duties: already enforced in `approve_datasheet()` — reviewer ≠ submitter

**Files to extend:**

- `submission_service.py` — add `review_decision()` method wrapping submit/return/clarify
- `schemas.py` — `TechnicalReviewDecisionRequest`, `ReviewDecisionResponse`

---

### L8.3: Quality Manager Verification API 🟡 EXTEND

**Existing:**

- `SubmissionService.approve_datasheet(db, tenant_id, datasheet_id, actor_id)` — segregation check, locks version, sets `APPROVED`, audit trail
- `FormulaApproval` model — generic approval engine with stages `SUBMITTED` → `VERIFIED` → `APPROVED`

**Gap:** Module 7 `approve_datasheet()` does single-step approval. Module 8 needs two-stage:

1. Technical Review (L8.2) → `DatasheetRecord.status = TECH_REVIEWED`
2. Quality Manager Verification → `DatasheetRecord.status = QUALITY_VERIFIED`

**Approach:**

- Extend `DatasheetRecord` status enum: add `TECH_REVIEWED`, `QUALITY_VERIFIED` (via `WorkflowStateDefinition` config)
- Create `ReportApproval` model (specialized `FormulaApproval` for `entity_type="TEST_REPORT"`)
- Quality Manager verifies **all datasheets for a job** before report generation eligibility

**Files to create/extend:**

- `apps/api/app/modules/testing_execution/models.py` — add `ReportApproval` model (or extend `FormulaApproval` usage)
- `submission_service.py` — add `verify_quality()` method
- `schemas.py` — `QualityVerificationRequest`, `QualityVerificationResponse`
- Migration for new datasheet states

---

### L8.4: Datasheet Version Comparison View 🟢 REUSE

**Existing:**

- `SubmissionService.get_datasheet_versions(db, tenant_id, datasheet_id)` — returns list of versions with metadata
- `SubmissionService.get_version_snapshot(db, tenant_id, datasheet_id, version_number)` — returns full `data_json` + `computed_results_json`

**Needed additions:**

- Side-by-side diff API: `compare_versions(datasheet_id, version_a, version_b)` → field-level diff
- Highlight changed parameters, computed results, formula versions
- Visual diff in frontend (React component)

**Files to extend:**

- `submission_service.py` — add `compare_versions()` returning structured diff
- `schemas.py` — `VersionDiffResponse`, `FieldDiff` model
- Frontend: new comparison view component

---

### L8.5: Test Report Generation Engine 🔴 NEW

**Missing entirely:**

- No PDF generation library installed (checked: reportlab, weasyprint, fpdf2, pypdf not in deps)
- `ReportTemplateService` manages templates but no rendering engine
- No `Report` or `TestReport` model exists

**Required:**

1. **PDF Library Decision** — choose one:

   - `reportlab` — pure Python, flexible, mature, lower-level
   - `weasyprint` — HTML/CSS → PDF, easier templates, needs system deps (cairo, pango)
   - `fpdf2` — pure Python, simple, good for basic reports
   - **Recommendation: `weasyprint`** — templates as Jinja2 HTML/CSS, matches `EmailService` pattern, easier for lab report layouts

2. **Models to create:**

   - `TestReport` — master report per job card
   - `TestReportVersion` — immutable snapshots (like `DatasheetRecordVersion`)
   - `ReportSection` — composed sections (header, results, footer, signatory)

3. **Engine components:**

   - `ReportGenerationService` — orchestrates data gathering, template rendering, PDF generation
   - `ReportDataAssembler` — collects all datasheets for a job, computes summaries, applies quality invariants
   - `PDFRenderer` — wraps weasyprint, handles fonts, page layout, watermarks
   - `NumberingService` integration for `REPORT` sequence (e.g., `RPT-2025-000123`)

4. **Quality invariants enforcement** (from `ReportTemplateService.normalize_and_validate_quality_fields`):
   - ULR (Unique Lab Report number)
   - JOB_CARD_NO
   - SAMPLE_ID
   - TEST_DATE
   - AUTHORIZED_SIGNATORY

**Files to create:**

- `apps/api/app/modules/reports/` — new module
  - `models.py` — `TestReport`, `TestReportVersion`, `ReportSection`, `AuthorizedSignatory`
  - `schemas.py` — request/response DTOs
  - `generation_service.py` — core engine
  - `pdf_renderer.py` — weasyprint wrapper
  - `data_assembler.py` — collects data from Module 7
  - `router.py` — endpoints
  - `migrations/` — alembic migration

---

### L8.6: Report Template Configuration API 🟢 REUSE

**Existing (`ReportTemplateService`):**

- `create_template()` — enforces quality invariants, version 1
- `create_version()` — new version from existing, increments version_number
- `fork_template()` — copy to new template
- `update_template()` — only DRAFT versions
- `delete_template()` — soft delete
- `get_template()`, `list_templates()`, `get_version()`
- Audit logging via `ConfigurationAuditLog`

**Needed additions:**

- Template categories: `"TEST_REPORT"`, `"CALIBRATION_CERTIFICATE"`, `"SAMPLING_REPORT"`
- Placeholder schema validation — define required placeholders per category
- Preview endpoint — render template with sample data (HTML for preview, PDF for final)
- Template inheritance — base template + overrides

**Files to extend:**

- `apps/api/app/modules/catalogues/report_template_service.py` — add category, preview
- `report_template_schemas.py` — add `TemplateCategory`, `PlaceholderSchema`
- `router.py` — add preview endpoint

---

### L8.7: Authorized Signatory Management 🔴 NEW

**Current state:** Only referenced in `QUALITY_FIELD_ALIASES` as `"AUTHORIZED_SIGNATORY"` — no model, no management.

**Required model (`AuthorizedSignatory`):**

```python
class AuthorizedSignatory(Base):
    tenant_id: UUID
    employee_id: UUID (FK to EmployeeProfile)
    name: str
    designation: str
    qualification: str
    authorization_scope: list[str]  # test categories, methods, or "ALL"
    digital_signature: str  # base64 encoded image or reference to stored file
    is_active: bool
    authorized_from: date
    authorized_to: date | None
    approved_by_id: UUID  # lab director who authorized
    approved_at: datetime
```

**Required API:**

- CRUD for signatories (lab admin only)
- Assignment to report templates (which signatories valid for which templates)
- Digital signature upload/management
- Audit trail for authorization changes

**Files to create:**

- `apps/api/app/modules/reports/models.py` — add `AuthorizedSignatory`
- `schemas.py` — CRUD DTOs
- `signatory_service.py` — business logic
- `router.py` — endpoints
- Migration

---

### L8.8: Report Preview & Digital Signature 🟡 EXTEND

**Existing patterns:**

- `FormulaApproval` — multi-stage approval with digital signatures (stored in `approval_chain`)
- `EmailService` — Jinja2 HTML rendering (preview pattern)

**New requirements:**

1. **HTML Preview** — render report template with actual data (no PDF generation)
2. **Digital Signature Capture** — signatory signs off on report version
3. **Signature Verification** — cryptographic validation (optional, Phase 2)

**Approach:**

- Extend `ReportGenerationService` with `generate_preview_html()` — same template, sample data
- Create `ReportSignature` model linking `TestReportVersion` + `AuthorizedSignatory` + signature blob + timestamp
- Use `FormulaApproval.approval_chain` pattern for audit trail

**Files to create/extend:**

- `generation_service.py` — add `generate_preview_html()`
- `models.py` — add `ReportSignature`
- `schemas.py` — `PreviewRequest`, `SignatureRequest`, `SignatureResponse`

---

### L8.9: Final Approval & Release API 🟡 EXTEND

**Existing pattern:**

- `SubmissionService.approve_datasheet()` — segregation check, lock, audit
- `FormulaApproval` — stages `SUBMITTED` → `VERIFIED` → `APPROVED`

**Module 8 flow:**

1. All datasheets for job → `QUALITY_VERIFIED` (L8.3)
2. Report generated → `DRAFT` (L8.5)
3. Authorized Signatory reviews → signs → `SIGNED`
4. Lab Director / Quality Manager final approval → `RELEASED`
5. Report becomes immutable, available on customer portal

**New states for `TestReport` (via `WorkflowStateDefinition`):**

- `DRAFT` → `PENDING_SIGNATORY` → `SIGNED` → `PENDING_RELEASE` → `RELEASED` (terminal)
- Rejection paths at any stage → `REJECTED` (terminal, requires amendment)

**Segregation rules:**

- Author (who generated) ≠ Signatory ≠ Final Approver
- Configurable via `LaboratoryOperationalSettings.custom_settings`

**Files to create/extend:**

- `models.py` — `TestReport` status enum aligned with workflow states
- `generation_service.py` — `submit_for_signatory()`, `apply_signature()`, `release_report()`
- `router.py` — endpoints for each stage

---

### L8.10: Report Archival & Versioning 🟡 EXTEND

**Existing pattern:**

- `DatasheetRecordVersion` — immutable snapshots with `is_locked`
- `FormulaVersion` — `is_locked`, `published_at`, version lineage
- `ReportTemplate` — `version_number`, `is_current`, `superseded_by_id`

**New: `TestReportVersion` model:**

```python
class TestReportVersion(Base):
    report_id: UUID
    version_number: int
    status: str  # DRAFT, PENDING_SIGNATORY, SIGNED, PENDING_RELEASE, RELEASED, REJECTED
    pdf_file_key: str  # S3 key
    pdf_hash: str  # SHA256 for integrity
    html_content: str  # stored for re-rendering
    data_snapshot_json: dict  # all datasheet data at generation time
    template_id: UUID
    template_version: int
    generated_by_id: UUID
    generated_at: datetime
    signed_by_id: UUID | None
    signed_at: datetime | None
    released_by_id: UUID | None
    released_at: datetime | None
    is_locked: bool  # true from SIGNED onward
```

**Features:**

- Only latest version editable (DRAFT)
- `RELEASED` versions immutable, served to customer portal
- Amendment creates new version (like `DatasheetRecordVersion`)
- Retention policy integration (from `Sample.retention_expiry_date`)

**Files to create:**

- `models.py` — `TestReportVersion`
- `generation_service.py` — version management
- Migration

---

### L8.11: Customer Portal Report Access 🔴 NEW

**Current state:** Customer portal exists (`apps/web/app/customer/login/page.tsx`) but only for login/invitations.

**Required:**

1. **Report list** — paginated, filterable by date, test, status
2. **Report view** — PDF viewer in browser
3. **Download** — secure, signed URL (S3 pre-signed)
4. **Certificate verification** — public verify endpoint with ULR
5. **Notifications** — email when report released

**Security:**

- RLS on `TestReport` by `customer_id` (via `TestExecution` → `InwardEntry` → `Customer`)
- Pre-signed S3 URLs with short TTL (15 min)
- Audit log every view/download (`TestingAuditLog`)

**Files to create:**

- `apps/api/app/modules/reports/portal_service.py` — customer-facing queries
- `router.py` — `/portal/reports`, `/portal/reports/{id}/download`, `/portal/verify/{ulr}`
- Frontend: `apps/web/app/(customer)/reports/` pages
- `EmailService` template for "Report Ready"

---

### L8.12: Notification & Escalation Pipeline 🟡 EXTEND

**Existing:**

- `EmailService` — Jinja2 templates, SMTP, `email_logs` audit
- Celery queues: `default`, `reports`, `notifications`, `billing`, `ai`, `scheduled`

**New requirements:**

1. **Event-driven notifications** — on review assignment, decision, report ready, escalation
2. **Scheduled escalation** — Celery Beat task checking overdue reviews
3. **Multi-channel** — email + in-app (WebSocket) + optional SMS/WhatsApp

**Escalation rules (configurable via `LaboratoryOperationalSettings`):**

- Technical Review overdue > 24h → escalate to Section Head
- Quality Verification overdue > 48h → escalate to Quality Manager
- Report release overdue > 72h → escalate to Lab Director

**Files to create/extend:**

- `apps/api/app/modules/notifications/` — new `escalation_service.py`
- `apps/api/app/modules/reports/notification_service.py` — report-specific notifications
- Celery tasks in `apps/api/app/tasks/` — `escalate_overdue_reviews`, `notify_report_ready`
- Celery Beat schedule in `apps/api/app/core/celery_app.py`

---

### L8.13: Audit Trail & Compliance Export 🟢 REUSE/EXTEND

**Existing audit sources:**

| Log Table                    | Covers                        | Module 8 Relevance                        |
| ---------------------------- | ----------------------------- | ----------------------------------------- |
| `TestingAuditLog`            | All testing execution actions | Datasheet submissions, reviews, approvals |
| `DatasheetSubmissionHistory` | Datasheet lifecycle           | L8.1-L8.4, L8.9                           |
| `FormulaApproval`            | Formula approval chain        | Pattern for `ReportApproval`              |
| `ConfigurationAuditLog`      | Template changes              | L8.6                                      |
| `InwardStatusHistory`        | Inward acceptance             | Upstream traceability                     |
| `InwardAcceptanceRecord`     | Quality acceptance decisions  | Upstream traceability                     |
| `email_logs`                 | Notification delivery         | L8.12                                     |

**New: `ReportAuditLog`** (or extend `TestingAuditLog` with `entity_type="TEST_REPORT"`):

- Report generation, preview, signature, release, download, verification

**Compliance Export (ISO 17025):**

- Structured JSON/CSV export of complete audit trail for a report
- Includes: all datasheet versions, formula versions, equipment, deviations, signatures, timestamps, actors
- Digital signature for export integrity (hash chain)

**Files to create/extend:**

- `reports/audit_service.py` — `export_report_audit_trail(report_id)` → structured JSON
- `router.py` — `/reports/{id}/audit-export`
- Frontend: audit trail viewer

---

### L8.14: Integration Tests & Documentation 🟢 REUSE PATTERNS

**Existing test patterns:**

- `tests/api/test_unified_identity_auth.py` — API test structure, fixtures
- `tests/conftest.py` — database fixtures, auth overrides
- `scripts/test_demo_logins.py` — integration test script

**Required test coverage:**

| Test Type   | Target                                                                   | Pattern Source                               |
| ----------- | ------------------------------------------------------------------------ | -------------------------------------------- |
| Unit        | `ReportGenerationService`, `PDFRenderer`, `DataAssembler`                | New                                          |
| API         | All L8.1-L8.13 endpoints                                                 | `test_unified_identity_auth.py`              |
| Integration | Full flow: submit → review → verify → generate → sign → release → portal | `test_demo_logins.py`                        |
| PDF         | Snapshot testing of generated PDFs                                       | New (use `pdfminer.six` for text extraction) |
| Performance | Report generation < 5s for 50 tests                                      | New                                          |

**Documentation:**

- OpenAPI spec (auto-generated from FastAPI)
- Architecture decision records (ADRs) for PDF library, signature approach
- User guide for lab staff (review, verify, sign)
- Customer portal guide

---

## Effort Summary

| Category                   | Parts                          | Estimate        |
| -------------------------- | ------------------------------ | --------------- |
| **Reuse (low effort)**     | L8.1, L8.2, L8.4, L8.6, L8.13  | ~3-4 days       |
| **Extend (medium effort)** | L8.3, L8.8, L8.9, L8.10, L8.12 | ~8-10 days      |
| **New (high effort)**      | L8.5, L8.7, L8.11              | ~10-14 days     |
| **Tests & Docs**           | L8.14                          | ~3-5 days       |
| **Total**                  | 14 parts                       | **~24-33 days** |

---

## Critical Dependencies (Must Decide Before L8.5)

1. **PDF Library** — `weasyprint` (recommended) vs `reportlab` vs `fpdf2`

   - `weasyprint` needs system deps (cairo, pango, gdk-pixbuf) — Dockerfile updates needed
   - `reportlab` pure Python, more code for layout
   - Decision affects L8.5, L8.8, L8.10

2. **Digital Signature Approach** — Image upload vs cryptographic (PKI)

   - Simple: base64 PNG/JPG stored in DB/S3
   - Advanced: PKI with certificate validation (Phase 2)
   - Decision affects L8.7, L8.8, L8.9

3. **ReportApproval Model** — Extend `FormulaApproval` vs new `ReportApproval`

   - Extend: add `entity_type="TEST_REPORT"`, use existing table
   - New: separate table, cleaner separation
   - Decision affects L8.3, L8.9

4. **State Machine Config** — Use `WorkflowStateDefinition` for `REPORT` workflow?
   - Yes: fully config-driven, consistent with Module 7
   - No: hardcode in service (faster initial, technical debt)
   - Decision affects L8.3, L8.9

---

_End of reuse-matrix-module8.md_
