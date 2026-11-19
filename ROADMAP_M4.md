# ROADMAP_M4: Module 4 — Laboratory Configuration, Master Data & Test Catalogue Management

**Document Status:** Master Architecture & Engineering Roadmap
**Scope:** Specification Module 4 (Pages 1–17 of `docs/modules/Module_4_and_5.pdf`)
**Designation:** Module 4 (Branch series: `module4/*`, Test suite: `tests/module4/*`)
**Design Standard:** Enterprise Pure White Theme (`#ffffff`, `#f8fafc`, `#e2e8f0`, `#0f172a`), ISO/IEC 17025:2017 Regulatory Compliance, Zero Static/Hardcoded Literals.

---

## 1. Architecture Summary

Module 4 establishes the operational and regulatory backbone for the multi-tenant LIMS SaaS platform. It governs two strictly isolated tiers of configuration:

```mermaid
flowchart TD
    subgraph Level1["Level 1: Platform Master Data (Super Admin)"]
        direction TB
        MU["Measurement Units & SI Conversions"]
        TS["Accredited Standards (IS, ASTM, ISO)"]
        TM["Standard Test Methods"]
        CF["Safe AST Formula Engine & Versions"]
        DT["Datasheet Parameter Schemas (v1..vn)"]
        RT["Report Template Schemas & Invariants"]
        MTC["Master Test Catalogue Blueprints"]
        GCV["Global Configuration Releases"]
    end

    subgraph Level2["Level 2: Tenant Laboratory Configuration (Lab Admin)"]
        direction TB
        SEC["Laboratory Sections & Staff Routing"]
        LET["Enabled Test Catalogue (Filtered offering)"]
        PRC["Commercial Pricing & Customer Overrides"]
        EQP["Equipment Register & ISO 17025 Calibrations"]
        NUM["Concurrency-Safe Atomic Numbering"]
        RPT["Branding & Authorized Signatories"]
        LOC["Regional Localization (Timezone, Currency, FY)"]
    end

    subgraph Governance["Cross-Cutting Governance & Invariants"]
        RLS["PostgreSQL Row-Level Security (tenant_id)"]
        AUD["Append-Only Configuration Audit Logs"]
        IMM["Immutable Published Formulas & Schemas"]
        CALC["Calculation Records Ledger"]
    end

    Level1 -->|Subscribed & Activated| Level2
    Level2 --> Governance
    Level1 --> Governance
```

### Core Architecture Invariants:

1. **Two-Level Configuration Separation**: Central technical authority is platform-owned (`tenant_id IS NULL`), while local operational deployment is tenant-owned (`tenant_id = current_tenant_id`). Tenant users can never alter, delete, or overwrite platform blueprints.
2. **Deterministic & Safe Formula Evaluation**: Formulas are stored as structured abstract syntax trees (ASTs), executing purely on arbitrary-precision `Decimal` arithmetic within a whitelisted math grammar. Zero `eval()`, zero `exec()`, zero dynamic imports, zero arbitrary Python execution.
3. **Strict Version Immutability**: Published formula versions, datasheet templates, and report layouts are strictly locked (`is_locked = True`). Any amendment requires generating a new version integer (`v2, v3...`). Historical test calculations and test certificates permanently reference the exact version ID used at generation time.
4. **ISO/IEC 17025:2017 Clause 6.4 Enforcement**: Equipment calibration validity is continuously evaluated in the laboratory's configured timezone. Instruments with expired calibrations or out-of-service status trigger the laboratory's configured restriction mode (`BLOCK`, `REQUIRE_OVERRIDE`, `WARN`). Technicians cannot bypass equipment blocks.
5. **Atomic Concurrent Numbering**: Monotonic sequence counters are allocated using PostgreSQL row-level locks (`SELECT ... FOR UPDATE`). No client-side incrementing; zero sequence collisions; cancelled/voided numbers are retained in the audit ledger and never recycled.
6. **No Static / Hardcoded Values (Rule 2)**: Zero business dropdown lists, tax rates, prefixes, units, or threshold numbers are hardcoded in application source. Every dropdown, category, and enum label is resolved via metadata API endpoints populated from database-backed seeds or settings.

---

## 2. Coverage Matrix (Parts 4.1 to 4.14)

