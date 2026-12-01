# Module 8 Configuration & Master Data Catalogue

## Dynamic Configuration Standards (Global Rule Block Compliance)

This document lists all configurable parameters, template categories, placeholder schemas, layouts, state machines, signatory policies, and delivery/approval settings for Module 8, along with their storage tables, default seed files, and authorized editors.

---

## 1. Report Template Categories (`report_template_categories`) — L8.6

| Category Code             | Display Name                      | Purpose                                                     | Required Quality Fields / Placeholders                                 | Seed File                             | Editable By             |
| :------------------------ | :-------------------------------- | :---------------------------------------------------------- | :--------------------------------------------------------------------- | :------------------------------------ | :---------------------- |
| `TEST_REPORT`             | Laboratory Test Report            | Official customer test certificate from verified datasheets | `ULR`, `JOB_CARD_NO`, `SAMPLE_ID`, `TEST_DATE`, `AUTHORIZED_SIGNATORY` | `module8_report_template_config.json` | Super Admin / Lab Admin |
| `CALIBRATION_CERTIFICATE` | Equipment Calibration Certificate | Metrological calibration certificate with traceability      | `ULR`, `JOB_CARD_NO`, `SAMPLE_ID`, `TEST_DATE`, `AUTHORIZED_SIGNATORY` | `module8_report_template_config.json` | Super Admin / Lab Admin |
| `SAMPLING_REPORT`         | Field Sampling Report             | Field sample collection and custody report                  | `ULR`, `JOB_CARD_NO`, `SAMPLE_ID`, `TEST_DATE`, `AUTHORIZED_SIGNATORY` | `module8_report_template_config.json` | Super Admin / Lab Admin |

Each category record stores:

- `required_placeholders` (JSONB list of placeholder definitions & aliases)
- `optional_placeholders` (JSONB list of optional bindings)
- `default_mandatory_statements` (JSONB array of regulatory disclaimers protected from silent removal)
- `sample_preview_data` (JSONB neutral preview fixture used by template preview endpoints)

---

## 2. Report Template Options (`report_templates` + metadata endpoint) — L8.6

| Configuration Parameter | Source                                          | Default Options                                                         | Scope                      | Editable By             |
| :---------------------- | :---------------------------------------------- | :---------------------------------------------------------------------- | :------------------------- | :---------------------- |
| `category`              | `report_template_categories`                    | `TEST_REPORT`, `CALIBRATION_CERTIFICATE`, `SAMPLING_REPORT`             | Platform / Tenant-editable | Super Admin / Lab Admin |
| `paper_size`            | `module8_report_template_config.json`           | `A4`, `LETTER`, `LEGAL`                                                 | Seeded metadata / Template | Super Admin / Lab Admin |
| `orientation`           | `module8_report_template_config.json`           | `PORTRAIT`, `LANDSCAPE`                                                 | Seeded metadata / Template | Super Admin / Lab Admin |
| `layout_type`           | `module8_report_template_config.json`           | `STANDARD_PORTRAIT`, `COMPACT_LANDSCAPE`, `DETAILED_TABULAR`            | Seeded metadata / Template | Super Admin / Lab Admin |
| `status`                | `module8_report_template_config.json`           | `DRAFT`, `ACTIVE`, `ARCHIVED`                                           | Per template version       | Super Admin / Lab Admin |
| `section_types`         | `module8_report_template_config.json`           | `STATIC_HTML`, `DYNAMIC_TABLE`, `SIGNATORY_BLOCK`, `QUALITY_INVARIANTS` | Per `report_sections` row  | Super Admin / Lab Admin |
| `parent_template_id`    | `report_templates.parent_template_id`           | Nullable UUID FK referencing base template                              | Template inheritance       | Super Admin / Lab Admin |
| `watermark_config`      | `report_templates.watermark_config` (JSONB)     | Configurable draft/copy watermark text, opacity, angle                  | Per template               | Super Admin / Lab Admin |
| `mandatory_statements`  | `report_templates.mandatory_statements` (JSONB) | List of regulatory/disclaimer statements per template                   | Per template               | Super Admin / Lab Admin |
| `header_config`         | `report_templates.header_config` (JSONB)        | Logo position, NABL emblem position, custom header HTML                 | Per template               | Super Admin / Lab Admin |
| `footer_config`         | `report_templates.footer_config` (JSONB)        | QR position, signatory count, pagination, disclaimer                    | Per template               | Super Admin / Lab Admin |

