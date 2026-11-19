# Imperium LIMS — Master Configuration Catalogue

**Standard:** Rule 2 Non-Negotiable — Zero Hardcoded Business Values
**Scope:** Module 4 Configuration & Master Data Registry

This catalogue records every configurable value in the system, its storage mechanism, default seed source, and authorized administrative editing role.

---

## 1. Platform Master Data (Level 1: Platform Super Admin)

| Configurable Domain            | Value / Schema Description                                                                                 | Storage Mechanism                                     | Default Seed File                               | Authorized Role                                                  |
| :----------------------------- | :--------------------------------------------------------------------------------------------------------- | :---------------------------------------------------- | :---------------------------------------------- | :--------------------------------------------------------------- |
| **Measurement Units**          | Unit names, canonical symbols (`MPa`, `kN`, `mm`, `°C`), physical dimensions, conversion factors & offsets | Database: `measurement_units` (`tenant_id IS NULL`)   | `apps/api/data/seeds/measurement_units.json`    | Platform Super Admin / Technical Admin                           |
| **Standards & Specifications** | Standards authority (`BIS`, `ASTM`, `ISO`), code (`IS 516`), title, revision year, effective dates         | Database: `test_standards` (`tenant_id IS NULL`)      | `apps/api/data/seeds/test_standards.json`       | Platform Super Admin / Technical Admin                           |
| **Analytical Methods**         | Method clauses (`IS 516:CL-5`), apparatus required, preparation procedures                                 | Database: `test_methods` (`tenant_id IS NULL`)        | `apps/api/data/seeds/test_methods.json`         | Platform Super Admin / Technical Admin                           |
| **Master Test Blueprints**     | Test canonical codes, discipline, turnaround time, sample retention days, minimum sample quantity          | Database: `master_tests` (`tenant_id IS NULL`)        | `apps/api/data/seeds/master_tests.json`         | Platform Super Admin / Technical Admin                           |
| **Calculation Formulas**       | Name, code, AST representation, expected input parameters, units, decimal rounding places                  | Database: `calculation_formulas`, `formula_versions`  | `apps/api/data/seeds/calculation_formulas.json` | Platform Super Admin (Create, Verify, Approve, Publish workflow) |
| **Datasheet Templates**        | Parameter schemas: field types (numeric, select, table, file), bounds, required flags, formula bindings    | Database: `datasheet_templates` (`tenant_id IS NULL`) | `apps/api/data/seeds/datasheet_templates.json`  | Platform Super Admin / Technical Admin                           |
| **Report Templates**           | Layout architecture, orientation, header/footer configuration, mandatory quality invariants                | Database: `report_templates` (`tenant_id IS NULL`)    | `apps/api/data/seeds/report_templates.json`     | Platform Super Admin / Technical Admin                           |

---

## 2. Laboratory Facility Configuration (Level 2: Laboratory Admin)

| Configurable Domain               | Value / Schema Description                                                                                     | Storage Mechanism                                                 | Default Seed File                             | Authorized Role                              |
| :-------------------------------- | :------------------------------------------------------------------------------------------------------------- | :---------------------------------------------------------------- | :-------------------------------------------- | :------------------------------------------- |
| **Testing Sections**              | Department names, section codes (`BUILDING_MATERIALS`, `SOIL_TESTING`), manager assignments                    | Database: `laboratory_sections` (`tenant_id = current_tenant_id`) | `apps/api/data/seeds/default_sections.json`   | Laboratory Administrator                     |
| **Enabled Test Catalogue**        | Activated tests, committed turnaround days, accreditation coverage                                             | Database: `laboratory_enabled_tests`                              | Activated via UI/API from Master Catalogue    | Laboratory Administrator                     |
| **Commercial Pricing & SAC**      | Standard test price, minimum price floor, SAC code (`998346`), applicable GST rate                             | Database: `laboratory_enabled_tests`                              | Seeded at enablement; editable in Lab Portal  | Laboratory Administrator / Billing Manager   |
| **Customer Pricing Overrides**    | Contractual customer rates, discount rules, effective date windows (`effective_from`, `effective_to`)          | Database: `test_pricing_rules`                                    | Configured dynamically per client contract    | Laboratory Administrator / Billing Manager   |
| **Equipment Register**            | Internal asset code, make, model, serial number, section assignment, calibration due date                      | Database: `instruments`                                           | Maintained in Lab Equipment Register          | Laboratory Administrator / Technical Manager |
| **Testing Restriction Mode**      | Out-of-service / expired calibration behavior: `BLOCK` (strict ISO 17025 default), `REQUIRE_OVERRIDE`, `WARN`  | Database: `laboratory_operational_settings.custom_settings`       | `apps/api/data/seeds/lab_defaults.json`       | Laboratory Administrator / Quality Head      |
| **Quality Head Override**         | Emergency bypass justification for expired calibration apparatus with mandatory audit logging                  | Database: `instrument_calibrations.override_reason`               | Recorded on demand with authorization         | Quality Head / Technical Manager             |
| **Numbering Sequences**           | Prefix, suffix, sequence length, reset rules (`FINANCIAL_YEAR`, `CALENDAR_YEAR`), tokens (`{FY}`, `{COUNTER}`) | Database: `numbering_sequences`                                   | `apps/api/data/seeds/numbering_defaults.json` | Laboratory Administrator                     |
| **Regional Localization**         | IANA Timezone (`Asia/Kolkata`), date format (`YYYY-MM-DD`), currency (`INR`), FY start month (`4` for April)   | Database: `laboratory_operational_settings`                       | Configured at lab onboarding                  | Laboratory Administrator                     |
| **Report Branding & Signatories** | Report-facing lab name, address, contact, authorized signatories with signature/stamp assets                   | Database: `laboratory_operational_settings`                       | Maintained in Lab Settings                    | Laboratory Administrator                     |

---

## 3. Metadata & Dynamic Lookup Endpoints

To strictly honor **Rule 2**, frontend applications never hardcode options, statuses, categories, or tax rules. All dropdowns and select inputs fetch choices from these dynamic endpoints:

- `GET /api/v1/lab/metadata/sections`: Operational laboratory sections.
- `GET /api/v1/lab/metadata/units`: Configured measurement units and symbols.
- `GET /api/v1/lab/metadata/equipment-statuses`: Equipment lifecycle statuses (`ACTIVE`, `MAINTENANCE`, `OUT_OF_SERVICE`).
- `GET /api/v1/lab/metadata/restriction-modes`: Permitted testing restriction modes (`BLOCK`, `REQUIRE_OVERRIDE`, `WARN`).
- `GET /api/v1/lab/metadata/numbering-tokens`: Available token substitutions (`{FY}`, `{YYYY}`, `{SECTION}`, `{COUNTER}`).
- `GET /api/v1/lab/metadata/tax-categories`: Configurable tax categories and rates.
- `GET /api/v1/lab/settings/options`: Dynamic localization and operational options (timezones, date formats, time formats, currencies, fiscal year start months, numbering reset frequencies, supported tokens).