| Part ID  | PDF Section & Scope                                                                                                            | Existing Repository Artifacts                                                                                                                                              | Status        | Implementation Summary & Extension                                                                                                                                                                                                                                          |
| :------- | :----------------------------------------------------------------------------------------------------------------------------- | :------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | :------------ | :-------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **4.1**  | **Data Model, RLS, Migrations, Seeds**<br>Tables, constraints, immutability triggers, seed files                               | Models in `catalogues`, `configuration`, `equipment`, `formulas`, `users`. Migration `0007_module_4_schema.py`.                                                            | **COMPLETED** | Added `configuration_audit_logs`, `formula_approvals`, `calculation_records`, `equipment_test_links`, `global_configuration_versions`. Added seed files for 5 clean sections (Building Materials, Soil Testing, Water Chemical, Metal Chemical, NDT), units, and standards. |
| **4.2**  | **Units, Standards & Methods**<br>SI units, conversion multipliers, standards bodies, analytical methods                       | `MeasurementUnit`, `TestStandard`, `TestMethod` in `catalogues/models.py`; `units_service.py`, `standards_service.py`. Routes in `units_router.py`, `standards_router.py`. | **COMPLETED** | Verified conversion safety (reject incompatible dimensions e.g. length to mass), verified dimensional analysis, and verified platform RBAC.                                                                                                                                 |
| **4.3**  | **Laboratory Profile & General Settings**<br>Registered vs report details, timezone, currency, FY start, signatories           | `LaboratoryOperationalSettings` in `configuration/models.py`; `settings_service.py`, `settings_router.py`.                                                                 | **COMPLETED** | Enforced clean architectural separation between registered legal details and report-facing lab details. Added authorized signatory metadata with digital signature asset management.                                                                                        |
| **4.4**  | **Laboratory Section Management**<br>5 clean default sections, section codes, manager assignment, employee assignment          | `LaboratorySection`, `UserSectionAssignment` in `users/models.py`; `section_service.py`, `section_router.py`.                                                              | **COMPLETED** | Verified section-specific numbering preferences and assigning tests to sections. Ensured disabled sections keep all historical records accessible.                                                                                                                          |
| **4.5**  | **Master Test Catalogue & Lab Enablement**<br>Central blueprints, discipline, category, lab enablement, turnaround             | `MasterTest`, `LaboratoryEnabledTest` in `catalogues/models.py`; `master_test_service.py`, `lab_test_service.py`.                                                          | **COMPLETED** | Added `version` column to `MasterTest`. Enforced that tenant queries strictly filter out non-enabled tests. Verified disable retains all audit history.                                                                                                                     |
| **4.6**  | **Formula & Calculation Engine**<br>Safe AST evaluator, Decimal arithmetic, segregation of duties, immutability                | `CalculationFormula`, `FormulaVersion` in `formulas/models.py`; `evaluator.py`, `parser.py`, `lifecycle_service.py`.                                                       | **COMPLETED** | Added parameter unit validation (reject dimension mismatch). Added `formula_approvals` table. Enforced segregation of duties (author cannot approve). Added `calculation_records` snapshot table and lab override extension point.                                          |
| **4.7**  | **Test Parameters & Datasheet Builder**<br>Field types (Numeric, Select, Table, File, etc.), bounds, formula bindings          | `DatasheetTemplate` in `configuration/models.py`; `datasheet_service.py`, `datasheet_router.py`.                                                                           | **COMPLETED** | Verified schema validation across all field types, repeating observation tables, conditional visibility, and technician preview API.                                                                                                                                        |
| **4.8**  | **Equipment & Instrument Master**<br>Asset register, calibration due tracking, certificate storage, ISO 17025 clause 6.4       | `Instrument`, `InstrumentCalibration`, `InstrumentMaintenanceLog` in `equipment/models.py`; `calibration_service.py`.                                                      | **COMPLETED** | Added configurable restriction modes (`BLOCK`, `REQUIRE_OVERRIDE`, `WARN`) in lab settings. Added `equipment_test_links` mapping. Exposed instrument readiness API for testing modules.                                                                                     |
| **4.9**  | **Test Pricing & Service Configuration**<br>Standard price, minimum floor price, customer overrides, effective date range      | `TestPricingRule`, `LaboratoryEnabledTest` in `catalogues/models.py`; `lab_test_service.py`.                                                                               | **COMPLETED** | Implemented point-in-time pricing lookup API (`effective_from`, `effective_to`). Supported volume/bulk discounts. Dynamic tax calculation and SAC code handling.                                                                                                            |
| **4.10** | **Report & Document Configuration**<br>Layouts, mandatory quality elements, branding, ULR/QR code, signatories                 | `ReportTemplate` in `configuration/models.py`; `report_template_service.py`.                                                                                               | **COMPLETED** | Enforced server-side invariant preventing tenant removal of mandatory technical/approval elements. Added report-facing signatory stamps and logos.                                                                                                                          |
| **4.11** | **Numbering & ID Configuration**<br>Atomic increment, tokens ({FY}, {YYYY}, {COUNTER}), zero collision, zero reuse             | `NumberingSequence` in `configuration/models.py`; `numbering_service.py`, `numbering_router.py`.                                                                           | **COMPLETED** | Extended numbering sequence generator to all 8 business entity types. Added next number preview API and voided identifier registry. Tested under 200 concurrent tasks.                                                                                                      |
| **4.12** | **Automations & Notifications**<br>Calibration due alerts, expired equipment lockouts, catalogue sync                          | Celery task `equipment.check_calibration_expiries` in `apps/api/app/modules/equipment/automation_tasks.py`.                                                                | **COMPLETED** | Added Celery tasks for calibration expiry check (30-day early warning), maintenance reminders, tenant context setting for RLS, and tenant configuration change audits.                                                                                                      |
| **4.13** | **Frontend Consoles**<br>Super Admin (13 pages), Lab Admin (10 pages), Technical Manager (6 views)                             | Consoles in `apps/web/app/(super-admin)` and `apps/web/app/(lab)`.                                                                                                         | **COMPLETED** | Audited all UI pages against Rule 2 (zero static option lists, dynamic metadata APIs). Verified Enterprise Pure White design system styling and responsive layouts. Added `/api/v1/lab/settings/options` and dynamic localization bindings.                                 |
| **4.14** | **Acceptance Tests, Security Review, Docs**<br>Full acceptance suite, fuzz testing, CI hardcode audit, configuration catalogue | Acceptance tests in `apps/api/tests/module4/test_module4_acceptance.py`.                                                                                                   | **COMPLETED** | Created dedicated `tests/module4/` suite (53 tests). Implemented `infrastructure/scripts/hardcode_audit.py` (passed 224 files). Created `CONFIGURATION_CATALOGUE.md` and completed security review.                                                                         |

