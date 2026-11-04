import { test, expect } from "@playwright/test";

test.describe("Portal Route Guards & Access Separation", () => {
  test.describe("1. Unauthenticated Route Guards", () => {
    test("unauthenticated access to /super-admin/dashboard redirects to /super-admin/login", async ({
      page,
    }) => {
      await page.goto("/super-admin/dashboard");
      await page.waitForURL("**/super-admin/login**", { timeout: 10000 });
      await expect(page.getByText("Super Admin Portal")).toBeVisible();
      await expect(page.getByRole("heading", { name: "Platform Control Center" })).toBeVisible();
      await expect(page.getByLabel("Corporate Email")).toBeVisible();
      await expect(page.getByLabel("Password")).toBeVisible();
      await expect(page.getByRole("button", { name: "Sign In to Portal" })).toBeVisible();
    });

    test("unauthenticated access to /lab/dashboard redirects to /lab/login", async ({ page }) => {
      await page.goto("/lab/dashboard");
      await page.waitForURL("**/lab/login**", { timeout: 10000 });
      await expect(page.getByText("Laboratory Portal")).toBeVisible();
      await expect(page.getByRole("heading", { name: "Sign In to Laboratory" })).toBeVisible();
      await expect(page.getByLabel(/Registered Administrator/i)).toBeVisible();
      await expect(page.getByLabel("Password")).toBeVisible();
      await expect(page.getByRole("button", { name: "Sign In to Laboratory" })).toBeVisible();
    });
  });

  test.describe("2. Gateway Navigation", () => {
    test("gateway landing page provides links to both isolated portals", async ({ page }) => {
      await page.goto("/");
      await expect(page.getByRole("heading", { level: 1, name: "Imperium LIMS" })).toBeVisible();
      await expect(
        page.getByText(/Enterprise Multi-Tenant Laboratory Information Management System/i)
      ).toBeVisible();

      // Super Admin link
      const superAdminLink = page.getByRole("link", { name: /Open Super Admin Workspace/i });
      await expect(superAdminLink).toBeVisible();
      await expect(superAdminLink).toHaveAttribute("href", "/super-admin/dashboard");

      // Lab Portal link
      const labLink = page.getByRole("link", { name: /Open Laboratory Workspace/i });
      await expect(labLink).toBeVisible();
      await expect(labLink).toHaveAttribute("href", "/lab/dashboard");
    });
  });

  test.describe("3. Cross-Portal Guard Rejection & API Boundary", () => {
    test("lab user token is rejected by super-admin routes", async ({ page }) => {
      // Mock refresh failure or cross-tenant rejection for super-admin
      await page.route("**/api/v1/super-admin/auth/refresh", (route) => {
        route.fulfill({
          status: 401,
          contentType: "application/json",
          body: JSON.stringify({ detail: "Not authenticated as super admin" }),
        });
      });
      await page.route("**/api/v1/super-admin/auth/me", (route) => {
        route.fulfill({
          status: 403,
          contentType: "application/json",
          body: JSON.stringify({ detail: "Insufficient permissions: Super Admin role required" }),
        });
      });

      // Attempt to access super-admin dashboard
      await page.goto("/super-admin/dashboard");

      // Guard should redirect to super-admin login
      await page.waitForURL("**/super-admin/login**", { timeout: 10000 });
      await expect(page.getByRole("heading", { name: "Platform Control Center" })).toBeVisible();
    });

    test("super-admin user token is rejected by lab routes", async ({ page }) => {
      // Mock refresh failure or tenant rejection for lab
      await page.route("**/api/v1/lab/auth/refresh", (route) => {
        route.fulfill({
          status: 401,
          contentType: "application/json",
          body: JSON.stringify({ detail: "Not authenticated as lab member" }),
        });
      });
      await page.route("**/api/v1/lab/me", (route) => {
        route.fulfill({
          status: 403,
          contentType: "application/json",
          body: JSON.stringify({ detail: "Access denied: Not a tenant laboratory member" }),
        });
      });

      // Attempt to access lab dashboard
      await page.goto("/lab/dashboard");

      // Guard should redirect to lab login
      await page.waitForURL("**/lab/login**", { timeout: 10000 });
      await expect(page.getByRole("heading", { name: "Sign In to Laboratory" })).toBeVisible();
    });
  });

  test.describe("4. Gatekeeper Full-Page Interceptions", () => {
    test("displays full-page Subscription Expired warning when subscription is expired", async ({
      page,
    }) => {
      // Provide valid refresh token returning active session
      await page.route("**/api/v1/lab/auth/refresh", (route) => {
        route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({ access_token: "mock-lab-token", token_type: "bearer" }),
        });
      });

      // Mock lab profile returning an expired subscription
      await page.route("**/api/v1/lab/me", (route) => {
        route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            user: {
              id: "usr_123",
              email: "director@metropathology.com",
              full_name: "Dr. Alice Director",
              role: "admin",
            },
            laboratory: {
              id: "lab_123",
              name: "Metro Pathology Diagnostic Center",
              code: "MPDC-01",
              status: "ACTIVE",
            },
            subscription: {
              is_active: false,
              status: "EXPIRED",
              plan_name: "Enterprise Gold",
              end_date: "2026-10-31T23:59:59Z",
            },
          }),
        });
      });

      await page.goto("/lab/dashboard");

      // Should display the Subscription Expired gatekeeper page
      await expect(page.getByText("Subscription Expired")).toBeVisible({ timeout: 10000 });
      await expect(page.getByRole("heading", { name: "Operational Access Paused" })).toBeVisible();
      await expect(page.getByText("Metro Pathology Diagnostic Center")).toBeVisible();
      await expect(page.getByText("Enterprise Gold")).toBeVisible();
      await expect(page.getByRole("button", { name: "Log Out" })).toBeVisible();
    });

    test("displays full-page Laboratory Suspended notice when laboratory is suspended", async ({
      page,
    }) => {
      // Provide valid refresh token returning active session
      await page.route("**/api/v1/lab/auth/refresh", (route) => {
        route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({ access_token: "mock-lab-token", token_type: "bearer" }),
        });
      });

      // Mock lab profile returning a suspended laboratory
      await page.route("**/api/v1/lab/me", (route) => {
        route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            user: {
              id: "usr_123",
              email: "director@metropathology.com",
              full_name: "Dr. Alice Director",
              role: "admin",
            },
            laboratory: {
              id: "lab_123",
              name: "Metro Pathology Diagnostic Center",
              code: "MPDC-01",
              status: "SUSPENDED",
            },
            subscription: {
              is_active: true,
              status: "ACTIVE",
              plan_name: "Enterprise Gold",
            },
          }),
        });
      });

      await page.goto("/lab/dashboard");

      // Should display the Laboratory Suspended gatekeeper page
      await expect(page.getByText("Access Suspended")).toBeVisible({ timeout: 10000 });
      await expect(
        page.getByRole("heading", { name: "Laboratory Temporarily Gated" })
      ).toBeVisible();
      await expect(page.getByText("Metro Pathology Diagnostic Center")).toBeVisible();
      await expect(page.getByText(/has been administratively suspended/i)).toBeVisible();
      await expect(page.getByRole("button", { name: "Log Out of Session" })).toBeVisible();
    });
  });

  test.describe("5. Authorized Portal Shell Renders", () => {
    test("authorized Super Admin sees dashboard shell and metrics", async ({ page }) => {
      await page.route("**/api/v1/super-admin/auth/refresh", (route) => {
        route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({ access_token: "mock-admin-token", token_type: "bearer" }),
        });
      });

      await page.route("**/api/v1/super-admin/auth/me", (route) => {
        route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            id: "adm_001",
            email: "superadmin@imperiumlims.internal",
            full_name: "Platform Administrator",
            role: "super_admin",
            permissions: ["*"],
          }),
        });
      });

      await page.route("**/api/v1/super-admin/dashboard", (route) => {
        route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            stats: {
              total_laboratories: 42,
              active_licenses: 38,
              expiring_soon_count: 5,
              pending_payments_count: 3,
              total_outstanding_amount: "157500.00",
            },
            recent_activity: [
              {
                id: "act_1",
                timestamp: "2026-11-04T10:00:00Z",
                actor: "Super Admin",
                action: "SUBSCRIPTION_RENEWED",
                laboratory_name: "Apex Lab",
                status: "SUCCESS",
              },
            ],
            cached_at: "2026-11-04T10:00:00Z",
          }),
        });
      });

      await page.goto("/super-admin/dashboard");

      // Verify dashboard renders
      await expect(
        page.getByRole("heading", { name: /Platform Operational Overview/i })
      ).toBeVisible({
        timeout: 10000,
      });
      await expect(page.getByText("Total Laboratories")).toBeVisible();
      await expect(page.getByText("Active Licenses")).toBeVisible();
      await expect(page.getByText("Expiring Soon")).toBeVisible();
      await expect(page.getByText("Payments Pending")).toBeVisible();
    });

    test("authorized Lab Director sees lab portal shell", async ({ page }) => {
      await page.route("**/api/v1/lab/auth/refresh", (route) => {
        route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({ access_token: "mock-lab-token", token_type: "bearer" }),
        });
      });

      await page.route("**/api/v1/lab/me", (route) => {
        route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            user: {
              id: "usr_456",
              email: "director@apexhealth.com",
              full_name: "Dr. Robert Smith",
              role: "admin",
            },
            laboratory: {
              id: "lab_456",
              name: "Apex Health Diagnostics",
              code: "AHD-001",
              status: "ACTIVE",
            },
            subscription: {
              is_active: true,
              status: "ACTIVE",
              plan_name: "Clinical Professional",
              end_date: "2027-11-04T00:00:00Z",
            },
          }),
        });
      });

      await page.goto("/lab/dashboard");

      // Verify lab dashboard renders
      await expect(page.getByText("Apex Health Diagnostics")).toBeVisible({
        timeout: 10000,
      });
      await expect(page.getByText("Active Subscription")).toBeVisible();
      await expect(page.getByText("Facility Unit")).toBeVisible();
    });
  });
});
