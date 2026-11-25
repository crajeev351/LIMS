# Module 7 Entity-Relationship Diagram (ERD)

## Testing Execution, Technician Datasheets & Result Calculations

```mermaid
erDiagram
    TENANTS ||--o{ TEST_EXECUTIONS : owns
    TEST_RECORDS ||--|| TEST_EXECUTIONS : executes
    JOB_CARDS ||--o{ TEST_EXECUTIONS : authorizes
    USERS ||--o{ TEST_EXECUTIONS : assigned_to

    TEST_EXECUTIONS ||--o{ TEST_EXECUTION_EVENTS : tracks
    TEST_EXECUTIONS ||--|| DATASHEET_RECORDS : generates
    TEST_EXECUTIONS ||--o{ TEST_EQUIPMENT_USAGE : records
    TEST_EXECUTIONS ||--o{ TEST_ATTACHMENTS : captures
    TEST_EXECUTIONS ||--o{ TEST_DEVIATION_RECORDS : logs

    DATASHEET_TEMPLATES ||--o{ DATASHEET_RECORDS : instantiates
    DATASHEET_RECORDS ||--o{ DATASHEET_RECORD_VERSIONS : archives
    DATASHEET_RECORDS ||--o{ DATASHEET_FIELD_VALUES : holds
    DATASHEET_RECORDS ||--o{ DATASHEET_OBSERVATIONS : contains
    DATASHEET_RECORDS ||--o{ TEST_RESULT_RECORDS : produces
    DATASHEET_RECORDS ||--o{ TEST_VALIDATION_RECORDS : validates
    DATASHEET_RECORDS ||--o{ DATASHEET_SUBMISSION_HISTORY : submits
    DATASHEET_RECORDS ||--o{ DATASHEET_FIELD_VALUE_HISTORY : audits

    TEST_RECORDS ||--o{ TEST_RETEST_RECORDS : original
    TEST_RECORDS ||--o{ TEST_RETEST_RECORDS : replacement

    SYNC_BATCHES ||--o{ SYNC_CONFLICTS : resolves

    TEST_EXECUTIONS {
        uuid id PK
        uuid tenant_id FK
        uuid test_record_id FK
        uuid job_card_id FK
        uuid technician_id FK
        string status
        timestamptz started_at
        timestamptz completed_at
        boolean sample_verified
        boolean sample_verification_mismatch
        uuid hold_reason_id FK
    }

    DATASHEET_RECORDS {
        uuid id PK
        uuid tenant_id FK
        uuid test_record_id FK
        uuid execution_id FK
        uuid template_id FK
        integer template_version
        string status
        integer current_version_number
        boolean is_locked
        integer version
    }

    DATASHEET_RECORD_VERSIONS {
        uuid id PK
        uuid tenant_id FK
        uuid datasheet_record_id FK
        integer version_number
        jsonb field_values_snapshot
        jsonb observations_snapshot
        jsonb calculations_snapshot
        timestamptz submitted_at
        uuid submitted_by_user_id FK
    }

    DATASHEET_FIELD_VALUES {
        uuid id PK
        uuid tenant_id FK
        uuid datasheet_record_id FK
        string parameter_id
        string field_type
        numeric numeric_value
        text text_value
        boolean is_calculated
        boolean is_out_of_range
    }

    DATASHEET_OBSERVATIONS {
        uuid id PK
        uuid tenant_id FK
        uuid datasheet_record_id FK
        integer row_index
        uuid specimen_id FK
        jsonb observation_data
        boolean is_retest
    }

    TEST_RESULT_RECORDS {
        uuid id PK
        uuid tenant_id FK
        uuid test_record_id FK
        uuid datasheet_record_id FK
        uuid calculation_record_id FK
        string result_name
        numeric result_value
        string formatted_result
        boolean is_passing
        integer version_number
    }

    TEST_EQUIPMENT_USAGE {
        uuid id PK
        uuid tenant_id FK
        uuid execution_id FK
        uuid instrument_id FK
        string calibration_status_at_test
        boolean is_calibration_valid
        boolean override_applied
    }

    TEST_DEVIATION_RECORDS {
        uuid id PK
        uuid tenant_id FK
        uuid execution_id FK
        string deviation_type
        string severity
        text description
        boolean is_approved
    }
```