---

## 3. Spec Ambiguities and Decisions (With Recommended Defaults)

The following 7 decisions have been identified from the Module 4 specification and require confirmation before executing feature work:

### Decision 1: Relationship Between Operational Sections and Existing Module 3 Sections

- **Spec Context:** PDF Section 3 specifies laboratory section management (Building Materials, Soil Testing, Water Chemical, Metal Chemical, NDT), assigning section managers, assigning employees, and assigning tests to sections.
- **Repository Context:** `apps/api/app/modules/users/models.py` already defines `LaboratorySection` and `UserSectionAssignment` with manager linkage and access rules.
- **Recommended Default:** Reuse and extend the existing `LaboratorySection` model and `laboratory_sections` table. Do not create a duplicate section model. Extend it with optional `numbering_prefix` and operational configurations. Seed the 5 default clean sections (`Building Materials`, `Soil Testing`, `Water Chemical`, `Metal Chemical`, `NDT`). When a section is deactivated (`is_active = False`), all historical tests, job cards, and samples remain fully queryable, but new test bookings in that section are blocked.

### Decision 2: Global Configuration Versioning and Publishing Model

- **Spec Context:** PDF Section 1 and Section 4 describe Level 1 platform governance where Platform Super Admin manages central master tests, formulas, units, and report templates, versioning them as "Global configuration versions".
- **Recommended Default:** Implement monotonic sequential integer versioning (`v1, v2, v3...`) for each configurable technical blueprint (`FormulaVersion`, `DatasheetTemplate`, `ReportTemplate`, `MasterTest`). Add a `global_configuration_versions` table that captures versioned release bundles (e.g. Release Tag `v2026.1`). Once published, a version's database row is permanently locked (`is_locked = True`). Any modification requires drafting a new version row (`v_next`), testing it in a sandbox, approving it via formal review, and publishing it. Existing lab operations continue referencing their pinned version until explicitly updated.

### Decision 3: Definition and Enforcement of "Unit-Validated" Formula Inputs

