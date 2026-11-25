# Module 7 Configuration & Master Data Catalogue

## Dynamic Configuration Standards (Global Rule Block Compliance)

This document lists all configurable parameters, state machines, reasons, validation policies, and execution limits for Module 7, their storage tables, source seed files, and the user roles authorized to modify them.

---

## 1. Workflow State Definitions (`workflow_state_definitions`)

| Workflow Code    | State Code                | Display Name                       | Badge Tone | Terminal | Locks Editing | Seed File                      | Editable By                  |
| :--------------- | :------------------------ | :--------------------------------- | :--------- | :------: | :-----------: | :----------------------------- | :--------------------------- |
| `TEST_EXECUTION` | `ASSIGNED`                | Job Card Assigned                  | slate      |    No    |      No       | `module7_workflow_states.json` | Platform Admin / Super Admin |
| `TEST_EXECUTION` | `ACKNOWLEDGED`            | Technician Acknowledged            | blue       |    No    |      No       | `module7_workflow_states.json` | Platform Admin / Super Admin |
| `TEST_EXECUTION` | `IN_PROGRESS`             | Testing Started                    | amber      |    No    |      No       | `module7_workflow_states.json` | Platform Admin / Super Admin |
| `TEST_EXECUTION` | `PAUSED`                  | Testing Paused                     | orange     |    No    |      No       | `module7_workflow_states.json` | Platform Admin / Super Admin |
| `TEST_EXECUTION` | `ON_HOLD`                 | Testing On Hold                    | rose       |    No    |      Yes      | `module7_workflow_states.json` | Platform Admin / Super Admin |
| `TEST_EXECUTION` | `COMPLETED`               | Physical Testing Completed         | emerald    |    No    |      Yes      | `module7_workflow_states.json` | Platform Admin / Super Admin |
| `TEST_EXECUTION` | `DATASHEET_DRAFT`         | Datasheet In Preparation           | indigo     |    No    |      No       | `module7_workflow_states.json` | Platform Admin / Super Admin |
| `TEST_EXECUTION` | `SUBMITTED`               | Execution & Datasheet Submitted    | purple     |   Yes    |      Yes      | `module7_workflow_states.json` | Platform Admin / Super Admin |
| `TEST_EXECUTION` | `REOPENED`                | Execution Reopened                 | cyan       |    No    |      No       | `module7_workflow_states.json` | Platform Admin / Super Admin |
| `DATASHEET`      | `NOT_STARTED`             | Datasheet Not Opened               | slate      |    No    |      No       | `module7_workflow_states.json` | Platform Admin / Super Admin |
| `DATASHEET`      | `DRAFT`                   | Draft Saved                        | indigo     |    No    |      No       | `module7_workflow_states.json` | Platform Admin / Super Admin |
| `DATASHEET`      | `IN_PROGRESS`             | Data Entry In Progress             | amber      |    No    |      No       | `module7_workflow_states.json` | Platform Admin / Super Admin |
| `DATASHEET`      | `VALIDATION_FAILED`       | Validation Errors Present          | rose       |    No    |      No       | `module7_workflow_states.json` | Platform Admin / Super Admin |
| `DATASHEET`      | `READY_TO_SUBMIT`         | Validation Successful              | blue       |    No    |      No       | `module7_workflow_states.json` | Platform Admin / Super Admin |
| `DATASHEET`      | `SUBMITTED`               | Submitted for Technical Review     | purple     |    No    |      Yes      | `module7_workflow_states.json` | Platform Admin / Super Admin |
| `DATASHEET`      | `RETURNED_FOR_CORRECTION` | Returned with Remarks              | orange     |    No    |      No       | `module7_workflow_states.json` | Platform Admin / Super Admin |
| `DATASHEET`      | `APPROVED`                | Approved by Reviewer               | emerald    |   Yes    |      Yes      | `module7_workflow_states.json` | Platform Admin / Super Admin |
| `DATASHEET`      | `REOPENED`                | Reopened through Authorized Action | cyan       |    No    |      No       | `module7_workflow_states.json` | Platform Admin / Super Admin |
| `DATASHEET`      | `CANCELLED`               | Cancelled with Reason              | slate      |   Yes    |      Yes      | `module7_workflow_states.json` | Platform Admin / Super Admin |

