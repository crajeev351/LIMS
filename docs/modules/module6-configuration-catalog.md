# Module 6 Configuration Catalogue

This document catalogs every configurable business value, state machine, reason code, priority, template, and setting in **Module 6: Test Request Management, Test Scheduling & Job Card Generation**.

In accordance with the **Global Rule Block: Zero Hardcoded Business Values**, no business literals are embedded in code or UI components. All values originate from the database, seeded from versioned data files, and editable by authorized tenant roles.

---

## 1. Workflow State Definitions (`workflow_state_definitions`)

- **Source Table**: `workflow_state_definitions`
- **Starter Seed File**: `apps/api/data/seeds/module6_workflow_states.json`
- **Managed By**: Platform Super Admin (default seeds) / Laboratory Admin (tenant-scoped overrides)
- **Metadata API**: `GET /api/v1/lab/scheduling/metadata/states?workflow_code={code}`

| Workflow Code    | State Code            | Display Name                   | Terminal | Locks Edit | Overdue | Completed | Handover | Scheduling |
| ---------------- | --------------------- | ------------------------------ | :------: | :--------: | :-----: | :-------: | :------: | :--------: |
| `TEST_REQUEST`   | `PENDING`             | Awaiting Verification          |    No    |     No     |   No    |    No     |    No    |     No     |
| `TEST_REQUEST`   | `UNDER_REVIEW`        | Being Checked                  |    No    |     No     |   No    |    No     |    No    |     No     |
| `TEST_REQUEST`   | `CONFIRMED`           | Request Verified               |    No    |    Yes     |   No    |    No     |    No    |    Yes     |
| `TEST_REQUEST`   | `PARTIALLY_CONFIRMED` | Some Tests Confirmed           |    No    |     No     |   No    |    No     |    No    |    Yes     |
| `TEST_REQUEST`   | `ON_HOLD`             | Awaiting Clarification         |    No    |    Yes     |   No    |    No     |    No    |     No     |
| `TEST_REQUEST`   | `REJECTED`            | Test Request Rejected          |   Yes    |    Yes     |   No    |    No     |    No    |     No     |
| `TEST_REQUEST`   | `CANCELLED`           | Request Cancelled              |   Yes    |    Yes     |   No    |    No     |    No    |     No     |
| `TEST_RECORD`    | `CREATED`             | Test Record Created            |    No    |     No     |   No    |    No     |    No    |    Yes     |
| `TEST_RECORD`    | `SCHEDULED`           | Scheduled                      |    No    |     No     |   No    |    No     |   Yes    |    Yes     |
| `TEST_RECORD`    | `ASSIGNED`            | Assigned to Technician         |    No    |     No     |   No    |    No     |   Yes    |    Yes     |
| `TEST_RECORD`    | `IN_PROGRESS`         | Testing In Progress            |    No    |    Yes     |   No    |    No     |    No    |     No     |
| `TEST_RECORD`    | `COMPLETED`           | Testing Completed              |   Yes    |    Yes     |   No    |    Yes    |    No    |     No     |
| `TEST_RECORD`    | `ON_HOLD`             | Testing On Hold                |    No    |    Yes     |   No    |    No     |    No    |     No     |
| `TEST_RECORD`    | `CANCELLED`           | Test Cancelled                 |   Yes    |    Yes     |   No    |    No     |    No    |     No     |
| `JOB_CARD`       | `DRAFT`               | Being Prepared                 |    No    |     No     |   No    |    No     |    No    |     No     |
| `JOB_CARD`       | `GENERATED`           | Created by System              |    No    |     No     |   No    |    No     |   Yes    |     No     |
| `JOB_CARD`       | `ASSIGNED`            | Assigned to Technician         |    No    |     No     |   No    |    No     |   Yes    |     No     |
| `JOB_CARD`       | `ACKNOWLEDGED`        | Technician Accepted            |    No    |     No     |   No    |    No     |   Yes    |     No     |
| `JOB_CARD`       | `IN_PROGRESS`         | Testing Started                |    No    |    Yes     |   No    |    No     |    No    |     No     |
| `JOB_CARD`       | `COMPLETED`           | Testing Completed              |   Yes    |    Yes     |   No    |    Yes    |    No    |     No     |
| `JOB_CARD`       | `ON_HOLD`             | Temporarily Paused             |    No    |    Yes     |   No    |    No     |    No    |     No     |
| `JOB_CARD`       | `CANCELLED`           | Assignment Cancelled           |   Yes    |    Yes     |   No    |    No     |    No    |     No     |
| `SAMPLE_CUSTODY` | `RECEIVED_AT_LAB`     | Received at Lab                |    No    |     No     |   No    |    No     |    No    |     No     |
| `SAMPLE_CUSTODY` | `IN_STORAGE`          | In Designated Storage          |    No    |     No     |   No    |    No     |   Yes    |    Yes     |
| `SAMPLE_CUSTODY` | `RESERVED_FOR_TEST`   | Reserved for Scheduled Test    |    No    |     No     |   No    |    No     |   Yes    |     No     |
| `SAMPLE_CUSTODY` | `HANDED_OVER`         | Handed Over (Pending Ack)      |    No    |     No     |   No    |    No     |    No    |     No     |
| `SAMPLE_CUSTODY` | `WITH_TECHNICIAN`     | In Technician Custody          |    No    |    Yes     |   No    |    No     |    No    |     No     |
| `SAMPLE_CUSTODY` | `RETURNED_TO_STORAGE` | Returned to Storage            |    No    |     No     |   No    |    No     |   Yes    |    Yes     |
| `SAMPLE_CUSTODY` | `CONSUMED`            | Sample Consumed During Testing |   Yes    |    Yes     |   No    |    Yes    |    No    |     No     |
| `SAMPLE_CUSTODY` | `RETAINED`            | Retained for Archival/Witness  |    No    |     No     |   No    |    No     |    No    |     No     |
| `SAMPLE_CUSTODY` | `DISPOSED`            | Safely Disposed                |   Yes    |    Yes     |   No    |    No     |    No    |     No     |