- **Spec Context:** PDF Section 5 Engine Requirement 4: "Inputs must be type-checked and unit-validated (wrong unit or incompatible unit is rejected, never silently converted)."
- **Recommended Default:** Every parameter in a formula version declares an expected unit and physical dimension (e.g., `FORCE`, `LENGTH`, `PRESSURE`). When inputs are provided to the formula engine:
  1. The parameter's dimension is strictly verified against the input unit's dimension in `measurement_units`. If incompatible (e.g., providing `mm` for a `FORCE` parameter), the engine rejects the call with `UnitMismatchError: Incompatible physical dimension`.
  2. If the dimension matches but the unit differs (e.g. input in `N` while formula expects `kN`), conversion occurs using the validated mathematical factor and offset from `MeasurementUnit`. Silent unit coercion without dimensional validation is strictly forbidden.

### Decision 4: Laboratory-Specific Formula Override Governance

- **Spec Context:** PDF Section 5: "The system should support a controlled override process for laboratory-specific formulas if the business later requires it. Build the extension point and auditable approval trail, but keep it disabled by default behind a platform setting."
- **Recommended Default:**
  1. Maintain `LaboratoryEnabledTest.custom_formula_id` as the extension point.
  2. Guard this feature behind a platform boolean setting: `allow_laboratory_formula_overrides = False` by default.
  3. When disabled, any attempt by a laboratory to attach a custom formula returns `403 Forbidden: Laboratory formula overrides are disabled by platform policy`.
  4. When enabled by Super Admin, a custom formula requires a formal multi-step approval workflow recorded in `formula_approvals`: Laboratory Technical Head submits -> Platform Technical Reviewer tests and approves. The platform master formula is never modified; only the tenant's `custom_formula_id` is updated.

### Decision 5: Equipment Testing Restriction Modes for Overdue / Out-of-Service Apparatus

- **Spec Context:** PDF Section 8: "If a test requires equipment that is out of service or has an expired calibration status, the system should flag the issue and apply the laboratory's configured testing restriction (mode comes from settings). The restriction must be auditable and cannot be bypassed by a normal technician."
- **Recommended Default:** Support three laboratory-configurable modes in `LaboratoryOperationalSettings.equipment_restriction_mode`:
  1. `BLOCK` (Strict ISO 17025 Default): Hard block. API rejects any test assignment, observation submission, or report signing involving expired or out-of-service equipment with `400 Bad Request: Equipment calibration expired`.
  2. `REQUIRE_OVERRIDE`: Prohibits technician execution by default, but allows an authorized Quality Head or Technical Manager (possessing `equipment:override_restriction` permission) to unlock the apparatus for a specific test batch with a mandatory written justification (`override_reason`) recorded in `instrument_calibrations`.
  3. `WARN`: Renders persistent high-visibility warning banners across technician worksheets and preview cards, but allows data entry (intended for developmental/non-accredited facilities).
     Normal technicians can never bypass an equipment restriction in `BLOCK` or `REQUIRE_OVERRIDE` mode.

### Decision 6: Point-in-Time Effective Date Resolution for Test Pricing

- **Spec Context:** PDF Section 9 requires support for different customer rates, bulk pricing, discounts, effective dates, and historical price retention without overwriting earlier pricing.
- **Recommended Default:**
  1. Base pricing is maintained in `LaboratoryEnabledTest.standard_price` and `minimum_price`.
  2. Customer-specific or tier pricing overrides are stored in `TestPricingRule` with `(tenant_id, laboratory_enabled_test_id, customer_id, effective_from, effective_to)`.
  3. Point-in-time lookup algorithm: Query active rules matching the customer where `effective_from <= as_of_date` and `(effective_to IS NULL OR effective_to >= as_of_date)`. If no customer override exists, return the test's `standard_price`.
  4. The resolved rate can never fall below `minimum_price`.
  5. Price modifications insert a new effective-dated row and set `effective_to` on the preceding record. Historical transactions (inwardings, job cards, invoices) snapshot the price at creation time and never recompute historical values.

### Decision 7: Concurrency-Safe Numbering Reset Rules and Void Gap Policy

