# Module 3: Laboratory Configuration, Master Data & Test Catalogue — Entity Relationship Diagram (ERD)

**Module:** Module 3 (Levels L3.1 to L3.16)
**Schema Revision:** `0006_module_3_schema`
**Security Standard:** PostgreSQL Row-Level Security (RLS) with Platform Master vs. Tenant Customization Isolation

---

## 1. Architectural Architecture Overview

Module 3 partitions data into two primary governance layers:

1. **Platform Master Data (`tenant_id IS NULL`)**:

   - Universal testing foundations managed exclusively by Platform Super Admins.
   - Includes standard physical units (`measurement_units`), national/international standards (`test_standards`), approved procedures (`test_methods`), canonical tests (`master_tests`), published calculations (`calculation_formulas`, `formula_versions`), and master observation schemas (`datasheet_templates`, `report_templates`).
   - RLS Policy: All laboratory tenants have read-only visibility (`SELECT`). Modification (`INSERT`, `UPDATE`, `DELETE`) is restricted to Super Admins.

2. **Laboratory Tenant-Scoped Records (`tenant_id NOT NULL`)**:
   - Facilities activate master tests in `laboratory_enabled_tests`, assigning testing sections and local customer pricing (`test_pricing_rules`).
   - Facilities register physical test bench assets in `instruments`, recording ISO 17025 accredited calibrations (`instrument_calibrations`) and maintenance events (`instrument_maintenance_logs`).
   - Facilities configure automated numbering sequences (`numbering_sequences`) and report-facing localization / NABL accreditation headers (`laboratory_operational_settings`).
   - RLS Policy: Isolated strictly by `tenant_id = current_setting('app.current_tenant_id')`. Cross-tenant queries return zero rows.

---

## 2. Mermaid Entity-Relationship Diagram

```mermaid
erDiagram
    TENANTS ||--o{ MEASUREMENT_UNITS : "custom units"
    TENANTS ||--o{ TEST_STANDARDS : "custom standards"
    TENANTS ||--o{ CALCULATION_FORMULAS : "custom formulas"
    TENANTS ||--o{ MASTER_TESTS : "custom tests"
    TENANTS ||--o{ LABORATORY_ENABLED_TESTS : "activates"
    TENANTS ||--o{ INSTRUMENTS : "owns"
    TENANTS ||--o{ NUMBERING_SEQUENCES : "configures"
    TENANTS ||--|| LABORATORY_OPERATIONAL_SETTINGS : "customizes"

    TEST_STANDARDS ||--o{ TEST_METHODS : "specifies"
    TEST_STANDARDS ||--o{ MASTER_TESTS : "governs"
    TEST_METHODS ||--o{ MASTER_TESTS : "executes"

    CALCULATION_FORMULAS ||--o{ FORMULA_VERSIONS : "versions"
    CALCULATION_FORMULAS ||--o{ MASTER_TESTS : "calculates"

    MEASUREMENT_UNITS ||--o{ MASTER_TESTS : "default unit"
    MEASUREMENT_UNITS ||--o{ FORMULA_VERSIONS : "output unit"
    MEASUREMENT_UNITS ||--o{ INSTRUMENTS : "range unit"

    MASTER_TESTS ||--o{ LABORATORY_ENABLED_TESTS : "enabled as"
    MASTER_TESTS ||--o{ DATASHEET_TEMPLATES : "structures"

    LABORATORY_ENABLED_TESTS ||--o{ TEST_PRICING_RULES : "prices"

    LABORATORY_SECTIONS ||--o{ LABORATORY_ENABLED_TESTS : "conducts"
    LABORATORY_SECTIONS ||--o{ INSTRUMENTS : "houses"

    INSTRUMENTS ||--o{ INSTRUMENT_CALIBRATIONS : "calibrated via"
    INSTRUMENTS ||--o{ INSTRUMENT_MAINTENANCE_LOGS : "serviced via"
```

---

## 3. Database Tables Reference

### 3.1 Catalogues & Standards

- `measurement_units`: Physical dimensions, base units, linear multipliers, and affine offsets.
- `test_standards`: Accredited testing standards (IS, ASTM, ISO, DIN, BS) with revision status and supersession pointers.
- `test_methods`: Concrete test procedures, required apparatus, and sample conditioning guidelines under standards.
- `master_tests`: Standard test catalogue entries specifying discipline, default turnaround time, minimum sample quantities, and formula associations.
- `laboratory_enabled_tests`: Tenant subscription to master tests with base customer pricing, SAC codes, GST rates, and NABL accreditation indicators. Check constraint `custom_formula_id IS NULL` enforces central formula governance.
- `test_pricing_rules`: Customer-specific or tiered contractual test rates with validity date windows.

### 3.2 Formulas & Mathematical Engine

- `calculation_formulas`: Master calculation record specifying machine code and name.
- `formula_versions`: Immutable version records storing algebraic expressions, validated AST JSON schemas, input parameters, output unit, rounding precision, and approval metadata. Published versions have `is_locked = TRUE`.

### 3.3 Equipment & Calibration Governance

- `instruments`: Asset register capturing model, serial number, measuring range, least count, calibration interval, and operational status (`ACTIVE`, `MAINTENANCE`, `OUT_OF_SERVICE`).
- `instrument_calibrations`: ISO 17025 calibration records tracking calibration dates, upcoming expiry deadlines, certificate numbers, uploaded PDF keys, and authorized override justifications.
- `instrument_maintenance_logs`: Preventive and breakdown maintenance records with service costs and next scheduled maintenance dates.

### 3.4 Configuration, Numbering & Templates

- `datasheet_templates`: Versioned observation parameter structures, field validation boundaries, repeat observation specimen counts, and formula variable bindings.
- `report_templates`: Certificate layouts (`STANDARD_PORTRAIT`, `COMPACT_LANDSCAPE`) with mandatory anti-tampering quality fields (`ULR`, `Job Card`, `Sample ID`, `Signatory`).
- `numbering_sequences`: Concurrency-safe atomic monotonic number generator supporting custom prefixes, padding, and periodic resets (`FINANCIAL_YEAR`, `CALENDAR_YEAR`, `MONTHLY`, `NEVER`).
- `laboratory_operational_settings`: Timezone, date/time formatting, financial year boundaries, NABL certificate validity, and digital signature preferences.
- `laboratory_sections` (Extended): Augmented with `operational_settings` (JSONB), `numbering_prefix` (VARCHAR), and `default_test_ids` (JSONB).
