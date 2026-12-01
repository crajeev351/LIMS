# ADR-008: HTML/CSS PDF Rendering, Immutable Report Versions & Config-Driven State Machine

- **Status:** Accepted
- **Date:** 2026-12-01
- **Module:** Module 8 (Technical Review, Verification, Report Generation & Archival)

## Context

ISO/IEC 17025 accredited laboratories require NABL-compliant test reports combining structured datasheet measurements, calibrated equipment snapshots, deviations, calculated formula outputs, headers/footers, and authorized signatory blocks. At the same time, issued certificates must remain legally immutable across revisions and customer portal retrievals.

## Decisions

1. **HTML/CSS + Jinja2 + WeasyPrint Pipeline (Decision D1)**

   - Render authoritative report HTML via Jinja2 templates configured per `ReportTemplate` category (`TEST_REPORT`, `CALIBRATION_CERTIFICATE`, `SAMPLING_REPORT`) and inheritance (`parent_template_id`).
   - Generate deterministic binary PDFs via `weasyprint` with a compliant pure-Python `%PDF-1.4` fallback when Cairo/Pango system dependencies are unavailable.
   - Store rendered PDFs in tenant-scoped S3 object storage (`tenants/<tenant_id>/reports/...`) alongside `pdf_hash_sha256` and `pdf_size_bytes`.

2. **Immutable `TestReportVersion` Snapshots (Decision D5)**

   - Separate master metadata (`TestReport`) from immutable per-version snapshots (`TestReportVersion`).
   - Persist `html_content`, `data_snapshot_json`, `template_id`, `template_version`, `pdf_file_key`, and `pdf_hash_sha256` on every version.
   - Only `DRAFT` versions are mutable prior to signature lock; `SIGNED`, `PENDING_RELEASE`, `RELEASED`, `SUPERSEDED`, and `WITHDRAWN` versions are strictly read-only.
   - Controlled revisions (`-R1`, `-R2`) mark prior versions `is_superseded=True` (`SUPERSEDED`) while retaining their immutable snapshots for auditors and side-by-side diffs.

3. **Shared `FormulaApproval` & Config-Driven State Machine (Decisions D3, D4, D8)**
   - Extend `FormulaApproval` (`entity_type="TEST_REPORT"`) for Quality Manager verification gates instead of duplicating approval tables.
   - Load workflow states, rejection reasons (`ReasonCatalogue`), retention policies, and segregation rules dynamically from database configuration and `apps/api/data/seeds/module8_*.json`.
   - Allocate human-readable ULR identifiers (`ULR-TCXXXXXXXX-YYYY-NNNNNN`) and report numbers via `NumberingService` with an 8-hex tenant discriminator to avoid cross-tenant collisions.

## Consequences

- Browser preview (`GET /reports/{id}/preview`) renders stored `html_content` with zero duplicate PDF computation.
- Released certificates remain reproducible and verifiable even if S3/MinIO URLs expire or offline archival occurs.
- Retention expiries automatically honor `max(policy_expiry, Sample.retention_expiry_date)` and enforce `LEGAL_HOLD` immutability.
