# ADR-009: Cryptographic Signatory Digests, Customer Portal Security, SLA Escalation & Audit Hash Chains

- **Status:** Accepted
- **Date:** 2026-12-01
- **Module:** Module 8 (L8.7–L8.13)

## Context

Test report authorization, external customer delivery, SLA oversight, and auditor compliance exports must prevent self-approval, cross-customer data leakage, silent SLA bottlenecks, and post-export tampering.

## Decisions

1. **Authorized Signatory Digests & Segregation of Duties (L8.7–L8.9, Decision D2)**

   - Bind `AuthorizedSignatory` records (validity dates, category/test scopes, signature & stamp images) to templates via `ReportTemplateSignatory`.
   - Store a SHA-256 `signature_digest` binding HTML, PDF hash, snapshot JSON, and signatory identity inside `ReportSignature`.
   - Enforce configurable 3-way segregation of duties via `LaboratoryOperationalSettings.custom_settings["report_release_policy"]` (`generator != signatory != releaser`).

2. **Customer Portal Isolation & Non-PII Certificate Verification (L8.11, Decision D6)**

   - Enforce separate JWT audience (`AUDIENCE_CUSTOMER`) via `get_current_customer_context`, PostgreSQL RLS (`tenant_id`), and `TestReport.customer_id == ctx.customer_id`.
   - Never expose `DRAFT`, `PENDING_*`, or `REJECTED` reports to customers.
   - Serve PDFs using 15-minute (900s) S3 presigned URLs with an authenticated `/pdf` streaming endpoint fallback.
   - Expose unauthenticated `/portal/verify/{ulr_number}` returning strictly non-PII authenticity state (`RELEASED`, `WITHDRAWN`, `SUPERSEDED`, `UNRELEASED`, `NOT_FOUND`, `VERIFICATION_DISABLED` respecting `qr_code_verification_enabled`).

3. **Configurable Multi-Channel Notifications & Tiered SLA Escalation (L8.12, Decision D7)**

   - Reuse `in_app_notifications` and extend it alongside `EscalationLog` and Celery Beat (`notifications.escalate_overdue_workflows` every 3600s).
   - Store per-tenant turnaround thresholds (`technical_review_overdue_hours=24`, `quality_verification_overdue_hours=48`, `report_release_overdue_hours=72`, `escalation_cooldown_hours=12`) in `LaboratoryOperationalSettings.custom_settings`.

4. **Tamper-Evident ISO/IEC 17025 Audit Export Hash Chain (L8.13)**
   - Aggregate cross-module events (`inward_status_history`, `inward_acceptance_records`, `datasheet_submission_history`, `formula_approvals`, `testing_audit_logs`, `test_report_versions`, `report_signatures`, `configuration_audit_logs`, `report_delivery_logs`, `email_logs`, `customer_activity_logs`, `escalation_logs`) chronologically.
   - Chain each event sequentially using SHA-256 (`prev_event_hash -> event_hash`) and seal the full JSON/CSV export with `bundle_sha256` (`X-Audit-Bundle-SHA256`).

## Consequences

- Three-way segregation prevents any single user from generating, signing, and releasing a report when enabled.
- Third parties verifying a QR/ULR certificate confirm authenticity and SHA-256 checksums with zero customer PII exposure.
- Auditors can deterministically re-verify every JSON or CSV compliance dossier using `ReportAuditService.verify_dossier_integrity`.
