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

  test("dev demo route renders form and validates fields with Zod", async ({ page }) => {
    await page.goto("/dev-demo");

    // Verify form header
    await expect(page.getByText("Developer Verification Form")).toBeVisible();

    // Verify submit button is initially disabled (invalid state)
    const submitBtn = page.getByRole("button", { name: /submit form/i });
    await expect(submitBtn).toBeDisabled();

    // Fill valid data
    await page.fill("#fullName", "Dr. Jane Specialist");
    await page.fill("#email", "jane.specialist@pathology.org");
    await page.selectOption("#role", "pathologist");

    // Button should now be enabled
    await expect(submitBtn).toBeEnabled();

    // Submit form and verify success message
    await submitBtn.click();
    await expect(page.getByText("Mutation Executed Successfully")).toBeVisible({ timeout: 5000 });
    await expect(page.getByText("Dr. Jane Specialist")).toBeVisible();
  });
});
