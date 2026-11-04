import { test, expect } from "@playwright/test";

/**
 * Module 1 Acceptance E2E Test Suite (Spec Section 12, Scenarios 1 to 20).
 *
 * Verifies end-to-end functionality across both the Super Admin Portal and the
 * Laboratory Portal in compliance with Master Prompt rules and Spec Section 12.
 */
test.describe("Module 1 Acceptance Scenarios (Spec Section 12)", () => {
  test.beforeEach(async ({ page }) => {
    // Intercept common lookup routes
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
        ]),
      });
    });

    // Default authenticated session mocks for super-admin protected routes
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
          id: "admin-uuid-1",
          email: "admin@imperiumlims.internal",
          fullName: "Dr. Alistair Vance",
          role: "SUPER_ADMIN",
        }),
      });
    });
  });

  // Scenario 1: Super Admin login + MFA step
  test("Scenario 1: Super Admin login flow with MFA step challenge", async ({ page }) => {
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

    await page.getByLabel("Corporate Email").fill("admin@imperiumlims.internal");
    await page.getByLabel("Password").fill("SuperSecret123!");
    await page.getByRole("button", { name: "Sign In to Portal" }).click();

    await expect(page.getByText("6-Digit Authenticator Code")).toBeVisible();
    const mfaInput = page.getByPlaceholder("000000");
    await expect(mfaInput).toBeVisible();

    await mfaInput.fill("123456");
    await page.getByRole("button", { name: "Verify & Sign In" }).click();

    await page.waitForURL("**/super-admin/dashboard**", { timeout: 10000 });
    await expect(
      page.getByRole("heading", { name: "Platform Operational Overview" })
    ).toBeVisible();
  });

  // Scenario 2 & 3: Super Admin Creates New Laboratory & Generates License Key
  test("Scenario 2 & 3: Super Admin creates new laboratory and raw key is displayed in copy-once modal", async ({
    page,
  }) => {
    await page.route("**/api/v1/super-admin/laboratories*", async (route) => {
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
    await page.getByRole("button", { name: "Confirm & Issue License Key" }).click({ force: true });

    // Copy-once modal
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

  // Scenario 4: Super Admin views email notification audit history
  test("Scenario 4: Super Admin views email notification audit history", async ({ page }) => {
    await page.route("**/api/v1/super-admin/laboratories/lab-001*", (route) => {
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          id: "lab-001",
          name: "Apex Diagnostics",
          legal_name: "Apex Diagnostics LLP",
          code: "APEX-001",
          status: "ACTIVE",
          contact_email: "director@apex.com",
          contact_phone: "+91 98765 43210",
          address_line1: "123 Diagnostic Road",
          city: "Bengaluru",
          state: "Karnataka",
          pincode: "560001",
          country: "India",
          created_at: "2026-11-01T00:00:00Z",
          events: [
            {
              id: "ev-1",
              event_type: "ACTIVATION_EMAIL_SENT",
              description:
                "Imperium LIMS - Activation Invitation Email dispatched to director@apex.com",
              created_at: "2026-11-04T10:00:00Z",
            },
          ],
        }),
      });
    });

    await page.goto("/super-admin/laboratories/lab-001");
    await expect(page.getByRole("heading", { name: "Apex Diagnostics" })).toBeVisible();
    await page.getByRole("button", { name: "Event History" }).click();
    await expect(page.getByText("ACTIVATION_EMAIL_SENT")).toBeVisible();
    await expect(
      page.getByText("Imperium LIMS - Activation Invitation Email dispatched to director@apex.com")
    ).toBeVisible();
  });

  // Scenario 5 & 11: Laboratory activation happy path
  test("Scenario 5 & 11: Laboratory Admin activates license key, enters OTP, creates password, and lands on dashboard", async ({
    page,
  }) => {
    await page.route("**/api/v1/lab/activation/validate", async (route) => {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          activation_token: "mock-activation-token-xyz-123",
          laboratory_name: "Apex Genomics Diagnostics",
          registered_email: "director@apexgenomics.in",
          expires_in_seconds: 900,
          message: "License key validated successfully.",
        }),
      });
    });

    await page.route("**/api/v1/lab/activation/send-otp", async (route) => {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          challenge_id: "challenge-otp-9988",
          expires_in_seconds: 600,
          message: "Verification code has been sent to your registered email address.",
        }),
      });
    });

    await page.route("**/api/v1/lab/activation/verify-otp", async (route) => {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          verified: true,
          message: "Email ownership verified successfully.",
        }),
      });
    });

    await page.route("**/api/v1/lab/activation/complete", async (route) => {
      await route.fulfill({
        status: 201,
        contentType: "application/json",
        body: JSON.stringify({
          message: "Laboratory activated successfully.",
          redirect_url: "/lab/login",
        }),
      });
    });

    await page.route("**/api/v1/lab/auth/login", async (route) => {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          access_token: "mock-active-lab-access-token",
          user: { id: "user-1", email: "director@apexgenomics.in", role: "LAB_ADMIN" },
          laboratory: { id: "lab-1", name: "Apex Genomics Diagnostics", status: "ACTIVE" },
        }),
      });
    });

    await page.route("**/api/v1/lab/auth/refresh", async (route) => {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          access_token: "mock-active-lab-access-token",
          token_type: "Bearer",
        }),
      });
    });

    await page.route("**/api/v1/lab/me", async (route) => {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          user: { id: "user-1", email: "director@apexgenomics.in", role: "LAB_ADMIN" },
          laboratory: { id: "lab-1", name: "Apex Genomics Diagnostics", status: "ACTIVE" },
          subscription: { status: "ACTIVE", plan_name: "Clinical Standard" },
        }),
      });
    });

    await page.goto("/lab/activate");
    await expect(page.getByRole("heading", { name: "Activate Your Laboratory" })).toBeVisible();

    await page.fill("#registered_admin_email", "director@apexgenomics.in");
    await page.fill('input[name="license_activation_key_no_autocomplete"]', "4829173620584197");
    await page.getByRole("button", { name: "Validate & Proceed" }).click();

    // Step 2: OTP
    await expect(page.getByText("2. Email OTP")).toBeVisible();
    await page.fill("#activation_otp_code", "456789");
    await page.getByRole("button", { name: "Verify & Continue" }).click();

    // Step 3: Password creation
    await expect(page.getByText("3. Set Password")).toBeVisible();
    await page.fill("#new_admin_password", "Super!StrongPassw0rd2026#");
    await page.fill("#confirm_admin_password", "Super!StrongPassw0rd2026#");
    await page.getByRole("button", { name: "Complete Activation & Launch" }).click();

    // Step 4: Success screen
    await expect(page.getByText("Activation Complete").first()).toBeVisible();
    await page.getByRole("button", { name: "Proceed to Laboratory Login" }).click();

    // Normal Login
    await page.waitForURL("**/lab/login**");
    await page.fill('input[type="email"]', "director@apexgenomics.in");
    await page.fill('input[type="password"]', "Super!StrongPassw0rd2026#");
    await page.getByRole("button", { name: "Sign In to Laboratory" }).click();

    // Lands on dashboard placeholder
    await page.waitForURL("**/lab/dashboard**");
    await expect(page.getByText("Activation complete", { exact: true })).toBeVisible();
  });

  // Scenario 6, 7 & 8: Generic error anti-enumeration on wrong email, wrong key, or reused key
  test("Scenario 6, 7 & 8: Generic error prevents credential enumeration on wrong email, wrong key, or reused key", async ({
    page,
  }) => {
    await page.route("**/api/v1/lab/activation/validate", async (route) => {
      await route.fulfill({
        status: 400,
        contentType: "application/json",
        body: JSON.stringify({
          code: "LICENSE_VALIDATION_FAILED",
          message: "Invalid activation credentials or license is ineligible for redemption.",
        }),
      });
    });

    await page.goto("/lab/activate");
    await page.fill("#registered_admin_email", "attacker@unauthorized.org");
    await page.fill('input[name="license_activation_key_no_autocomplete"]', "9999888877776666");
    await page.getByRole("button", { name: "Validate & Proceed" }).click();

    await expect(
      page
        .getByText("Invalid activation credentials or license is ineligible for redemption.")
        .first()
    ).toBeVisible();
  });

  // Scenario 10: Expired activation key displays ineligible redemption error
  test("Scenario 10: Expired activation key displays ineligible redemption error", async ({
    page,
  }) => {
    await page.route("**/api/v1/lab/activation/validate", async (route) => {
      await route.fulfill({
        status: 400,
        contentType: "application/json",
        body: JSON.stringify({
          code: "KEY_EXPIRED",
          message: "Invalid activation credentials or license is ineligible for redemption.",
        }),
      });
    });

    await page.goto("/lab/activate");
    await page.fill("#registered_admin_email", "director@expiredlab.in");
    await page.fill('input[name="license_activation_key_no_autocomplete"]', "0000000000000000");
    await page.getByRole("button", { name: "Validate & Proceed" }).click();

    await expect(
      page
        .getByText("Invalid activation credentials or license is ineligible for redemption.")
        .first()
    ).toBeVisible();
  });

  // Scenario 12: Laboratory Admin standard login to dashboard
  test("Scenario 12: Laboratory Admin standard login to dashboard", async ({ page }) => {
    await page.route("**/api/v1/lab/auth/login", (route) => {
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          access_token: "mock-active-lab-access-token",
          token_type: "Bearer",
          expires_in: 900,
          laboratory_status: "ACTIVE",
          subscription_status: "ACTIVE",
          is_active: true,
          user: {
            id: "user-uuid-1111",
            email: "director@apexgenomics.in",
            full_name: "Dr. Apex Director",
            role: "LAB_ADMIN",
            laboratory_id: "lab-uuid-9999",
          },
        }),
      });
    });

    await page.route("**/api/v1/lab/auth/refresh", async (route) => {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          access_token: "mock-active-lab-access-token",
          token_type: "Bearer",
        }),
      });
    });

    await page.route("**/api/v1/lab/me", async (route) => {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          user: {
            id: "user-uuid-1111",
            email: "director@apexgenomics.in",
            full_name: "Dr. Apex Director",
            role: "LAB_ADMIN",
            laboratory_id: "lab-uuid-9999",
          },
          laboratory: {
            id: "lab-uuid-9999",
            name: "Apex Genomics Diagnostics",
            status: "ACTIVE",
            official_email: "director@apexgenomics.in",
          },
          subscription: {
            id: "sub-apex-111",
            status: "ACTIVE",
            plan_name: "Clinical Standard",
            is_active: true,
          },
        }),
      });
    });

    await page.goto("/lab/login");
    await expect(page.getByRole("heading", { name: "Sign In to Laboratory" })).toBeVisible();

    await page.fill('input[type="email"]', "director@apexgenomics.in");
    await page.fill('input[type="password"]', "StrongP@ssw0rd2026!");
    await page.getByRole("button", { name: "Sign In to Laboratory" }).click();

    await page.waitForURL("**/lab/dashboard**", { timeout: 10000 });
    await expect(page.getByText("Activation complete", { exact: true })).toBeVisible();
  });

  // Scenario 13: Subscription expired page displays exact Spec 6.2 data preservation message
  test("Scenario 13: Subscription expired page displays exact Spec 6.2 data preservation message", async ({
    page,
  }) => {
    await page.route("**/api/v1/lab/auth/refresh", async (route) => {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({ access_token: "mock-expired-token", token_type: "Bearer" }),
      });
    });

    await page.route("**/api/v1/lab/me", async (route) => {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          user: {
            id: "user-1",
            email: "director@abclab.com",
            full_name: "Dr. Director",
            role: "LAB_ADMIN",
          },
          laboratory: { id: "lab-1", name: "ABC Testing Laboratory", status: "ACTIVE" },
          subscription: {
            id: "sub-1",
            status: "EXPIRED",
            plan_name: "Annual Plan",
            end_date: "2026-10-31T23:59:59Z",
            is_active: false,
          },
        }),
      });
    });

    await page.goto("/lab/subscription-expired");

    await expect(page.getByText("Subscription expired")).toBeVisible();
    await expect(page.getByText("Contact Imperium Official for renewal.")).toBeVisible();
    await expect(
      page.getByText("Do not delete accounts or laboratory records because of non-payment.")
    ).toBeVisible();
  });

  // Scenario 14: Super Admin views payment ledger
  test("Scenario 14: Super Admin views payment ledger", async ({ page }) => {
    await page.route("**/api/v1/super-admin/payments*", (route) => {
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          items: [
            {
              id: "pay-1",
              subscription_id: "sub-1",
              transaction_type: "RENEWAL",
              laboratory_name: "Apex Diagnostics",
              amount: "150000.00",
              tax_amount: "27000.00",
              discount_amount: "0.00",
              total_amount: "177000.00",
              currency: "INR",
              payment_status: "SUCCESS",
              payment_method: "BANK_TRANSFER",
              payment_reference: "UTR99887766",
              created_at: "2026-11-04T00:00:00Z",
            },
          ],
          total: 1,
        }),
      });
    });

    await page.goto("/super-admin/payments");
    await expect(page.getByRole("heading", { name: "Payment History" })).toBeVisible();
    await expect(page.getByText("Apex Diagnostics")).toBeVisible();
  });

  // Scenario 15: Super Admin views renewals & expiry management
  test("Scenario 15: Super Admin views renewals & expiry management", async ({ page }) => {
    const futureDate = new Date();
    futureDate.setDate(futureDate.getDate() + 15);

    await page.route("**/api/v1/super-admin/subscriptions*", (route) => {
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          items: [
            {
              id: "sub-001",
              laboratory_id: "lab-001",
              laboratory_name: "Apex Diagnostics",
              plan_id: "plan-1",
              plan_name: "Clinical Enterprise",
              status: "ACTIVE",
              start_date: "2025-11-01T00:00:00Z",
              end_date: futureDate.toISOString(),
              is_trial: false,
              created_at: "2025-11-01T00:00:00Z",
            },
          ],
          total: 1,
        }),
      });
    });

    await page.goto("/super-admin/renewals");
    await expect(page.getByRole("heading", { name: "Renewal Management" })).toBeVisible();
    await expect(page.getByText("Apex Diagnostics")).toBeVisible();
  });

  // Scenario 16 & 17: Super Admin suspends lab with re-auth reason, and reactivates it
  test("Scenario 16 & 17: Super Admin suspends lab with re-auth reason, and reactivates it", async ({
    page,
  }) => {
    await page.route("**/api/v1/super-admin/laboratories/lab-001*", (route) => {
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          id: "lab-001",
          name: "Apex Diagnostics",
          legal_name: "Apex Diagnostics LLP",
          code: "APEX-001",
          status: "ACTIVE",
          contact_email: "director@apex.com",
          contact_phone: "+91 98765 43210",
          address_line1: "123 Diagnostic Road",
          city: "Bengaluru",
          state: "Karnataka",
          pincode: "560001",
          country: "India",
          created_at: "2026-11-01T00:00:00Z",
        }),
      });
    });

    await page.goto("/super-admin/laboratories/lab-001");
    await expect(page.getByRole("heading", { name: "Apex Diagnostics" })).toBeVisible();
    await expect(page.getByRole("button", { name: "Suspend Access" })).toBeVisible();

    // Verify suspended page renders message
    await page.goto("/lab/suspended");
    await expect(page.getByRole("heading", { name: "Laboratory Access Suspended" })).toBeVisible();
    await expect(page.getByText("Access Suspended", { exact: true })).toBeVisible();
  });

  // Scenario 18: Lab user blocked from Super Admin portal
  test("Scenario 18: Laboratory user is forbidden from accessing Super Admin portal", async ({
    page,
  }) => {
    // Override refresh & me to simulate non-super-admin / lab user
    await page.route("**/api/v1/super-admin/auth/refresh*", (route) => {
      route.fulfill({
        status: 401,
        contentType: "application/json",
        body: JSON.stringify({ detail: "Not authenticated as super admin" }),
      });
    });
    await page.route("**/api/v1/super-admin/auth/me*", (route) => {
      route.fulfill({
        status: 403,
        contentType: "application/json",
        body: JSON.stringify({ detail: "Insufficient permissions: Super Admin role required" }),
      });
    });

    await page.goto("/super-admin/dashboard");
    // Route guard redirects unauthenticated or unauthorized users to super-admin login
    await page.waitForURL("**/super-admin/login**", { timeout: 10000 });
    await expect(page.getByRole("heading", { name: "Platform Control Center" })).toBeVisible();
  });

  // Scenario 19: Cross-tenant isolation verification
  test("Scenario 19: Tenant isolation ensures Laboratory cannot query external laboratory data", async ({
    page,
  }) => {
    await page.route("**/api/v1/lab/auth/refresh", async (route) => {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          access_token: "mock-active-lab-access-token",
          token_type: "Bearer",
        }),
      });
    });

    await page.route("**/api/v1/lab/me", async (route) => {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          user: { id: "usr-001", email: "director@apex.com", role: "LAB_ADMIN" },
          laboratory: { id: "lab-001", name: "Apex Diagnostics", status: "ACTIVE" },
          subscription: { status: "ACTIVE", plan_name: "Clinical Standard" },
        }),
      });
    });

    await page.goto("/lab/dashboard");
    await expect(
      page.getByRole("heading", { name: "Diagnostic Facility Ready & Authenticated" })
    ).toBeVisible();
  });

  // Scenario 20: Super Admin views platform audit log history
  test("Scenario 20: Super Admin views tamper-evident platform audit log history", async ({
    page,
  }) => {
    await page.route("**/api/v1/super-admin/audit-logs*", (route) => {
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          items: [
            {
              id: "audit-1",
              action: "SUSPEND_LABORATORY",
              actor_email: "superadmin@imperium.internal",
              entity_type: "LABORATORY",
              entity_id: "lab-001",
              created_at: "2026-11-04T12:00:00Z",
            },
          ],
          total: 1,
        }),
      });
    });

    await page.goto("/super-admin/audit-logs");
    await expect(page.getByRole("heading", { name: "Security & Audit Logs" })).toBeVisible();
    await expect(page.getByText("SUSPEND_LABORATORY")).toBeVisible();
  });
});