---

## 3. Approval & Review Reuse Configuration (L8.1–L8.4)

| Concern                          | Source / Table                                                                                             | Seed / Config Key                                 | Editable By                   |
| :------------------------------- | :--------------------------------------------------------------------------------------------------------- | :------------------------------------------------ | :---------------------------- |
| Review Queue & Datasheet States  | `workflow_state_definitions` (`TECH_REVIEWED`, `QUALITY_VERIFIED`, `SUBMITTED`, `RETURNED_FOR_CORRECTION`) | `module7_workflow_states.json` + migration `0014` | Platform Admin / Super Admin  |
| Return / Clarification Reasons   | `reason_catalogue` (`RETURN_FOR_CORRECTION`, `RETEST`, `HOLD`)                                             | `module7_reason_catalogue.json`                   | Technical Manager / Lab Admin |
| Approval Audit Engine            | `formula_approvals` (`entity_type`: `DATASHEET_APPROVAL`, `TEST_REPORT`)                                   | Migration `0014` & `0015`                         | System Audit (Immutable)      |
| ULR & Report Sequence Formatting | `numbering_sequences` (`entity_type = 'REPORT'`)                                                           | `numbering_defaults.json`                         | Lab Admin                     |

---

## 4. Authorized Signatory Management (`authorized_signatories`, `report_template_signatories`) — L8.7

| Configuration Parameter        | Source                                                | Default Options                                                                               | Scope                     | Editable By             |
| :----------------------------- | :---------------------------------------------------- | :-------------------------------------------------------------------------------------------- | :------------------------ | :---------------------- |
| `scope_categories`             | `module8_signatory_config.json`                       | `ALL`, `CHEMICAL`, `MECHANICAL`, `CIVIL_MATERIALS`, `ELECTRICAL`, `BIOLOGICAL`, `CALIBRATION` | Seeded metadata / Tenant  | Super Admin / Lab Admin |
| `signature_methods`            | `module8_signatory_config.json`                       | `IMAGE_UPLOAD`, `DRAWN_BASE64`, `STAMP_AND_SIGNATURE`, `DIGITAL_CERTIFICATE`                  | Seeded metadata / Record  | Super Admin / Lab Admin |
| `signatory_statuses`           | `module8_signatory_config.json`                       | `ACTIVE`, `INACTIVE`, `REVOKED`, `EXPIRED`                                                    | Seeded metadata / Record  | Super Admin / Lab Admin |
| `allowed_image_mimes`          | `module8_signatory_config.json` + `storage/policy.py` | `image/png`, `image/jpeg`                                                                     | Storage policy + Metadata | Platform Admin          |
| `max_signature_file_size_mb`   | `module8_signatory_config.json`                       | `2` MB                                                                                        | Seeded policy / Metadata  | Platform Admin          |
| `presigned_url_expiry_seconds` | `module8_signatory_config.json`                       | `300` seconds                                                                                 | Seeded policy / Metadata  | Platform Admin          |
| `report_template_signatories`  | `report_template_signatories` table                   | Ordered signatory bindings per `ReportTemplate` (`sort_order`, `is_default`, `is_required`)   | Per tenant & template     | Lab Admin               |

---

## 5. Report Preview & Digital Signature (`report_signatures`, `test_report_versions`) — L8.8