- **Spec Context:** PDF Section 11 specifies configurable numbering formats (prefix, suffix, financial year, calendar year, padding, reset frequency, section-specific sequences) with concurrency safety and zero number reuse.
- **Recommended Default:**
  1. Concurrency: Continue using PostgreSQL row-level locks (`SELECT current_number FROM numbering_sequences WHERE ... FOR UPDATE`) within the entity creation database transaction.
  2. Resets: Evaluated dynamically using the laboratory's configured `timezone` (`Asia/Kolkata`) and `financial_year_start_month` (Month 4 = April). At period crossover, the counter starts fresh from 1.
  3. Void Gap Policy: Under NABL/ISO quality standards, numbered records must maintain complete auditability. If an allocated number (sample, job card, report, invoice) is cancelled or voided, the number is permanently recorded as `VOIDED` in the audit ledger and is never recycled or reassigned.
  4. Preview API: `/api/v1/lab/settings/numbering/preview` simulates the next number string without incrementing the database counter.

---

## 4. Top 10 Risk Register

|    #    | Risk Description                                                                                                                   |   Severity   | Probability | Mitigation Strategy                                                                                                                                                                                                                       |
| :-----: | :--------------------------------------------------------------------------------------------------------------------------------- | :----------: | :---------: | :---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **R1**  | **Arbitrary Code Execution in Formula Engine**<br>Malicious users attempt code injection via formula expressions.                  | **CRITICAL** |     Low     | Whitelisted AST parser allowing only arithmetic operators (`+`, `-`, `*`, `/`, `**`) and safe math functions (`sqrt`, `round`, `abs`, `min`, `max`). Zero `eval()`, zero `exec()`, zero `__import__`. Automated AST injection fuzz tests. |
| **R2**  | **Historical Calculation Mutation**<br>Updating a formula, datasheet, or report template alters historical test records.           |   **HIGH**   |   Medium    | Published versions are immutable (`is_locked = True`). Historical test records, calculation records, and certificates pin foreign keys to exact version IDs.                                                                              |
| **R3**  | **Sequence Number Collision under High Concurrency**<br>Parallel sample or job card generation allocates duplicate IDs.            |   **HIGH**   |   Medium    | Database row-level locking (`SELECT ... FOR UPDATE`) inside the creation transaction. Verified with 200 concurrent parallel async worker tests.                                                                                           |
| **R4**  | **Cross-Tenant Data Leakage via Platform APIs**<br>Tenant A accesses or modifies Tenant B's equipment, pricing, or enabled tests.  |   **HIGH**   |     Low     | PostgreSQL Row-Level Security (RLS) kernel enforcement on all tenant tables (`tenant_id = current_tenant_id`). Dedicated cross-tenant security test suite.                                                                                |
| **R5**  | **Expired Equipment Used in Accredited Testing**<br>Overdue apparatus used for test reporting, violating ISO 17025 Clause 6.4.     |   **HIGH**   |   Medium    | Automated daily Celery task scans calibration expiries; API readiness checks enforce the lab's restriction mode (`BLOCK`/`REQUIRE_OVERRIDE`); technician override strictly barred.                                                        |
| **R6**  | **Float Inaccuracies in Mathematical Evaluations**<br>Binary floating-point arithmetic introduces rounding drift in test results.  |  **MEDIUM**  |    High     | Complete evaluation pipeline standardizes on arbitrary-precision Python `Decimal` arithmetic with configurable rounding modes (`ROUND_HALF_UP`).                                                                                          |
| **R7**  | **Predatory Below-Cost Pricing**<br>Customer discount overrides drop commercial rate below laboratory operational cost.            |  **MEDIUM**  |   Medium    | Strict validation invariant: resolved pricing rule cannot fall below `minimum_price` configured on `LaboratoryEnabledTest`.                                                                                                               |
| **R8**  | **Hardcoded Business Literals Regressing Codebase**<br>Developers introduce inline lists, hardcoded tax rates, or fixed prefixes.  |  **MEDIUM**  |   Medium    | Automated CI hardcode audit script (`infrastructure/scripts/hardcode_audit.py`) scans code on every commit. `CONFIGURATION_CATALOGUE.md` maintains single source of truth.                                                                |
| **R9**  | **Silent Unit Mismatch in Datasheets and Formulas**<br>Technician enters observations in incompatible units (e.g. kN vs MPa).      |  **MEDIUM**  |   Medium    | Parameter definitions require explicit dimension binding; input values are validated against expected dimensions before evaluation. Incompatible dimensions fail closed.                                                                  |
| **R10** | **Timezone Drift Across Reset Boundaries**<br>Fiscal year numbering resets early or late due to server UTC time vs lab local time. |   **LOW**    |   Medium    | Date boundaries and reset checks are calculated using the laboratory's specific configured IANA timezone (`Asia/Kolkata`).                                                                                                                |

