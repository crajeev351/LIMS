import { test, expect } from "@playwright/test";

test.describe("Super Admin Master Catalogues UI (Level L3.14)", () => {
  test.beforeEach(async ({ page }) => {
    // Intercept Super Admin auth me and refresh
    await page.route("**/api/v1/super-admin/auth/refresh*", (route) => {
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          access_token: "super-admin-mock-token",
          token_type: "bearer",
        }),
      });
    });

    await page.route("**/api/v1/super-admin/auth/me*", (route) => {
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          id: "admin-uuid-1",
          email: "admin@imperiumlims.internal",
          fullName: "Platform Super Admin",
          role: "SUPER_ADMIN",
        }),
      });
    });
  });

  test("1. Master Test Catalogue: lists tests, filters discipline, and opens creation modal", async ({
    page,
  }) => {
    await page.route("**/api/v1/super-admin/master-tests*", (route) => {
      if (route.request().method() === "POST") {
        route.fulfill({
          status: 201,
          contentType: "application/json",
          body: JSON.stringify({
            id: "test-uuid-1",
            code: "MT-CONC-001",
            name: "Compressive Strength of Concrete",
            discipline: "MECHANICAL",
            sub_discipline: "Concrete",
            default_standard_code: "IS 516",
            default_turnaround_days: 7,
            nabl_accredited: true,
            is_system: true,
            is_active: true,
            created_at: new Date().toISOString(),
            updated_at: new Date().toISOString(),
          }),
        });
        return;
      }

      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          items: [
            {
              id: "test-uuid-1",
              code: "MT-CONC-001",
              name: "Compressive Strength of Concrete Cubes",
              discipline: "MECHANICAL",
              sub_discipline: "Concrete",
              default_standard_code: "IS 516",
              default_turnaround_days: 7,
              nabl_accredited: true,
              is_system: true,
              is_active: true,
              created_at: new Date().toISOString(),
              updated_at: new Date().toISOString(),
            },
          ],
          total: 1,
          page: 1,
          page_size: 10,
          total_pages: 1,
        }),
      });
    });

    await page.goto("/super-admin/master-tests");
    await expect(
      page.getByRole("heading", { name: "Central Master Test Catalogue" })
    ).toBeVisible();
    await expect(page.getByText("MT-CONC-001")).toBeVisible();
    await expect(page.getByText("Compressive Strength of Concrete Cubes")).toBeVisible();
    await expect(page.getByText("NABL")).toBeVisible();

    // Open Add Master Test Modal
    await page.getByRole("button", { name: "Add Master Test" }).click();
    await expect(page.getByText("Register Master Test Blueprint")).toBeVisible();
    await page.getByRole("button", { name: "Cancel" }).click();
  });

  test("2. Standards & Methods: switches tabs, lists standards and testing methods", async ({
    page,
  }) => {
    await page.route("**/api/v1/super-admin/standards*", (route) => {
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify([
          {
            id: "std-uuid-1",
            code: "IS 516: 2021",
            name: "Hardened Concrete - Methods of Test",
            organization: "BIS",
            year: "2021",
            status: "CURRENT",
            description: "Compressive and flexural testing",
            is_active: true,
            methods_count: 2,
            created_at: new Date().toISOString(),
            updated_at: new Date().toISOString(),
          },
        ]),
      });
    });

    await page.route("**/api/v1/super-admin/methods*", (route) => {
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify([
          {
            id: "method-uuid-1",
            standard_id: "std-uuid-1",
            standard_code: "IS 516: 2021",
            code: "IS 516:CL-5",
            name: "Cube Compressive Strength Determination",
            apparatus_required: "2000 kN Compression Testing Machine (CTM)",
            sample_preparation: "28-day water curing",
            is_active: true,
            created_at: new Date().toISOString(),
            updated_at: new Date().toISOString(),
          },
        ]),
      });
    });

    await page.goto("/super-admin/standards");
    await expect(
      page.getByRole("heading", { name: "Standards & Testing Methods Master" })
    ).toBeVisible();
    await expect(page.getByText("IS 516: 2021")).toBeVisible();
    await expect(page.getByText("BIS (2021)")).toBeVisible();

    // Switch to Methods tab
    await page.getByRole("button", { name: /Testing Methods & Procedures/i }).click();
    await expect(page.getByText("IS 516:CL-5")).toBeVisible();
    await expect(page.getByText("Cube Compressive Strength Determination")).toBeVisible();
  });

  test("3. Measurement Units: renders catalog and tests live SI conversion sandbox", async ({
    page,
  }) => {
    await page.route("**/api/v1/super-admin/units/convert*", (route) => {
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          converted_value: 100000,
          source_unit: "kN",
          target_unit: "N",
          dimension: "FORCE",
          formula_used:
            "base_value = (val * 1000.0) + 0.0 -> target_val = (base_value - 0.0) / 1.0",
        }),
      });
    });

    await page.route("**/api/v1/super-admin/units*", (route) => {
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify([
          {
            id: "unit-uuid-1",
            name: "Kilonewton",
            symbol: "kN",
            dimension: "FORCE",
            base_unit_symbol: "N",
            conversion_factor_to_base: 1000,
            conversion_offset: 0,
            is_system: true,
            is_active: true,
            created_at: new Date().toISOString(),
            updated_at: new Date().toISOString(),
          },
          {
            id: "unit-uuid-2",
            name: "Megapascal",
            symbol: "MPa",
            dimension: "PRESSURE",
            base_unit_symbol: "Pa",
            conversion_factor_to_base: 1000000,
            conversion_offset: 0,
            is_system: true,
            is_active: true,
            created_at: new Date().toISOString(),
            updated_at: new Date().toISOString(),
          },
        ]),
      });
    });

    await page.goto("/super-admin/units");
    await expect(
      page.getByRole("heading", { name: "Measurement Units & Conversions Master" })
    ).toBeVisible();
    await expect(page.getByText("Kilonewton")).toBeVisible();
    await expect(page.getByText("Megapascal")).toBeVisible();

    // Execute SI Conversion sandbox
    await page.getByRole("button", { name: "Convert Unit" }).click();
    await expect(page.getByText("100000 N")).toBeVisible();
    await expect(page.getByText("Calculated Dimension:")).toBeVisible();
  });

  test("4. Safe Formula Sandbox: renders master equations and evaluates AST expression", async ({
    page,
  }) => {
    await page.route("**/api/v1/super-admin/formulas/sandbox/execute*", (route) => {
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          result: 20,
          execution_time_ms: 0.85,
          ast_validated: true,
          warnings: [],
        }),
      });
    });

    await page.route("**/api/v1/super-admin/formulas*", (route) => {
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          items: [
            {
              id: "formula-uuid-1",
              code: "FORM-COMP-001",
              name: "Concrete Cube Compressive Strength",
              description: "Standard formula for cube compressive strength",
              return_unit: "N/mm²",
              is_active: true,
              current_version_id: "ver-uuid-1",
              current_version_number: 1,
              current_expression: "(load * 1000) / (length * width)",
              created_at: new Date().toISOString(),
              updated_at: new Date().toISOString(),
            },
          ],
          total: 1,
          page: 1,
          page_size: 10,
          total_pages: 1,
        }),
      });
    });

    await page.goto("/super-admin/formulas");
    await expect(
      page.getByRole("heading", { name: "Formulas Calculation Sandbox & Master Versioning" })
    ).toBeVisible();
    await expect(page.getByText("FORM-COMP-001")).toBeVisible();
    await expect(page.getByText("Concrete Cube Compressive Strength")).toBeVisible();

    // Execute Sandbox evaluation
    await page.getByRole("button", { name: "Evaluate in Sandbox" }).click();
    await expect(page.getByText("Computed Evaluation Result:")).toBeVisible();
    await expect(page.getByText("20")).toBeVisible();
    await expect(page.getByText("AST Whitelist: VERIFIED")).toBeVisible();
  });

  test("5. Templates Master: renders datasheets and reports with anti-tamper hash badges", async ({
    page,
  }) => {
    await page.route("**/api/v1/super-admin/datasheets*", (route) => {
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify([
          {
            id: "ds-uuid-1",
            code: "DS-CONC-001",
            name: "Cube Compressive Strength Datasheet",
            discipline: "MECHANICAL",
            version: 1,
            schema_definition: { parameters: [{ code: "load", label: "Max Load", unit: "kN" }] },
            anti_tamper_hash: "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
            is_published: true,
            is_active: true,
            created_at: new Date().toISOString(),
            updated_at: new Date().toISOString(),
          },
        ]),
      });
    });

    await page.route("**/api/v1/super-admin/report-templates*", (route) => {
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify([
          {
            id: "rep-uuid-1",
            code: "REP-CONC-001",
            name: "ISO 17025 Test Certificate for Concrete Specimens",
            discipline: "MECHANICAL",
            version: 2,
            anti_tamper_hash: "a591a6d40bf420404a011733cfb7b190d62c65bf0bcda32b57b277d9ad9f146e",
            is_published: true,
            is_active: true,
            created_at: new Date().toISOString(),
            updated_at: new Date().toISOString(),
          },
        ]),
      });
    });

    await page.goto("/super-admin/templates");
    await expect(
      page.getByRole("heading", { name: "Templates Master & Anti-Tamper Verification" })
    ).toBeVisible();
    await expect(page.getByText("DS-CONC-001")).toBeVisible();
    await expect(page.getByText("Cube Compressive Strength Datasheet")).toBeVisible();
    await expect(page.getByText("e3b0c44298fc1c14...")).toBeVisible();
    await expect(page.getByText("Locked & Published")).toBeVisible();

    // Switch to Reports tab
    await page.getByRole("button", { name: /Report Certificate Templates/i }).click();
    await expect(page.getByText("REP-CONC-001")).toBeVisible();
    await expect(page.getByText("ISO 17025 Test Certificate for Concrete Specimens")).toBeVisible();
    await expect(page.getByText("a591a6d40bf42040...")).toBeVisible();
  });
});
