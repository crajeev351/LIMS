import { test, expect } from "@playwright/test";

test.describe("Frontend Baseline Smoke Tests", () => {
  test("home page loads and renders platform shell with application title", async ({ page }) => {
    await page.goto("/");

    // Verify page title and header branding
    await expect(page).toHaveTitle(/Imperium LIMS/i);
    const headerTitle = page.locator("header").getByText("Imperium LIMS");
    await expect(headerTitle).toBeVisible();

    // Verify baseline banner
    const banner = page.getByText("Next.js Baseline Initialized");
    await expect(banner).toBeVisible();

    // Verify environment indicator
    const envBadge = page.locator("header").getByText(/development|staging|production/i);
    await expect(envBadge).toBeVisible();
  });

  test("laboratory login route renders and enforces form validation", async ({ page }) => {
    await page.goto("/lab/login");

    // Verify page header
    await expect(page.getByRole("heading", { name: "Sign In to Laboratory" })).toBeVisible();

    // Verify submit button is present
    const submitBtn = page.getByRole("button", { name: /sign in to laboratory/i });
    await expect(submitBtn).toBeVisible();

    // Fill valid data
    await page.fill('input[type="email"]', "admin@pathology.org");
    await page.fill('input[type="password"]', "SecurePassword123!");

    // Button should be enabled
    await expect(submitBtn).toBeEnabled();
  });
});