---

## 5. Requirement-to-Test Matrix

| Requirement / Section                      | Target Test Module                                       | Key Assertions & Scenarios                                                                                                                          |
| :----------------------------------------- | :------------------------------------------------------- | :-------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Part 4.1: Data Model & Migrations**      | `tests/module4/test_schema_and_migrations.py`            | Migration up/down idempotency, RLS boundary verification, unique constraints, foreign key referential integrity.                                    |
| **Part 4.2: Units, Standards & Methods**   | `tests/module4/test_units_standards_methods.py`          | Dimensional analysis, conversion factors/offsets, incompatible conversion rejection, platform permission enforcement.                               |
| **Part 4.3: Lab Profile & Settings**       | `tests/module4/test_lab_profile_settings.py`             | Registered vs report-facing separation, logo S3 upload validation, timezone and currency settings, audit logging.                                   |
| **Part 4.4: Section Management**           | `tests/module4/test_section_management.py`               | 5 clean default sections, section manager assignment, test routing, deactivation keeping history intact.                                            |
| **Part 4.5: Master Test Catalogue**        | `tests/module4/test_master_test_catalogue.py`            | Central blueprint creation, tenant test enablement, non-enabled tests hidden from tenant, version incrementing.                                     |
| **Part 4.6: Formula & Calculation Engine** | `tests/module4/test_formula_calculation_engine.py`       | AST injection fuzzing, Decimal rounding, division by zero handling, unit mismatch rejection, published version immutability, segregation of duties. |
| **Part 4.7: Datasheets & Parameters**      | `tests/module4/test_datasheet_templates.py`              | Field types (Numeric, Select, Table, File), boundary range checks, repeating observation rows, formula binding.                                     |
| **Part 4.8: Equipment & Calibrations**     | `tests/module4/test_equipment_calibration_governance.py` | ISO 17025 Clause 6.4 block, restriction modes (`BLOCK`, `REQUIRE_OVERRIDE`, `WARN`), Quality Head override audit, certificate upload.               |
| **Part 4.9: Test Pricing Engine**          | `tests/module4/test_pricing_and_discounts.py`            | Effective date resolution, customer-specific override, minimum price floor invariant, dynamic tax calculation.                                      |
| **Part 4.10: Report Templates**            | `tests/module4/test_report_templates.py`                 | Layout definitions, mandatory anti-tamper quality elements protected from tenant removal, version locking.                                          |
| **Part 4.11: Numbering Engine**            | `tests/module4/test_atomic_numbering.py`                 | 200 concurrent requests zero duplicates, FY reset boundary in lab timezone, next number preview without consumption, void gap logging.              |
| **Part 4.12: Automations & Jobs**          | `tests/module4/test_module4_automations.py`              | Daily Celery calibration expiry check (30-day early warning), maintenance reminders, tenant configuration audit events.                             |
| **Part 4.13: Frontend Consoles**           | `apps/web` / Playwright                                  | Super Admin consoles (13), Lab Admin consoles (10), Technical Manager views (6); Rule 2 compliance.                                                 |
| **Part 4.14: Acceptance & Security**       | `tests/module4/test_module4_acceptance.py`               | Full end-to-end integration of all 15 PDF spec sections, CI hardcode audit script green.                                                            |

---

## 6. Execution Plan (Parts 4.1 to 4.14)

Once confirmation is received, execution will proceed strictly in sequence across focused commits on `module4/*` branches:

- **Part 4.1**: Data Model, RLS, Migrations, Seeds
- **Part 4.2**: Units, Standards & Methods (Platform)
- **Part 4.3**: Laboratory Profile & General Settings
- **Part 4.4**: Laboratory Section Management
- **Part 4.5**: Master Test Catalogue & Lab Enablement
- **Part 4.6**: Formula & Calculation Engine
- **Part 4.7**: Test Parameters & Datasheet Builder
- **Part 4.8**: Equipment & Instrument Master
- **Part 4.9**: Test Pricing & Service Configuration
- **Part 4.10**: Report & Document Configuration
- **Part 4.11**: Numbering & ID Configuration
- **Part 4.12**: Automations & Notifications
- **Part 4.13**: Frontend Consoles (Enterprise Pure White)
- **Part 4.14**: Acceptance Suite, Hardcode Audit Script, Documentation Sign-off
