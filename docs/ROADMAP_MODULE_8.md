# Module 8 Implementation Roadmap

_Decisions + 14-part implementation plan with checkpoint criteria. Based on `workflow-as-built.md` and `reuse-matrix-module8.md`._

---

## 1. Key Decisions (Must Confirm Before Phase 1)

| #      | Decision                 | Options                                                                             | Recommendation                   | Rationale                                                                                         |
| ------ | ------------------------ | ----------------------------------------------------------------------------------- | -------------------------------- | ------------------------------------------------------------------------------------------------- |
| **D1** | **PDF Library**          | `weasyprint` / `reportlab` / `fpdf2`                                                | **`weasyprint`**                 | HTML/CSS templates (Jinja2), matches `EmailService` pattern, easier lab report layouts, mature    |
| **D2** | **Digital Signature**    | Image upload (base64/S3) / PKI cryptographic                                        | **Image upload (Phase 1)**       | Faster delivery, meets ISO 17025 visual signature requirement; PKI as Phase 2 enhancement         |
| **D3** | **ReportApproval Model** | Extend `FormulaApproval` (`entity_type="TEST_REPORT"`) / New `ReportApproval` table | **Extend `FormulaApproval`**     | Reuses generic approval engine, single audit trail table, consistent with `REPORT_TEMPLATE` usage |
| **D4** | **State Machine**        | `WorkflowStateDefinition` config-driven / Hardcoded in service                      | **Config-driven**                | Consistent with Module 7, allows lab-specific workflows without code changes                      |
| **D5** | **Report Versioning**    | Separate `TestReportVersion` table / Extend `TestReport` with JSONB versions        | **Separate `TestReportVersion`** | Matches `DatasheetRecordVersion`/`FormulaVersion` pattern, immutable snapshots, audit integrity   |
| **D6** | **Customer Portal Auth** | Extend existing customer auth / New portal-specific tokens                          | **Extend existing**              | Reuses `Customer` model, RLS via `InwardEntry` → `Customer` linkage                               |
| **D7** | **Escalation Timing**    | Fixed (24h/48h/72h) / Configurable via `LaboratoryOperationalSettings`              | **Configurable**                 | Different labs have different SLAs; follows `prevent_self_acceptance` pattern                     |
| **D8** | **ULR Generation**       | `NumberingService` with `REPORT` sequence / Custom UUID                             | **`NumberingService`**           | Concurrency-safe, human-readable (e.g., `RPT-2025-000123`), audit trail                           |

---

## 2. Implementation Sequence (14 Parts)

### Phase A: Foundation & Review Queue (L8.1–L8.4) — ~Week 1-2

_Builds directly on existing `SubmissionService`_

| Part     | Title                             | Checkpoint Criteria (Definition of Done)                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                               |
| -------- | --------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **L8.1** | Review Queue & Worklist API       | ✅ `GET /api/v1/testing/review/queue?stage=TECHNICAL_REVIEW\|QUALITY_VERIFICATION` returns paginated datasheets with execution metadata<br>✅ `GET /api/v1/testing/review/{datasheet_id}` returns full detail (versions, results, formulas, equipment, deviations)<br>✅ Role-based filtering: Technical Reviewer sees only `TECHNICAL_REVIEW`; Quality Manager sees only `QUALITY_VERIFICATION`<br>✅ Unit tests for queue filtering, pagination, RBAC                                                                                                                                |
| **L8.2** | Technical Review Decision API     | ✅ `POST /api/v1/testing/review/{datasheet_id}/decision` accepts `{decision: APPROVE\|RETURN_FOR_CORRECTION\|REQUEST_CLARIFICATION, reason_id?, remarks?}`<br>✅ `APPROVE` → creates locked version, status=`TECH_REVIEWED`, audit trail<br>✅ `RETURN_FOR_CORRECTION` → requires reason from `RETURN_CORRECTION` catalogue, creates new version, status=`RETURNED`<br>✅ `REQUEST_CLARIFICATION` → adds comment without version change, notifies technician<br>✅ Segregation: reviewer ≠ submitter (enforced)<br>✅ Integration test: full submit → review → return → resubmit cycle |
| **L8.3** | Quality Manager Verification API  | ✅ `POST /api/v1/testing/quality/verify/{datasheet_id}` accepts `{decision: APPROVE\|RETURN, reason_id?, remarks?}`<br>✅ Verifies **all datasheets for a job** before allowing report generation<br>✅ Creates `FormulaApproval` record with `entity_type="TEST_REPORT"`, stage=`VERIFIED`<br>✅ Status flow: `TECH_REVIEWED` → `QUALITY_VERIFIED` (config-driven via `WorkflowStateDefinition`)<br>✅ Segregation: verifier ≠ technical reviewer ≠ submitter<br>✅ Migration adds `TECH_REVIEWED`, `QUALITY_VERIFIED` to `DatasheetRecord` states                                    |
| **L8.4** | Datasheet Version Comparison View | ✅ `GET /api/v1/testing/review/{datasheet_id}/versions` — list all versions (reuse)<br>✅ `GET /api/v1/testing/review/{datasheet_id}/versions/{v1}/compare/{v2}` — field-level diff<br>✅ Diff highlights: parameter changes, computed result changes, formula version changes<br>✅ Frontend component: side-by-side visual diff with color coding<br>✅ Unit test: diff accuracy on nested JSON structures                                                                                                                                                                           |