---

## 2. Reason Catalogue Categories (`reason_catalogue`)

| Category                | Typical Scenarios Covered                                                  | Explanation Mandatory | Seed File                       | Editable By                   |
| :---------------------- | :------------------------------------------------------------------------- | :-------------------: | :------------------------------ | :---------------------------- |
| `HOLD`                  | Sample mismatch, uncalibrated instrument, ambient temperature out of spec  |     Configurable      | `module7_reason_catalogue.json` | Technical Manager / Lab Admin |
| `ISSUE_DEVIATION`       | Irregular specimen geometry, instrument shear slip, honeycombing           |     Configurable      | `module7_reason_catalogue.json` | Technical Manager / Lab Admin |
| `RETURN_FOR_CORRECTION` | Arithmetic mismatch, missing fracture photo, incomplete observations       |     Configurable      | `module7_reason_catalogue.json` | Technical Manager / Lab Admin |
| `REOPEN`                | Customer dispute, internal ISO 17025 audit finding, calibration correction |          Yes          | `module7_reason_catalogue.json` | Technical Manager / Lab Admin |
| `RETEST`                | Statistical outlier specimen, premature mechanical specimen failure        |          Yes          | `module7_reason_catalogue.json` | Technical Manager / Lab Admin |
| `CORRECTION`            | Transcription typo from bench notebook, gauge zero-offset correction       |          Yes          | `module7_reason_catalogue.json` | Technical Manager / Lab Admin |
| `CANCEL`                | Specimen destroyed before test, customer cancelled instruction             |          Yes          | `module7_reason_catalogue.json` | Technical Manager / Lab Admin |

---

## 3. Laboratory Execution Settings (`execution_settings`)

| Configuration Parameter               | Type / Format                 | Default Setting                                                      | Scope       | Editable By                   |
| :------------------------------------ | :---------------------------- | :------------------------------------------------------------------- | :---------- | :---------------------------- |
| `required_sample_verification_checks` | JSON Array of strings         | `["IDENTITY", "CONDITION", "QUANTITY", "EQUIPMENT", "INSTRUCTIONS"]` | Tenant-wide | Quality Manager / Lab Admin   |
| `allow_technician_pause`              | Boolean                       | `true`                                                               | Tenant-wide | Technical Manager / Lab Admin |
| `max_pause_duration_hours`            | Integer                       | `24`                                                                 | Tenant-wide | Technical Manager / Lab Admin |
| `equipment_calibration_enforcement`   | String Enum (`BLOCK`, `WARN`) | `BLOCK`                                                              | Tenant-wide | Quality Manager / Lab Admin   |
| `max_attachment_size_mb`              | Integer                       | `10`                                                                 | Tenant-wide | Lab Admin / IT Admin          |
| `allowed_attachment_mimes`            | JSON Array of strings         | `["image/jpeg", "image/png", "application/pdf"]`                     | Tenant-wide | Lab Admin / IT Admin          |
| `offline_sync_max_batch_size`         | Integer                       | `50`                                                                 | Tenant-wide | IT Admin / Lab Admin          |
| `offline_cache_ttl_hours`             | Integer                       | `72`                                                                 | Tenant-wide | IT Admin / Lab Admin          |
| `idempotency_ttl_seconds`             | Integer                       | `86400`                                                              | Tenant-wide | Platform Admin                |

---

## 4. Quality Validation Policies (`validation_policies`)

| Rule Parameter                             | Options                                                   | Default          | Scope                    | Editable By                         |
| :----------------------------------------- | :-------------------------------------------------------- | :--------------- | :----------------------- | :---------------------------------- |
| `out_of_range_action`                      | `WARN`, `CONFIRM`, `REQUIRE_REASON`, `MANDATORY_APPROVAL` | `REQUIRE_REASON` | Tenant, Section, or Test | Technical Manager / Quality Manager |
| `allow_auto_save_on_warning`               | Boolean                                                   | `true`           | Tenant, Section, or Test | Technical Manager / Quality Manager |
| `block_submission_on_unapproved_deviation` | Boolean                                                   | `true`           | Tenant, Section, or Test | Technical Manager / Quality Manager |