---

## 2. Priority Definitions (`priority_definitions`)

- **Source Table**: `priority_definitions`
- **Starter Seed File**: `apps/api/data/seeds/module6_priorities.json`
- **Managed By**: Laboratory Admin / Technical Manager
- **Metadata API**: `GET /api/v1/lab/scheduling/metadata/priorities`

| Code     | Name                  | Weight | Color Code | Default |
| -------- | --------------------- | :----: | ---------- | :-----: |
| `LOW`    | Low Priority          |   1    | slate      |   No    |
| `NORMAL` | Normal Processing     |   2    | blue       |   Yes   |
| `HIGH`   | High Priority         |   3    | amber      |   No    |
| `URGENT` | Urgent / TAT Critical |   4    | rose       |   No    |

---

## 3. Reason Catalogue (`reason_catalogue`)

- **Source Table**: `reason_catalogue`
- **Starter Seed File**: `apps/api/data/seeds/module6_reason_catalogue.json`
- **Managed By**: Laboratory Admin / Technical Manager / Quality Manager
- **Metadata API**: `GET /api/v1/lab/scheduling/metadata/reasons?category={category}`

Categories supported:

1. `REQUEST_REJECTION`: Test disabled, unsuitable sample, insufficient quantity.
2. `TEST_HOLD`: Awaiting customer clarification, equipment maintenance, discrepancy at handover.
3. `TEST_CANCELLATION`: Customer request, duplicate inward booking.
4. `RESCHEDULE`: Technician unavailability, instrument delay, customer date shift.
5. `DELAY`: Reagent depletion, power/utility disruption, section capacity overload.
6. `HANDOVER_DISCREPANCY`: Damaged label, container seal compromised.
7. `RETEST`: Statistical outlier, suspect instrument calibration.
8. `DEVIATION`: Environmental parameter drift, standard procedure variance.

---

## 4. Specimen-to-Test Mapping Rules (`test_specimen_mapping_rules`)

- **Source Table**: `test_specimen_mapping_rules`
- **Starter Seed File**: `apps/api/data/seeds/module6_specimen_mapping_rules.json`
- **Managed By**: Technical Manager / Super Admin
- **Metadata API**: `GET /api/v1/lab/scheduling/metadata/specimen-mapping-rules`

| Rule Code                    | Description                                                            | Example Laboratory Test Method                                      |
| ---------------------------- | ---------------------------------------------------------------------- | ------------------------------------------------------------------- |
| `ONE_PER_SPECIMEN`           | Each physical specimen receives its own unique Test ID and result.     | Concrete Cube Compressive Strength (crush each cube independently). |
| `ONE_PER_SAMPLE`             | The entire consignment sample item receives a single Test ID.          | Soil Grain Size Analysis, Soil Moisture Content, Water pH.          |
| `MANY_SPECIMENS_TO_ONE_TEST` | N specimens are tested together to yield one composite/average result. | 3-cube average concrete strength, aggregate impact value.           |
| `ONE_SAMPLE_MANY_TESTS`      | One sample container is aliquoted into multiple independent tests.     | Water sample tested for pH, Hardness, and Turbidity.                |
| `CUSTOM`                     | Laboratory-defined custom specimen grouping.                           | Specialized R&D or metallurgical failure investigation.             |

---

## 5. Tenant Scheduling Settings (`scheduling_settings`)

- **Source Table**: `scheduling_settings`
- **Starter Seed File**: `apps/api/data/seeds/module6_default_scheduling_settings.json`
- **Managed By**: Laboratory Admin
- **Metadata API**: `GET /api/v1/lab/scheduling/metadata/overview`

| Setting Key                         | Default Value                                      | Description                                                     |
| ----------------------------------- | -------------------------------------------------- | --------------------------------------------------------------- |
| `working_days`                      | `[1, 2, 3, 4, 5, 6]`                               | Operating weekdays (1=Monday, 6=Saturday).                      |
| `working_hours_start`               | `"09:00"`                                          | Daily shift start time.                                         |
| `working_hours_end`                 | `"18:00"`                                          | Daily shift end time.                                           |
| `calendar_slot_granularity_minutes` | `30`                                               | Calendar grid step resolution.                                  |
| `default_schedule_buffer_minutes`   | `15`                                               | Default buffer between consecutive tests on shared equipment.   |
| `daily_job_card_run_time`           | `"18:00"`                                          | Daily batch generation run time in lab timezone.                |
| `daily_job_card_grouping_mode`      | `"TECHNICIAN_WISE"`                                | Default grouping mode for batch cards.                          |
| `workload_band_low_threshold`       | `3`                                                | Max active tests classified as Low workload.                    |
| `workload_band_high_threshold`      | `7`                                                | Min active tests classified as High workload.                   |
| `overdue_grace_hours`               | `24`                                               | Hours past planned date before escalation.                      |
| `reminder_offset_hours`             | `4`                                                | Advance hours for test start reminders.                         |
| `enforce_technician_competencies`   | `false`                                            | Whether ISO 17025 certified competencies are strictly enforced. |
| `allow_conflict_overrides`          | `true`                                             | Whether Lab Admin/Tech Manager may override schedule conflicts. |
| `default_job_card_paper_size`       | `"A4"`                                             | Default print format paper size.                                |
| `suggestion_weights`                | `{"workload": 0.5, "section": 0.3, "timing": 0.2}` | Algorithmic scoring weights for technician recommendations.     |