---

### Phase B: Report Engine & Templates (L8.5–L8.7) — ~Week 3-5

_Core new development — PDF generation, templates, signatories_

| Part     | Title                             | Checkpoint Criteria (Definition of Done)                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                       |
| -------- | --------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **L8.5** | Test Report Generation Engine     | ✅ New `reports` module created with models: `TestReport`, `TestReportVersion`, `ReportSection`, `AuthorizedSignatory`<br>✅ `weasyprint` integrated (Dockerfile updated with cairo/pango deps)<br>✅ `ReportGenerationService.generate_report(job_card_id, template_id)` → produces PDF, stores in S3, returns `TestReportVersion`<br>✅ `ReportDataAssembler` collects: all datasheets for job, equipment, deviations, formulas, samples<br>✅ Quality invariants enforced: ULR, JOB_CARD_NO, SAMPLE_ID, TEST_DATE, AUTHORIZED_SIGNATORY present<br>✅ `NumberingService` generates ULR (e.g., `ULR-TC1234-2025-000123`) and Report No<br>✅ PDF renders correctly with: header (lab info, ULR), body (test results tables), footer (signatory, page numbers)<br>✅ Performance: <5s for job with 50 test executions<br>✅ Unit tests: data assembly, template rendering, PDF generation, quality validation |
| **L8.6** | Report Template Configuration API | ✅ `ReportTemplateService` extended: `category` field (`TEST_REPORT`, `CALIBRATION_CERTIFICATE`, `SAMPLING_REPORT`)<br>✅ Placeholder schema validation per category (required/optional placeholders)<br>✅ `GET /api/v1/reports/templates/{id}/preview` — renders HTML with sample data<br>✅ Template inheritance: base template + overrides via `parent_template_id`<br>✅ Versioning: create_version(), fork(), update() (reuse existing)<br>✅ Audit logging via `ConfigurationAuditLog` (reuse)<br>✅ Integration test: create template → version → preview → fork                                                                                                                                                                                                                                                                                                                                       |
| **L8.7** | Authorized Signatory Management   | ✅ `AuthorizedSignatory` model created with: employee link, designation, qualification, scope, digital_signature (base64/S3), validity dates, approval audit<br>✅ CRUD API: `POST/GET/PUT/DELETE /api/v1/reports/signatories` (lab admin only)<br>✅ Assignment: `POST /api/v1/reports/templates/{id}/signatories` — link signatories to templates<br>✅ Digital signature upload: `POST /api/v1/reports/signatories/{id}/signature` — accepts image, stores base64/S3<br>✅ Validation: signatory must be active, within validity dates, scope covers report test category<br>✅ Audit trail: `ConfigurationAuditLog` entries for all changes<br>✅ Integration test: create signatory → upload signature → assign to template → validate                                                                                                                                                                    |

---

### Phase C: Approval, Release & Archival (L8.8–L8.10) — ~Week 5-7

_Multi-stage approval with signatures, versioning, immutability_

