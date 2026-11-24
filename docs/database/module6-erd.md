# Module 6 Entity-Relationship Diagram (ERD)

```mermaid
erDiagram
    TENANTS ||--o{ TEST_REQUESTS : owns
    TENANTS ||--o{ TEST_RECORDS : owns
    TENANTS ||--o{ TEST_SCHEDULE : owns
    TENANTS ||--o{ TEST_ASSIGNMENTS : owns
    TENANTS ||--o{ JOB_CARDS : owns
    TENANTS ||--o{ SAMPLE_HANDOVER_RECORDS : owns
    TENANTS ||--o{ SAMPLE_CUSTODY_HISTORY : owns
    TENANTS ||--o{ EQUIPMENT_RESERVATIONS : owns
    TENANTS ||--o{ SCHEDULING_SETTINGS : configures

    INWARD_ENTRIES ||--o{ TEST_REQUESTS : generates
    TEST_REQUESTS ||--o{ TEST_REQUEST_ITEMS : contains
    TEST_REQUEST_ITEMS ||--o{ TEST_RECORDS : creates

    SAMPLES ||--o{ TEST_REQUEST_ITEMS : referenced_in
    SAMPLES ||--o{ TEST_RECORD_SAMPLES : maps_to
    TEST_RECORDS ||--o{ TEST_RECORD_SAMPLES : contains
    TEST_SPECIMEN_MAPPING_RULES ||--o{ TEST_RECORDS : governs

    LABORATORY_ENABLED_TESTS ||--o{ TEST_RECORDS : pinned_version
    LABORATORY_SECTIONS ||--o{ TEST_RECORDS : allocated_to
    LABORATORY_SECTIONS ||--o{ TEST_SCHEDULE : routes_to

    TEST_RECORDS ||--o| TEST_SCHEDULE : scheduled_as
    TEST_SCHEDULE ||--o{ TEST_SCHEDULE_HISTORY : logs_changes
    TEST_SCHEDULE ||--o{ TEST_ASSIGNMENTS : assigns_to
    TEST_SCHEDULE ||--o{ EQUIPMENT_RESERVATIONS : reserves

    USERS ||--o{ TEST_ASSIGNMENTS : assigned_technician
    USERS ||--o{ TECHNICIAN_AVAILABILITY : real_time_workload
    USERS ||--o{ TECHNICIAN_COMPETENCIES : certified_for
    USERS ||--o{ TECHNICIAN_UNAVAILABILITY : scheduled_leave

    INSTRUMENTS ||--o{ EQUIPMENT_RESERVATIONS : reserved_instrument

    JOB_CARDS ||--o{ JOB_CARD_ITEMS : groups
    TEST_RECORDS ||--o{ JOB_CARD_ITEMS : included_in
    JOB_CARDS ||--o{ JOB_CARD_HISTORY : logs_lifecycle
    JOB_CARD_TEMPLATES ||--o{ JOB_CARDS : formats

    JOB_CARDS ||--o{ SAMPLE_HANDOVER_RECORDS : tracks_custody
    SAMPLES ||--o{ SAMPLE_HANDOVER_RECORDS : handed_over
    SAMPLES ||--o{ SAMPLE_CUSTODY_HISTORY : append_only_trail

    TEST_RECORDS ||--o{ TEST_PRIORITY_HISTORY : priority_trail
    TEST_RECORDS ||--o{ TEST_STATUS_HISTORY : status_trail
    REASON_CATALOGUE ||--o{ TEST_REQUESTS : rejection_hold_reason
    REASON_CATALOGUE ||--o{ TEST_SCHEDULE_HISTORY : delay_resched_reason
    REASON_CATALOGUE ||--o{ SAMPLE_HANDOVER_RECORDS : discrepancy_reason
```

## Entity Descriptions

1. **`workflow_state_definitions`**: Dynamic state definitions for Test Requests, Test Records, Schedules, Assignments, Job Cards, and Custody.
2. **`workflow_transitions`**: Strict state machine transitions with permission checks and reason mandates.
3. **`priority_definitions`**: Dynamic priority weights, ordering, and badge styling (`LOW`, `NORMAL`, `HIGH`, `URGENT`).
4. **`reason_catalogue`**: Master reason codes for holds, rejections, cancellations, delays, reschedules, and discrepancies.
5. **`scheduling_settings`**: Tenant operating calendar, shift hours, buffer times, workload thresholds, and suggestion scoring weights.
6. **`laboratory_holidays`**: Scheduled laboratory holidays and facility closure dates.
7. **`technician_unavailability`**: Approved leaves, training sessions, and shift unavailability.
8. **`test_specimen_mapping_rules`**: Specimen cardinality mappings (`ONE_PER_SPECIMEN`, `ONE_PER_SAMPLE`, `MANY_SPECIMENS_TO_ONE_TEST`, `ONE_SAMPLE_MANY_TESTS`, `CUSTOM`).
9. **`job_card_templates`**: Work instruction print templates (A4/Letter, Standard, Consolidated, Barcode-focused).
10. **`notification_templates`**: Multi-channel notification templates (In-App, Email, WhatsApp).
11. **`in_app_notifications`**: In-app alert queue and unread tracking for technicians and managers.
12. **`test_requests`**: Inward verification headers created upon customer material acceptance.
13. **`test_request_items`**: Verification lines validating method, standard, section, and sample suitability.
14. **`test_records`**: Independent laboratory test assignment entity with immutable configuration version pins.
15. **`test_record_samples`**: Specimen mapping association table linking physical specimens to Test Records.
16. **`test_schedule`**: Scheduling slots with start/end times, expected duration, priorities, and assigned resources.
17. **`test_schedule_history`**: Append-only log of reschedules, delays, and schedule revisions preserving original due dates.
18. **`test_assignments`**: Official technician assignments with acknowledgement timestamps.
19. **`technician_availability`**: Real-time technician workload, active assignments, and dispatch status.
20. **`technician_competencies`**: Authorized test competencies required when competency enforcement is enabled.
21. **`job_cards`**: Official work instruction cards with deterministic idempotency keys preventing duplicate daily runs.
22. **`job_card_items`**: Line items within job cards linking test records, schedules, and specimens.
23. **`job_card_history`**: Append-only audit trail of job card generation, assignment, reprint, and cancellation.
24. **`sample_handover_records`**: Physical sample custody transfers to technicians with condition verification.
25. **`sample_custody_history`**: Append-only chain of custody audit trail for every physical specimen.
26. **`equipment_reservations`**: Range-based instrument reservations with exclusion constraints blocking double-booking.
27. **`test_priority_history`**: Append-only audit trail of priority changes.
28. **`test_status_history`**: Append-only audit trail of test record status transitions.
29. **`scheduling_audit_logs`**: Comprehensive operational audit log for all Module 6 scheduling actions.
