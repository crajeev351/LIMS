import { test, expect } from "@playwright/test";

test.describe("Laboratory Admin Configuration & Equipment Web UI (Level L3.15)", () => {
  test.beforeEach(async ({ page }) => {
    // Intercept Lab auth session refresh and me
    await page.route("**/api/v1/lab/auth/refresh*", (route) => {
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          access_token: "lab-mock-jwt-token-12345",
          token_type: "bearer",
        }),
      });
    });

    await page.route("**/api/v1/lab/auth/me*", (route) => {
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          user: {
            id: "user-uuid-1",
            email: "admin@apexlab.in",
            fullName: "Dr. Rajesh Sharma",
            tenantId: "tenant-uuid-1",
            isSuperAdmin: false,
          },
          laboratory: {
            id: "lab-uuid-1",
            name: "Apex Materials Testing Laboratory",
            code: "APEX-01",
            status: "ACTIVE",
          },
          subscription: {
            status: "ACTIVE",
            plan_name: "Enterprise Testing",
            end_date: "2027-12-31T23:59:59Z",
          },
          permissions: ["SETTINGS:VIEW", "SETTINGS:EDIT", "EQUIPMENT:VIEW", "EQUIPMENT:CREATE"],
        }),
      });
    });
  });

  test("1. Lab Settings & Atomic Numbering: loads profile, operations, and previews dry-run number", async ({
    page,
  }) => {
    await page.route("**/api/v1/lab/settings", (route) => {
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          profile: {
            id: "lab-uuid-1",
            tenant_id: "tenant-uuid-1",
            name: "Apex Materials Testing Laboratory",
            legal_name: "Apex Metrology & Testing Services Pvt Ltd",
            gst_number: "27AAAAA0000A1Z5",
            pan_number: "ABCDE1234F",
            contact_number: "+91 98765 43210",
            official_email: "contact@apexlab.in",
            website: "https://apexlab.in",
            address_line1: "Plot 42, MIDC Industrial Area",
            city: "Navi Mumbai",
            state: "Maharashtra",
            pincode: "400705",
            country: "India",
            status: "ACTIVE",
          },
          operational_settings: {
            id: "ops-uuid-1",
            tenant_id: "tenant-uuid-1",
            laboratory_id: "lab-uuid-1",
            timezone: "Asia/Kolkata",
            date_format: "DD/MM/YYYY",
            time_format: "24H",
            currency_code: "INR",
            financial_year_start_month: 4,
            nabl_accreditation_number: "TC-8921",
            nabl_valid_until: "2028-06-30",
            digital_signature_enabled: true,
            qr_code_verification_enabled: true,
            custom_settings: {},
            created_at: new Date().toISOString(),
            updated_at: new Date().toISOString(),
          },
        }),
      });
    });

    await page.route("**/api/v1/lab/numbering/sequences*", (route) => {
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          items: [
            {
              id: "seq-uuid-1",
              tenant_id: "tenant-uuid-1",
              entity_type: "SAMPLE",
              prefix: "IMP/SMP/{FY}/",
              suffix: null,
              current_number: 142,
              padding_length: 5,
              reset_frequency: "FINANCIAL_YEAR",
              is_active: true,
              created_at: new Date().toISOString(),
              updated_at: new Date().toISOString(),
            },
          ],
          total: 1,
        }),
      });
    });

    await page.route("**/api/v1/lab/numbering/sequences/SAMPLE/preview*", (route) => {
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          entity_type: "SAMPLE",
          next_number: 143,
          formatted_preview: "IMP/SMP/26-27/00143",
          reset_frequency: "FINANCIAL_YEAR",
          current_financial_year: "2026-2027",
        }),
      });
    });

    await page.goto("/lab/settings");
    await expect(
      page.getByRole("heading", { name: "Laboratory Settings & Numbering Configuration" })
    ).toBeVisible();

    // Verify Organization Profile fields populated
    await expect(page.locator('input[value="Apex Materials Testing Laboratory"]')).toBeVisible();
    await expect(page.locator('input[value="27AAAAA0000A1Z5"]')).toBeVisible();
    await expect(page.locator('input[value="Navi Mumbai"]')).toBeVisible();

    // Switch to Document Numbering Engine Tab
    await page.getByRole("button", { name: /Document Numbering Engine/i }).click();
    await expect(page.getByText("IMP/SMP/26-27/00143")).toBeVisible();
    await expect(page.getByText("Next Sequence Counter:")).toBeVisible();
  });

  test("2. Equipment Register: lists assets, shows expiring alert, and opens register modal", async ({
    page,
  }) => {
    await page.route("**/api/v1/lab/sections*", (route) => {
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify([
          { id: "sec-uuid-1", name: "Civil Construction", code: "CIVIL", is_active: true },
        ]),
      });
    });

    await page.route("**/api/v1/lab/equipment/calibrations/expiring*", (route) => {
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          items: [
            {
              instrument_id: "inst-uuid-1",
              asset_code: "CTM-2000-01",
              name: "2000 kN Compression Testing Machine",
              due_date: "2026-11-20",
              days_until_expiry: 4,
              is_overdue: false,
              section_name: "Civil Construction",
            },
          ],
          total: 1,
          page: 1,
          page_size: 50,
          total_pages: 1,
        }),
      });
    });

    await page.route("**/api/v1/lab/equipment*", (route) => {
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          items: [
            {
              id: "inst-uuid-1",
              tenant_id: "tenant-uuid-1",
              laboratory_id: "lab-uuid-1",
              section_id: "sec-uuid-1",
              section_name: "Civil Construction",
              instrument_id: "CTM-2000-01",
              name: "2000 kN Compression Testing Machine",
              manufacturer: "Aimil Ltd.",
              model_number: "AIM-314E",
              serial_number: "SN-89211",
              range_minimum: 0,
              range_maximum: 2000,
              unit_symbol: "kN",
              least_count: 0.1,
              calibration_frequency_days: 365,
              current_calibration_due: "2026-11-20",
              status: "ACTIVE",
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

    await page.goto("/lab/equipment");
    await expect(
      page.getByRole("heading", { name: "Equipment & Instrument Master Register" })
    ).toBeVisible();

    // Verify alert banner
    await expect(
      page.getByText("Attention: 1 Instrument(s) Overdue or Expiring Within 30 Days")
    ).toBeVisible();
    await expect(page.getByText("CTM-2000-01")).toBeVisible();
    await expect(page.getByText("2000 kN Compression Testing Machine")).toBeVisible();
    await expect(page.getByText("0 – 2000 kN")).toBeVisible();

    // Open Register modal
    await page.getByRole("button", { name: "Register Instrument" }).click();
    await expect(page.getByText("Register Laboratory Equipment Asset")).toBeVisible();
    await page.getByRole("button", { name: "Cancel" }).click();
  });

  test("3. Equipment Detail & Calibration Governance: readiness badge, calibration records, and Quality Head override", async ({
    page,
  }) => {
    await page.route("**/api/v1/lab/equipment/inst-uuid-1", (route) => {
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          id: "inst-uuid-1",
          tenant_id: "tenant-uuid-1",
          laboratory_id: "lab-uuid-1",
          section_id: "sec-uuid-1",
          section_name: "Civil Construction",
          instrument_id: "CTM-2000-01",
          name: "2000 kN Compression Testing Machine",
          manufacturer: "Aimil Ltd.",
          model_number: "AIM-314E",
          serial_number: "SN-89211",
          range_minimum: 0,
          range_maximum: 2000,
          unit_symbol: "kN",
          least_count: 0.1,
          installation_date: "2024-01-15",
          calibration_frequency_days: 365,
          current_calibration_due: "2026-11-20",
          status: "ACTIVE",
          is_active: true,
          created_at: new Date().toISOString(),
          updated_at: new Date().toISOString(),
        }),
      });
    });

    await page.route("**/api/v1/lab/equipment/inst-uuid-1/readiness*", (route) => {
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          instrument_id: "inst-uuid-1",
          asset_code: "CTM-2000-01",
          name: "2000 kN Compression Testing Machine",
          is_operational: true,
          is_calibration_valid: true,
          is_ready_for_testing: true,
          blocking_reasons: [],
          calibration_status: "VALID",
          due_date: "2026-11-20",
          days_until_expiry: 4,
        }),
      });
    });

    await page.route("**/api/v1/lab/equipment/inst-uuid-1/calibrations*", (route) => {
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          items: [
            {
              id: "cal-uuid-1",
              tenant_id: "tenant-uuid-1",
              instrument_id: "inst-uuid-1",
              calibration_date: "2025-11-20",
              due_date: "2026-11-20",
              calibrated_by_agency: "National Physical Laboratory Metrology Cell",
              certificate_number: "NPL/CAL/2025/892",
              traceability_details: "NPL Primary Force Standard",
              uncertainty_measurement: "+/- 0.4% at k=2",
              status: "VALID",
              days_until_expiry: 4,
              created_at: new Date().toISOString(),
              updated_at: new Date().toISOString(),
            },
          ],
          total: 1,
          page: 1,
          page_size: 50,
          total_pages: 1,
        }),
      });
    });

    await page.goto("/lab/equipment/inst-uuid-1");
    await expect(page.getByText("CTM-2000-01")).toBeVisible();
    await expect(page.getByText("READY FOR TESTING")).toBeVisible();
    await expect(page.getByText("NPL/CAL/2025/892")).toBeVisible();
    await expect(page.getByText("National Physical Laboratory Metrology Cell")).toBeVisible();

    // Open Record Calibration modal
    await page.getByRole("button", { name: "Record Calibration" }).click();
    await expect(page.getByText("Record Calibration Event")).toBeVisible();
    await page.getByRole("button", { name: "Cancel" }).click();
  });

  test("4. Test Catalogue & Dynamic Price Quote Calculator: computes subtotal and GST", async ({
    page,
  }) => {
    await page.route("**/api/v1/lab/catalogue/tests*", (route) => {
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          items: [
            {
              id: "en-test-1",
              tenant_id: "tenant-uuid-1",
              laboratory_id: "lab-uuid-1",
              master_test_id: "mt-uuid-1",
              master_test_code: "MT-CONC-001",
              master_test_name: "Compressive Strength of Concrete",
              discipline: "MECHANICAL",
              section_name: "Civil Construction",
              standard_price: 1500,
              minimum_price: 1000,
              sac_code: "998346",
              gst_rate_percent: 18,
              is_accredited: true,
              turnaround_days: 7,
              is_enabled: true,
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

    await page.route("**/api/v1/lab/catalogue/calculate-quote*", (route) => {
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          master_test_id: "mt-uuid-1",
          master_test_code: "MT-CONC-001",
          master_test_name: "Compressive Strength of Concrete",
          customer_id: null,
          pricing_source: "LAB_STANDARD_PRICE",
          unit_rate: 1500,
          quantity: 3,
          subtotal: 4500,
          sac_code: "998346",
          gst_rate_percent: 18,
          gst_amount: 810,
          total_price: 5310,
          is_accredited: true,
          turnaround_days: 7,
        }),
      });
    });

    await page.goto("/lab/catalogue/tests");
    await expect(
      page.getByRole("heading", { name: "Laboratory Test Catalogue & Pricing Engine" })
    ).toBeVisible();

    await expect(page.getByText("MT-CONC-001")).toBeVisible();
    await expect(page.getByText("Compressive Strength of Concrete")).toBeVisible();
    await expect(page.getByText("₹ 1,500")).toBeVisible();

    // Use Dynamic Price Quote Estimator
    await page.getByRole("combobox").first().selectOption("mt-uuid-1");
    await page.getByRole("spinbutton").first().fill("3");
    await page.getByRole("button", { name: "Generate Quote" }).click();

    // Verify calculated quote output
    await expect(page.getByText("₹4,500")).toBeVisible();
    await expect(page.getByText("+ ₹810")).toBeVisible();
    await expect(page.getByText("₹5,310")).toBeVisible();
  });
});