| Part      | Title                              | Checkpoint Criteria (Definition of Done)                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                    |
| --------- | ---------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **L8.8**  | Report Preview & Digital Signature | ✅ `GET /api/v1/reports/{report_id}/versions/{version}/preview` — HTML preview (no PDF gen)<br>✅ `POST /api/v1/reports/{report_id}/versions/{version}/sign` — signatory applies digital signature<br>✅ Signature stored: `ReportSignature` linking report_version + signatory + signature_blob + timestamp + IP<br>✅ Segregation: generator ≠ signatory (enforced via `FormulaApproval` pattern)<br>✅ Status flow: `DRAFT` → `PENDING_SIGNATORY` → `SIGNED` (config-driven)<br>✅ Audit trail: `FormulaApproval` record with stage=`VERIFIED` (signatory), `approval_chain` updated<br>✅ Integration test: generate → preview → sign → verify signature stored                                                                                                         |
| **L8.9**  | Final Approval & Release API       | ✅ `POST /api/v1/reports/{report_id}/versions/{version}/release` — final approval by Lab Director/QM<br>✅ Preconditions: all datasheets `QUALITY_VERIFIED`, report `SIGNED`, signatory valid<br>✅ Segregation: generator ≠ signatory ≠ releaser (three distinct people)<br>✅ Creates `FormulaApproval` with stage=`APPROVED`, `entity_type="TEST_REPORT"`<br>✅ Locks report version: `is_locked=true`, `released_at`, `released_by_id`<br>✅ Status: `SIGNED` → `PENDING_RELEASE` → `RELEASED` (terminal)<br>✅ Rejection path: `REJECTED` with reason, requires amendment (new version)<br>✅ Triggers: customer notification (L8.12), portal availability (L8.11)<br>✅ Integration test: full flow submit → tech review → quality verify → generate → sign → release |
| **L8.10** | Report Archival & Versioning       | ✅ `TestReportVersion` model with: version_number, status, pdf_file_key, pdf_hash (SHA256), html_content, data_snapshot_json, template_id/version, generated_by/at, signed_by/at, released_by/at, is_locked<br>✅ Only latest DRAFT version editable; `RELEASED` versions immutable<br>✅ Amendment: `POST /api/v1/reports/{report_id}/amend` → creates new version from released, status=`DRAFT`<br>✅ Amendment audit: links to previous version, requires reason from `AMENDMENT` catalogue<br>✅ Retention: integrates with `Sample.retention_expiry_date`, soft-delete after expiry<br>✅ Integrity: `pdf_hash` verified on download, mismatch → alert<br>✅ Integration test: release → amend → release v2 → verify v1 immutable, v2 current                          |

---

### Phase D: Customer Portal & Notifications (L8.11–L8.12) — ~Week 7-8

| Part      | Title                              | Checkpoint Criteria (Definition of Done)                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                         |
| --------- | ---------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **L8.11** | Customer Portal Report Access      | ✅ Customer auth extended: RLS policy on `TestReport` via `TestExecution` → `InwardEntry` → `Customer`<br>✅ `GET /api/v1/portal/reports` — paginated, filterable by date, test, status (`RELEASED` only)<br>✅ `GET /api/v1/portal/reports/{id}` — report metadata (no PDF)<br>✅ `GET /api/v1/portal/reports/{id}/download` — returns pre-signed S3 URL (15 min TTL)<br>✅ `GET /api/v1/portal/verify/{ulr}` — public endpoint, returns report metadata + signatory for certificate verification<br>✅ Frontend: report list page, PDF viewer (PDF.js), download button, verify page<br>✅ Audit: `TestingAuditLog` entry on every view/download with customer_id, IP<br>✅ Integration test: customer login → list reports → view → download → verify ULR                                                     |
| **L8.12** | Notification & Escalation Pipeline | ✅ Event-driven notifications: review_assigned, review_decision, quality_verified, report_generated, report_signed, report_released, report_ready (customer)<br>✅ `EmailService` templates for each event (Jinja2, reuse existing)<br>✅ Celery tasks: `notify_review_assigned`, `notify_report_ready`, `escalate_overdue_reviews`<br>✅ Celery Beat schedule: `escalate_overdue_reviews` runs every 30 min<br>✅ Escalation rules configurable via `LaboratoryOperationalSettings.custom_settings.escalation_rules`<br>✅ Default rules: tech review >24h → section head; quality verify >48h → QM; release >72h → lab director<br>✅ In-app notification store (new `Notification` model) for WebSocket delivery<br>✅ Integration test: overdue review → escalation email sent → in-app notification created |

---

### Phase E: Compliance & Quality (L8.13–L8.14) — ~Week 8-9

| Part      | Title                             | Checkpoint Criteria (Definition of Done)                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                     |
| --------- | --------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **L8.13** | Audit Trail & Compliance Export   | ✅ `ReportAuditLog` (or `TestingAuditLog` with `entity_type="TEST_REPORT"`) captures: generation, preview, sign, release, download, verify, amendment<br>✅ `GET /api/v1/reports/{report_id}/audit-export` — returns structured JSON with complete trail<br>✅ Export includes: all datasheet versions, formula versions, equipment usage, deviations, signatures, timestamps, actors, IP addresses<br>✅ Hash chain integrity: each export includes SHA256 of previous export for tamper evidence<br>✅ ISO 17025 compliance: export format matches standard annex requirements<br>✅ Frontend: audit timeline viewer with expandable entries<br>✅ Integration test: full flow → export → verify completeness & hash chain |
| **L8.14** | Integration Tests & Documentation | ✅ Unit tests: all services (>80% coverage)<br>✅ API tests: all 14 endpoint groups (reuse `test_unified_identity_auth.py` patterns)<br>✅ Integration test: full end-to-end flow (reuse `test_demo_logins.py` pattern)<br>✅ PDF snapshot tests: `pdfminer.six` extracts text, compares to expected<br>✅ Performance test: report generation <5s (50 tests), <10s (100 tests)<br>✅ OpenAPI spec complete (auto-generated)<br>✅ ADRs written: PDF library choice, signature approach, approval model, state machine<br>✅ User guides: Lab Staff (review/verify/sign), Customer (portal access), Admin (templates/signatories)                                                                                            |