| Configuration Parameter     | Source                          | Default Options                                                       | Scope                      | Editable By                |
| :-------------------------- | :------------------------------ | :-------------------------------------------------------------------- | :------------------------- | :------------------------- |
| `preview_watermarks`        | `module8_signature_config.json` | `DRAFT_PREVIEW`, `SIGNATORY_REVIEW`, `CONFIDENTIAL`, `NONE`           | Preview runtime / Metadata | Platform Admin / Lab Admin |
| `capture_modes`             | `module8_signature_config.json` | `STORED_PROFILE`, `DRAWN_PAD`, `UPLOADED_IMAGE`, `CERTIFICATE_HASH`   | Version signing action     | Platform Admin / Lab Admin |
| `verification_statuses`     | `module8_signature_config.json` | `VERIFIED`, `HASH_MISMATCH`, `SIGNATORY_REVOKED`, `UNSIGNED`          | Cryptographic verification | System Verified            |
| `segregation_policy`        | `module8_signature_config.json` | `require_signatory_identity_match`, `require_fresh_auth_on_amendment` | Per signing action         | Super Admin / Quality Mgr  |
| `max_captured_signature_kb` | `module8_signature_config.json` | `1024` KB                                                             | Live signature pad upload  | Platform Admin             |

---

## 6. Final Approval & Release Workflow (`workflow_state_definitions`, `reason_catalogue`, `laboratory_operational_settings`) — L8.9

| Configuration Parameter           | Source                                                                | Default Options                                                                                               | Scope                     | Editable By                |
| :-------------------------------- | :-------------------------------------------------------------------- | :------------------------------------------------------------------------------------------------------------ | :------------------------ | :------------------------- |
| `workflow_states` (`TEST_REPORT`) | `workflow_state_definitions` + `module8_release_workflow_config.json` | `DRAFT`, `PENDING_SIGNATORY`, `SIGNED`, `PENDING_RELEASE`, `RELEASED`, `REJECTED`, `WITHDRAWN`                | Platform starter / Tenant | Super Admin / Lab Admin    |
| `rejection_reasons`               | `reason_catalogue` (`REPORT_REJECTION`)                               | `RPT_REJ_SIGNATORY_SCOPE`, `RPT_REJ_QUALITY_INVARIANT`, `RPT_REJ_RESULT_DISCREPANCY`, `RPT_REJ_CUSTOMER_INFO` | Platform starter / Tenant | Quality Mgr / Lab Admin    |
| `release_checklist_items`         | `module8_release_workflow_config.json`                                | `VERIFY_QUALITY_INVARIANTS`, `VERIFY_SIGNATURE_DIGEST`, `VERIFY_CUSTOMER_METADATA`                            | Release verification gate | Platform Admin / Lab Admin |
| `report_release_policy`           | `laboratory_operational_settings.custom_settings`                     | Segregation rules (`generator != releaser`, `signatory != releaser`, `allow_direct_release_from_signed`)      | Per laboratory tenant     | Lab Admin                  |

---

## 7. Report Archival, Retention & Versioning (`test_reports`, `test_report_versions`) — L8.10

| Configuration Parameter        | Source                                            | Default Options                                                                            | Scope                     | Editable By                  |
| :----------------------------- | :------------------------------------------------ | :----------------------------------------------------------------------------------------- | :------------------------ | :--------------------------- |
| `revision_numbering`           | `module8_archival_config.json`                    | `-R{revision_index}` (`RPT-...-R1`, `-R2`), supersede & revision banners                   | Controlled revisions      | Platform Admin / Quality Mgr |
| `retention_policies`           | `module8_archival_config.json`                    | `ISO_17025_DEFAULT` (5y), `NABL_EXTENDED_7Y` (7y), `REGULATORY_10Y` (10y), `SAMPLE_LINKED` | Per archived report       | Lab Admin / Report Mgr       |
| `archive_statuses`             | `module8_archival_config.json`                    | `ACTIVE`, `ARCHIVED`, `LEGAL_HOLD`                                                         | Per report archival state | Lab Admin / Auditor          |
| `sample_retention_expiry_date` | `samples.retention_expiry_date` -> `test_reports` | Automatically synced max specimen retention expiry across job card samples                 | Per report                | System Synced (Read-only)    |

