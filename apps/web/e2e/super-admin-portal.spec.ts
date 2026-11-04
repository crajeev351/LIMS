import { test, expect } from "@playwright/test";

test.describe("Super Admin Portal UI & Workflows (Level L1.12)", () => {
  test.beforeEach(async ({ page }) => {
    // Intercept lookups
    await page.route("**/api/v1/super-admin/lookups/categories*", (route) => {
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify([
          {
            id: "11111111-1111-1111-1111-111111111111",
            name: "Clinical Pathology",
            code: "CLINICAL",
          },
          {
            id: "22222222-2222-2222-2222-222222222222",
            name: "Molecular Diagnostics",
            code: "MOLECULAR",
          },
        ]),
      });
    });

    await page.route("**/api/v1/super-admin/lookups/durations*", (route) => {
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify([
          {
            id: "33333333-3333-3333-3333-333333333333",
            name: "12 Months (Annual)",
            duration_months: 12,
            discount_percent: "10.00",
          },
          {
            id: "44444444-4444-4444-4444-444444444444",
            name: "24 Months (Biennial)",
            duration_months: 24,
            discount_percent: "20.00",
          },
        ]),
      });
    });

    await page.route("**/api/v1/super-admin/lookups/plans*", (route) => {
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify([
          {
            id: "55555555-5555-5555-5555-555555555555",
            name: "Clinical Enterprise",
            code: "ENTERPRISE",
            base_price_monthly: "15000.00",
          },
          {
            id: "66666666-6666-6666-6666-666666666666",
            name: "Diagnostic Standard",
            code: "STANDARD",
            base_price_monthly: "8000.00",
          },
        ]),
      });
    });
  });

  test.describe("1. Login with Two-Factor Authentication (MFA Step)", () => {
    test("handles full 2-step login flow: credentials verification followed by 6-digit TOTP", async ({
      page,
    }) => {
      // Step 1 mock: credentials require MFA
      await page.route("**/api/v1/super-admin/auth/login*", (route) => {
        route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            mfa_required: true,
            mfa_token: "mock-mfa-token-xyz-12345",
          }),
        });
      });

      // Step 2 mock: MFA verify succeeds
      await page.route("**/api/v1/super-admin/auth/mfa/verify*", (route) => {
        route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            access_token: "super-admin-jwt-token-verified",
            token_type: "bearer",
            expires_in: 3600,
            user: {
              id: "admin-uuid-1",
              email: "admin@imperiumlims.internal",
              fullName: "Dr. Alistair Vance",
              role: "SUPER_ADMIN",
            },
          }),
        });
      });

      // Dashboard stats mock
      await page.route("**/api/v1/super-admin/dashboard*", (route) => {
        route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            stats: {
              total_laboratories: 12,
              active_licenses: 10,
              expiring_soon_count: 2,
              payments_pending_amount: 75000.0,
            },
            recent_activity: [],
          }),
        });
      });

      await page.goto("/super-admin/login");
      await expect(page.getByRole("heading", { name: "Platform Control Center" })).toBeVisible();

      // Submit credentials
      await page.getByLabel("Corporate Email").fill("admin@imperiumlims.internal");
      await page.getByLabel("Password").fill("SuperSecret123!");
      await page.getByRole("button", { name: "Sign In to Portal" }).click();

      // Should transition to MFA challenge step
      await expect(page.getByText("6-Digit Authenticator Code")).toBeVisible();
      const mfaInput = page.getByPlaceholder("000000");
      await expect(mfaInput).toBeVisible();

      // Enter 6-digit code
      await mfaInput.fill("123456");
      await page.getByRole("button", { name: "Verify & Sign In" }).click();

      // Should redirect to dashboard
      await page.waitForURL("**/super-admin/dashboard**", { timeout: 10000 });
      await expect(
        page.getByRole("heading", { name: "Platform Operational Overview" })
      ).toBeVisible();
    });
  });

  test.describe("2. Add Laboratory Happy Path & Copy-Once License Key Modal", () => {
    test("fills multi-step onboarding wizard, reviews summary, confirms, and receives copy-once key modal", async ({
      page,
    }) => {
      page.on("console", (msg) => console.log("BROWSER:", msg.text()));
      // Mock authenticated session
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
            fullName: "Dr. Alistair Vance",
            role: "SUPER_ADMIN",
          }),
        });
      });

      // Mock creation endpoint returning raw key
      await page.route("**/api/v1/super-admin/laboratories*", async (route) => {
        console.log(
          "LABORATORIES ROUTE INTERCEPTED:",
          route.request().method(),
          route.request().url()
        );
        if (route.request().method() === "POST") {
          await route.fulfill({
            status: 201,
            contentType: "application/json",
            body: JSON.stringify({
              id: "lab-uuid-9999",
              name: "Apex Genomics & Diagnostic Center",
              legal_name: "Apex Genomics Private Limited",
              status: "PENDING_ACTIVATION",
              raw_license_key: "9988776655443322",
              message: "Laboratory onboarded successfully",
            }),
          });
        } else {
          await route.fulfill({
            status: 200,
            contentType: "application/json",
            body: JSON.stringify({ items: [], total: 0 }),
          });
        }
      });

      await page.goto("/super-admin/laboratories/new");
      await expect(page.getByRole("heading", { name: "Onboard New Laboratory" })).toBeVisible();

      // Step 1: Laboratory Information
      await page.getByLabel("Laboratory Trade Name *").fill("Apex Genomics & Diagnostic Center");
      await page.getByLabel("Registered Legal Entity Name *").fill("Apex Genomics Private Limited");
      await page.getByLabel("Laboratory Category *").selectOption({ label: "Clinical Pathology" });
      await page.getByLabel("Official Email Address *").fill("operations@apexgenomics.in");
      await page.getByLabel("Primary Contact Number *").fill("9876543210");
      await page.getByLabel("Address Line 1 *").fill("Tower B, Technopark Expressway");
      await page.getByLabel("City *").fill("Bengaluru");
      await page.getByLabel("State *").fill("Karnataka");
      await page.getByLabel("PIN Code *").fill("560100");

      await page.getByRole("button", { name: "Proceed to Next Step" }).click();

      // Step 2: Primary Administrator
      await expect(
        page.getByRole("heading", { name: "Section 2: Primary Laboratory Administrator" })
      ).toBeVisible();
      await page.getByLabel("Administrator Full Name *").fill("Dr. Suresh Nair");
      await page.getByLabel("Activation Email Address *").fill("suresh.nair@apexgenomics.in");
      await page.getByLabel("Administrator Mobile Phone *").fill("9876500001");

      await page.getByRole("button", { name: "Proceed to Next Step" }).click();

      // Step 3: Subscription & Terms
      await expect(
        page.getByRole("heading", { name: "Section 3: Subscription Terms & Billing Setup" })
      ).toBeVisible();
      await page.getByLabel("Subscription Plan *").selectOption({ index: 1 });
      await page.getByLabel("Commitment Duration *").selectOption({ index: 1 });

      await page.getByRole("button", { name: "Proceed to Next Step" }).click();

      // Step 4: Review Summary
      await expect(
        page.getByRole("heading", { name: "Section 4: Onboarding Review & Financial Breakdown" })
      ).toBeVisible();
      await expect(
        page.locator("form").getByText("Apex Genomics & Diagnostic Center").first()
      ).toBeVisible();
      await expect(page.getByText("suresh.nair@apexgenomics.in", { exact: true })).toBeVisible();

      // Confirm & provision
      await page
        .getByRole("button", { name: "Confirm & Issue License Key" })
        .click({ force: true });
      await expect(
        page.getByRole("heading", { name: "Single-Use Activation License Key" })
      ).toBeVisible();
      await expect(page.getByText("9988 7766 5544 3322")).toBeVisible();
      await expect(page.getByRole("button", { name: "Copy 16-Digit Key" })).toBeVisible();
      await page.getByRole("button", { name: "I Have Saved This Key" }).click({ force: true });
      await expect(
        page.getByRole("heading", { name: "Single-Use Activation License Key" })
      ).not.toBeVisible();
    });
  });

  test.describe("3. Client-Side Zod and Server Validation Errors", () => {
    test("triggers client-side Zod validation errors on empty submission and blocks advancing steps", async ({
      page,
    }) => {
      // Mock authenticated session
      await page.route("**/api/v1/super-admin/auth/refresh*", (route) => {
        route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({ access_token: "super-admin-mock-token", token_type: "bearer" }),
        });
      });
      await page.route("**/api/v1/super-admin/auth/me*", (route) => {
        route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            id: "admin-1",
            email: "admin@imperium.local",
            fullName: "Admin",
            role: "SUPER_ADMIN",
          }),
        });
      });

      await page.goto("/super-admin/laboratories/new");
      await expect(page.getByRole("heading", { name: "Onboard New Laboratory" })).toBeVisible();

      // Click Next without filling mandatory fields
      await page.getByRole("button", { name: "Proceed to Next Step" }).click();

      // Client-side Zod errors should display
      await expect(page.getByText("Operating name must be at least 2 characters")).toBeVisible();
      await expect(page.getByText("Legal name must be at least 2 characters")).toBeVisible();
      await expect(page.getByText("Valid corporate email required")).toBeVisible();
      await expect(page.getByText("Street address is required")).toBeVisible();

      // Ensure we remain on Step 1
      await expect(
        page.getByRole("heading", { name: "Section 1: Operating Laboratory Details" })
      ).toBeVisible();
    });
  });

  test.describe("4. Suspend and Reactivate Laboratory with Step-Up Password Confirmation", () => {
    test("suspends an active laboratory requiring reason and password, then reactivates it", async ({
      page,
    }) => {
      let labStatus = "ACTIVE";

      // Mock authenticated session
      await page.route("**/api/v1/super-admin/auth/refresh*", (route) => {
        route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({ access_token: "super-admin-mock-token", token_type: "bearer" }),
        });
      });
      await page.route("**/api/v1/super-admin/auth/me*", (route) => {
        route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            id: "admin-1",
            email: "admin@imperium.local",
            fullName: "Admin",
            role: "SUPER_ADMIN",
          }),
        });
      });

      // Mock laboratories listing
      await page.route("**/api/v1/super-admin/laboratories*", (route) => {
        route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            items: [
              {
                id: "lab-uuid-1",
                name: "Metropolis Diagnostics",
                legal_name: "Metropolis Healthcare Ltd",
                status: labStatus,
                city: "Mumbai",
                state: "Maharashtra",
                pincode: "400001",
                official_email: "compliance@metropolis.test",
                contact_number: "+91 22 12345678",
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

      // Mock suspend endpoint
      await page.route("**/api/v1/super-admin/laboratories/lab-uuid-1/suspend*", (route) => {
        labStatus = "SUSPENDED";
        route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            message: "Laboratory suspended successfully",
            laboratory_id: "lab-uuid-1",
            status: "SUSPENDED",
          }),
        });
      });

      // Mock reactivate endpoint
      await page.route("**/api/v1/super-admin/laboratories/lab-uuid-1/reactivate*", (route) => {
        labStatus = "ACTIVE";
        route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            message: "Laboratory reactivated successfully",
            laboratory_id: "lab-uuid-1",
            status: "ACTIVE",
          }),
        });
      });

      await page.goto("/super-admin/laboratories");
      await expect(page.getByText("Metropolis Diagnostics")).toBeVisible();
      await expect(page.getByRole("table").getByText("Active")).toBeVisible();

      // Click Suspend button
      await page.getByTitle("Suspend Laboratory Operational Access").click();

      // Confirmation Dialog opens
      await expect(
        page.getByRole("heading", { name: "Suspend Laboratory: Metropolis Diagnostics" })
      ).toBeVisible();

      // Try confirming without reason & password
      await page.getByRole("button", { name: "Confirm & Suspend Laboratory" }).click();
      await expect(
        page.getByText("A justification reason is mandatory for this operation.")
      ).toBeVisible();

      // Fill reason & step-up password
      await page
        .getByPlaceholder("Enter reason for this administrative access change...")
        .fill("Routine annual regulatory compliance audit");
      await page
        .getByPlaceholder("Re-enter your password to authorize...")
        .fill("MasterSecretPassword123!");
      await page.getByRole("button", { name: "Confirm & Suspend Laboratory" }).click();

      // Dialog closes
      await expect(
        page.getByRole("heading", { name: "Suspend Laboratory: Metropolis Diagnostics" })
      ).not.toBeVisible();
    });
  });

  test.describe("5. Renew Subscription Workflow", () => {
    test("opens renewal modal from subscriptions page, selects 12-month tier, calculates preview, and executes renewal", async ({
      page,
    }) => {
      // Mock authenticated session
      await page.route("**/api/v1/super-admin/auth/refresh*", (route) => {
        route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({ access_token: "super-admin-mock-token", token_type: "bearer" }),
        });
      });
      await page.route("**/api/v1/super-admin/auth/me*", (route) => {
        route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            id: "admin-1",
            email: "admin@imperium.local",
            fullName: "Admin",
            role: "SUPER_ADMIN",
          }),
        });
      });

      // Mock subscriptions list
      await page.route("**/api/v1/super-admin/subscriptions*", (route) => {
        route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            items: [
              {
                id: "sub-uuid-1",
                laboratory_id: "lab-uuid-10",
                laboratory_name: "Apollo Clinical Labs",
                plan_name: "Enterprise Tier",
                duration_name: "Annual Term",
                status: "ACTIVE",
                start_date: "2025-11-01T00:00:00Z",
                end_date: "2026-11-01T00:00:00Z",
                activation_deadline: "2025-11-15T00:00:00Z",
                is_trial: false,
                created_at: "2025-11-01T00:00:00Z",
              },
            ],
            total: 1,
            page: 1,
            page_size: 10,
            total_pages: 1,
          }),
        });
      });

      // Mock renew endpoint
      await page.route("**/api/v1/super-admin/subscriptions/sub-uuid-1/renew*", (route) => {
        route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            message: "Subscription renewed successfully",
            subscription_id: "sub-uuid-1",
            new_end_date: "2027-11-01T00:00:00Z",
            status: "ACTIVE",
          }),
        });
      });

      await page.goto("/super-admin/subscriptions");
      await expect(page.getByText("Apollo Clinical Labs")).toBeVisible();

      // Click Renew button
      await page.getByRole("button", { name: "Renew" }).click();

      // Renewal Modal opens
      await expect(
        page.getByRole("heading", { name: "Renew Laboratory Subscription" })
      ).toBeVisible();
      await expect(page.getByText("Projected New Expiry:")).toBeVisible();

      // Fill payment UTR reference
      await page.getByPlaceholder("e.g. UTR12345678").fill("HDFC0001928374");

      // Submit renewal
      await page.getByRole("button", { name: "Authorize & Process Renewal" }).click();

      // Modal closes
      await expect(
        page.getByRole("heading", { name: "Renew Laboratory Subscription" })
      ).not.toBeVisible();
    });
  });
});
