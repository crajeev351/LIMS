# Module 8 User & Operations Runbook

Covers day-to-day workflows across **Testing Technicians**, **Technical Reviewers**, **Quality Managers**, **Authorized Signatories**, **Lab Directors / Admins**, **External Customers**, and **Platform Operations**.

---

## 1. Laboratory Staff Workflows (L8.1 – L8.10)

### 1.1 Submitting & Reviewing Datasheets (`/lab/testing` & `/lab/testing/review-queue`)

1. **Technician** completes bench observations, formula evaluation, and pre-submission validation, then clicks **Submit for Review** (`POST /api/v1/lab/datasheets/{id}/submit`).
2. **Technical Reviewer / Section Head** opens `/lab/testing/review-queue` (`TECHNICAL_REVIEW` stage), inspects measurements, equipment calibration snapshots, and deviations, then records:
   - `APPROVE` -> locks datasheet in `APPROVED` state (`POST /api/v1/lab/datasheets/{id}/decision`).
   - `RETURN_FOR_CORRECTION` -> unlocks datasheet with catalogue reason (`RETURN_CORRECTION`) and notifies technician (`DATASHEET_RETURNED`).
   - `REQUEST_CLARIFICATION` -> logs audit comment without unlocking.
3. **Quality Manager** reviews `QUALITY_VERIFICATION` stage and verifies datasheets (`POST /api/v1/lab/datasheets/{id}/verify`) creating `FormulaApproval(entity_type="TEST_REPORT")` and moving status to `QUALITY_VERIFIED`.
4. Any two datasheet versions can be compared side-by-side via **Version Comparison** (`GET /api/v1/lab/datasheets/{id}/versions/{v1}/compare/{v2}`).

### 1.2 Report Generation, Preview & Digital Signature (`/lab/reports/preview`)

1. Once all job card datasheets reach `QUALITY_VERIFIED`, click **Generate Test Report** (`POST /api/v1/reports/generate`).
2. Submit report for signatory review (`POST /api/v1/reports/{id}/submit-for-signatory`).
3. **Authorized Signatory** opens `/lab/reports/preview`, inspects rendered HTML (`GET /api/v1/reports/{id}/preview`), selects registered profile or live signature pad capture, and signs (`POST /api/v1/reports/{id}/sign`).
4. Signatory or coordinator submits signed report for final release (`POST /api/v1/reports/{id}/submit-for-release`).

### 1.3 Final Release, Revisions, Archival & Compliance Export (`/lab/reports/release-queue`, `/lab/reports/register`)

1. **Lab Director / Quality Manager** opens `/lab/reports/release-queue`, confirms the mandatory release checklist (`VERIFY_QUALITY_INVARIANTS`, `VERIFY_SIGNATURE_DIGEST`, `VERIFY_CUSTOMER_METADATA`), and executes **Approve & Release** (`POST /api/v1/reports/{id}/approve-release`).
   - Report becomes permanently locked (`RELEASED`).
   - Customer Portal publication and `report_ready` email trigger automatically.
2. In `/lab/reports/register`, auditors and report managers can:
   - Issue controlled revisions `-R1`, `-R2` (`POST /api/v1/lab/reports/{id}/revise`) with mandatory justification.
   - Apply retention schedules (`ISO_17025_DEFAULT`, `NABL_EXTENDED_7Y`, `REGULATORY_10Y`, `SAMPLE_LINKED`) or place `LEGAL_HOLD` (`PUT /api/v1/lab/reports/{id}/retention`, `POST /api/v1/lab/reports/{id}/archive`).
   - Re-send notifications (`POST /api/v1/lab/reports/{id}/send`) and review delivery logs.
   - Inspect the ISO/IEC 17025 Audit Trail timeline and download hash-chained `JSON` or `CSV` compliance dossiers (`GET /api/v1/lab/reports/{id}/audit-export`).

---

## 2. Administrator Configuration (L8.6, L8.7, L8.9, L8.12)

- **Report Templates (`/lab/settings/report-templates`):** Manage `TEST_REPORT`, `CALIBRATION_CERTIFICATE`, and `SAMPLING_REPORT` templates, category placeholders, parent inheritance, versions, and HTML preview.
- **Authorized Signatories (`/lab/settings/signatories`):** Create signatory records with NABL scope/validity dates, upload signature & stamp images, and assign default/mandatory signatories to templates.
- **Release Segregation Policy (`/lab/reports/release-queue`):** Toggle `require_signatory_distinct_from_generator`, `require_releaser_distinct_from_generator`, `require_releaser_distinct_from_signatory`, and `allow_direct_release_from_signed`.
- **Notifications & SLA Escalation (`/lab/notifications`):** Configure `technical_review_overdue_hours` (24h), `quality_verification_overdue_hours` (48h), `report_release_overdue_hours` (72h), `escalation_cooldown_hours` (12h), email/WhatsApp toggles, and trigger manual SLA sweeps (`POST /api/v1/notifications/escalations/run`).

---

## 3. External Customer Portal & Public Verification (L8.11)

- **Customer Portal (`/customer/reports`):** Signed-in customers filter their `RELEASED` reports, preview HTML certificates, download signed PDFs (15-minute presigned S3 link or authenticated stream), and confirm receipt (`POST /api/v1/customer-portal/reports/{id}/acknowledge`).
- **Public ULR / QR Verification (`/customer/verify` & `/api/v1/portal/verify/{ulr_number}`):** Unauthenticated third parties verify certificate authenticity (`RELEASED`, `SUPERSEDED`, `WITHDRAWN`, `UNRELEASED`, `NOT_FOUND`) and SHA-256 PDF checksum without exposing customer PII.

---

## 4. Background Automation & Celery Operations

- **Celery Beat Schedule (`notifications-escalate-overdue-workflows-hourly`):** Runs every `3600.0`s on queue `scheduled` invoking `notifications.escalate_overdue_workflows`.
- **Worker Queues:** Start Celery workers with `--queues=default,reports,notifications,scheduled` and ensure Mailpit / SMTP env vars (`SMTP_HOST`, `SMTP_PORT`) and S3/MinIO (`S3_ENDPOINT_URL`, `S3_PRESIGNED_URL_EXPIRE_SECONDS=900`) are active.