---

## 8. Customer Portal Report Access & Delivery (`report_delivery_logs`) — L8.11

| Configuration Parameter        | Source                                | Default Options                                        | Scope                        | Editable By                |
| :----------------------------- | :------------------------------------ | :----------------------------------------------------- | :--------------------------- | :------------------------- |
| `delivery_channels`            | `module8_portal_delivery_config.json` | `CUSTOMER_PORTAL`, `EMAIL`, `WHATSAPP`, `PDF_DOWNLOAD` | Customer notification/access | Platform Admin / Lab Admin |
| `delivery_statuses`            | `module8_portal_delivery_config.json` | `PENDING`, `SENT`, `DELIVERY_FAILED`, `ACKNOWLEDGED`   | Delivery tracking            | System Verified            |
| `presigned_url_ttl_seconds`    | `module8_portal_delivery_config.json` | `900` seconds (15 minutes)                             | S3 presigned download URLs   | Platform Admin             |
| `qr_code_verification_enabled` | `laboratory_operational_settings`     | `true` / `false`                                       | Public `/verify/{ulr}`       | Lab Admin                  |

---

## 9. Notification & Escalation Pipeline (`in_app_notifications`, `escalation_logs`, `laboratory_operational_settings`) — L8.12

| Configuration Parameter         | Source                                            | Default Options                                                                                                                                                     | Scope                 | Editable By             |
| :------------------------------ | :------------------------------------------------ | :------------------------------------------------------------------------------------------------------------------------------------------------------------------ | :-------------------- | :---------------------- |
| `notification_channels`         | `module8_notification_escalation_config.json`     | `IN_APP`, `EMAIL`, `WHATSAPP`                                                                                                                                       | Dispatch channels     | Platform Admin          |
| `notification_events`           | `module8_notification_escalation_config.json`     | `DATASHEET_SUBMITTED`, `DATASHEET_RETURNED`, `TECHNICAL_REVIEW_APPROVED`, `QUALITY_VERIFICATION_COMPLETED`, `REPORT_*`, `DELIVERY_FAILED`, `SLA_ESCALATION_*`       | Lifecycle triggers    | Platform Admin          |
| `escalation_levels`             | `module8_notification_escalation_config.json`     | `LEVEL_1` (`SECTION_HEAD`), `LEVEL_2` (`QUALITY_MANAGER`), `LEVEL_3` (`LAB_DIRECTOR`)                                                                               | Tiered SLA escalation | Platform Admin          |
| `notification_escalation_rules` | `laboratory_operational_settings.custom_settings` | `technical_review_overdue_hours` (`24h`), `quality_verification_overdue_hours` (`48h`), `report_release_overdue_hours` (`72h`), `escalation_cooldown_hours` (`12h`) | Per laboratory tenant | Lab Admin / Quality Mgr |

---

## 10. Audit Trail & ISO/IEC 17025 Compliance Export (`audit_service.py`) — L8.13

| Configuration Parameter   | Source                             | Default Options                                                                                                    | Scope                | Editable By     |
| :------------------------ | :--------------------------------- | :----------------------------------------------------------------------------------------------------------------- | :------------------- | :-------------- |
| `export_formats`          | `module8_audit_export_config.json` | `JSON`, `CSV`                                                                                                      | Audit export payload | Platform Admin  |
| `audit_source_categories` | `module8_audit_export_config.json` | `INWARD_AND_CUSTODY`, `TESTING_AND_REVIEW`, `REPORT_LIFECYCLE`, `DELIVERY_AND_PORTAL`, `SLA_ESCALATION`            | Cross-module tracing | Platform Admin  |
| `hash_chain_algorithm`    | `module8_audit_export_config.json` | `SHA-256` cumulative cryptographic hash chain (`prev_event_hash` -> `event_hash` + `bundle_sha256` integrity seal) | Tamper-evidence      | System Enforced |