---

## 3. Cross-Cutting Technical Tasks

| Task                                                         | When                                     | Owner   |
| ------------------------------------------------------------ | ---------------------------------------- | ------- |
| Add `weasyprint` + system deps to Dockerfile                 | Before L8.5                              | Backend |
| Create Alembic migrations for all new models                 | Per part (L8.3, L8.5, L8.7, L8.8, L8.10) | Backend |
| Extend `WorkflowStateDefinition` seeds for `REPORT` workflow | Before L8.3                              | Backend |
| Extend `ReasonCatalogue` seeds for Module 8 categories       | Before L8.2                              | Backend |
| Add `REPORT` to `NumberingEntityType` enum                   | Before L8.5                              | Backend |
| Configure Celery Beat schedule                               | Before L8.12                             | Backend |
| Add RLS policies for `TestReport` / `TestReportVersion`      | Before L8.11                             | Backend |
| Update `packages/api-client` with new endpoints              | Per part                                 | Shared  |
| Update `packages/shared-types` with new DTOs                 | Per part                                 | Shared  |

---

## 4. Milestone Gates (User Confirmation Points)

| Gate       | After Part | Deliverable                                                                                     |
| ---------- | ---------- | ----------------------------------------------------------------------------------------------- |
| **Gate 1** | L8.4       | Review queue + decision + verification + comparison working end-to-end on datasheets            |
| **Gate 2** | L8.7       | Report generation engine + templates + signatories working; PDF renders with quality invariants |
| **Gate 3** | L8.10      | Full approval chain working: generate → sign → release → amendment → archival                   |
| **Gate 4** | L8.12      | Customer portal access + notifications + escalation working                                     |
| **Gate 5** | L8.14      | All tests passing, documentation complete, ready for production                                 |

---

## 5. Risk Register

| Risk                                                      | Impact | Likelihood | Mitigation                                                             |
| --------------------------------------------------------- | ------ | ---------- | ---------------------------------------------------------------------- |
| `weasyprint` system deps fail in CI/CD                    | High   | Medium     | Test Docker build early; fallback to `reportlab` if blocked            |
| PDF rendering quality (fonts, layout)                     | High   | Medium     | Invest in template CSS; use `@font-face` for lab-standard fonts        |
| Segregation of duties edge cases (same person multi-role) | Medium | High       | Configurable per lab via `LaboratoryOperationalSettings`; test matrix  |
| Customer portal RLS performance at scale                  | Medium | Low        | Index `TestReport.customer_id` (via join); materialized view if needed |
| ULR collision in concurrent generation                    | Low    | Low        | `NumberingService` uses `SELECT FOR UPDATE`; test concurrency          |
| Digital signature legal validity                          | Medium | Low        | Phase 1: image-based (ISO 17025 accepted); Phase 2: PKI option         |

---

## 6. Resource Estimate

| Role              | Phase A (L8.1-4) | Phase B (L8.5-7) | Phase C (L8.8-10) | Phase D (L8.11-12) | Phase E (L8.13-14) | Total        |
| ----------------- | ---------------- | ---------------- | ----------------- | ------------------ | ------------------ | ------------ |
| Backend Engineer  | 5 days           | 12 days          | 8 days            | 6 days             | 4 days             | **35 days**  |
| Frontend Engineer | 3 days           | 5 days           | 3 days            | 8 days             | 2 days             | **21 days**  |
| QA/DevOps         | 1 day            | 2 days           | 1 day             | 2 days             | 3 days             | **9 days**   |
| **Total**         | **9 days**       | **19 days**      | **12 days**       | **16 days**        | **9 days**         | **~65 days** |

_Note: Estimates assume 1 backend + 1 frontend + shared QA. Parallelizable within phases._

---

## 7. Next Steps

1. **Confirm Decisions D1–D8** — User reviews and approves/rejects each
2. **Phase 1 Kickoff** — Start L8.1 implementation upon confirmation
3. **Weekly Checkpoints** — Demo at each Gate; adjust scope/timeline as needed

---

_End of ROADMAP_MODULE_8.md_
