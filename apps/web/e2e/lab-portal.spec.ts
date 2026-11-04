import { test, expect } from "@playwright/test";

test.describe("Laboratory Portal UI & Activation Workflows (Level L1.13)", () => {
  // ---------------------------------------------------------------------------
  // 1. Full Activation Journey: Validate Key -> OTP -> Set Password -> Dashboard
  // ---------------------------------------------------------------------------
  test("1. Full Activation Journey: Super Admin issued key to Dashboard placeholder", async ({
    page,
  }) => {
    let capturedValidatePayload: any = null;
    let capturedVerifyOtpPayload: any = null;
    let capturedCompletePayload: any = null;

    // Mock Step 1: Validate license credentials
    await page.route("**/api/v1/lab/activation/validate", async (route) => {
      capturedValidatePayload = JSON.parse(route.request().postData() || "{}");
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

    // Mock Step 2: Send OTP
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

    // Mock Step 3: Verify OTP
    await page.route("**/api/v1/lab/activation/verify-otp", async (route) => {
      capturedVerifyOtpPayload = JSON.parse(route.request().postData() || "{}");
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          verified: true,
          message: "Email ownership verified successfully.",
        }),
      });
    });

    // Mock Step 4: Complete Activation
    await page.route("**/api/v1/lab/activation/complete", async (route) => {
      capturedCompletePayload = JSON.parse(route.request().postData() || "{}");
      await route.fulfill({
        status: 201,
        contentType: "application/json",
        body: JSON.stringify({
          message: "Laboratory activation completed successfully.",
          laboratory_id: "lab-uuid-9999",
          lab_user_id: "user-uuid-1111",
          redirect_url: "/lab/login",
        }),
      });
    });

    // Mock Normal Login
    await page.route("**/api/v1/lab/auth/login", async (route) => {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          access_token: "mock-active-lab-access-token",
          refresh_token: "mock-active-lab-refresh-token",
          token_type: "Bearer",
          expires_in: 900,
          laboratory_status: "ACTIVE",
          subscription_status: "ACTIVE",
          is_active: true,
          mfa_required: false,
          user: {
            id: "user-uuid-1111",
            email: "director@apexgenomics.in",
            full_name: "Dr. Apex Director",
            role: "LAB_ADMIN",
            tenant_id: "tenant-apex-1234",
            laboratory_id: "lab-uuid-9999",
            is_initial_admin: true,
          },
        }),
      });
    });

    // Mock Lab Me Profile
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
            tenant_id: "tenant-apex-1234",
            laboratory_id: "lab-uuid-9999",
          },
          laboratory: {
            id: "lab-uuid-9999",
            name: "Apex Genomics Diagnostics",
            status: "ACTIVE",
            official_email: "director@apexgenomics.in",
          },
          tenant: {
            id: "tenant-apex-1234",
            slug: "apex-genomics",
          },
          subscription: {
            id: "sub-apex-111",
            status: "ACTIVE",
            plan_name: "Clinical Standard",
            start_date: "2026-11-01T00:00:00Z",
            end_date: "2027-11-01T00:00:00Z",
            is_active: true,
          },
        }),
      });
    });

    // Navigate to /lab/activate
    await page.goto("/lab/activate");
    await expect(page.getByRole("heading", { name: "Activate Your Laboratory" })).toBeVisible();

    // Step 1: Input registered email and 16-digit license key
    await page.fill("#registered_admin_email", "director@apexgenomics.in");
    await page.fill('input[name="license_activation_key_no_autocomplete"]', "4829173620584197");

    // Click Validate & Proceed
    await page.getByRole("button", { name: "Validate & Proceed" }).click();

    // Verify Step 1 API call
    expect(capturedValidatePayload.email).toBe("director@apexgenomics.in");
    expect(capturedValidatePayload.license_key).toBe("4829173620584197");

    // Verify Step 2 UI is displayed
    await expect(page.getByText("2. Email OTP")).toBeVisible();
    await expect(page.getByText("Apex Genomics Diagnostics")).toBeVisible();
    await expect(page.getByText("d***r@apexgenomics.in")).toBeVisible();

    // Input 6-digit OTP code
    await page.fill("#activation_otp_code", "456789");
    await page.getByRole("button", { name: "Verify & Continue" }).click();

    // Verify Step 2 API call
    expect(capturedVerifyOtpPayload.activation_token).toBe("mock-activation-token-xyz-123");
    expect(capturedVerifyOtpPayload.otp_code).toBe("456789");

    // Verify Step 3 UI is displayed
    await expect(page.getByText("3. Set Password")).toBeVisible();
    await expect(page.getByRole("heading", { name: "Activate Your Laboratory" })).toBeVisible();

    // Fill strong password and confirmation
    await page.fill("#new_admin_password", "Super!StrongPassw0rd2026#");
    await page.fill("#confirm_admin_password", "Super!StrongPassw0rd2026#");

    // Password strength meter should show "Very Strong" and "Passwords match"
    await expect(page.getByText("Very Strong")).toBeVisible();
    await expect(page.getByText("Passwords match")).toBeVisible();

    // Click Complete Activation & Launch
    await page.getByRole("button", { name: "Complete Activation & Launch" }).click();

    // Verify Step 3 API call
    expect(capturedCompletePayload.activation_token).toBe("mock-activation-token-xyz-123");
    expect(capturedCompletePayload.password).toBe("Super!StrongPassw0rd2026#");

    // Verify Step 4 Success screen
    await expect(page.getByText("Activation Complete").first()).toBeVisible();
    await expect(page.getByText("Apex Genomics Diagnostics")).toBeVisible();

    // Click Proceed to Laboratory Login
    await page.getByRole("button", { name: "Proceed to Laboratory Login" }).click();
    await page.waitForURL("**/lab/login**");

    // Perform Login
    await page.fill('input[type="email"]', "director@apexgenomics.in");
    await page.fill('input[type="password"]', "Super!StrongPassw0rd2026#");
    await page.getByRole("button", { name: "Sign In to Laboratory" }).click();

    // Land on /lab/dashboard placeholder
    await page.waitForURL("**/lab/dashboard**");
    await expect(page.getByText("Activation complete", { exact: true })).toBeVisible();
    await expect(
      page.getByRole("heading", { name: "Diagnostic Facility Ready & Authenticated" })
    ).toBeVisible();
    await expect(page.getByText("Apex Genomics Diagnostics")).toBeVisible();
    await expect(page.getByText("Clinical Standard")).toBeVisible();
    await expect(page.getByRole("button", { name: "Sign Out" })).toBeVisible();
  });

  // ---------------------------------------------------------------------------
  // 2. Generic Error Anti-Enumeration on Wrong Key or Email
  // ---------------------------------------------------------------------------
  test("2. Generic Error Anti-Enumeration: never reveals whether key or email was invalid", async ({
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
    await page.fill("#registered_admin_email", "unknown@laboratory.com");
    await page.fill('input[name="license_activation_key_no_autocomplete"]', "9999888877776666");

    await page.getByRole("button", { name: "Validate & Proceed" }).click();

    // Generic error alert displayed (first matches banner or toast)
    await expect(
      page
        .getByText("Invalid activation credentials or license is ineligible for redemption.")
        .first()
    ).toBeVisible();
  });

  // ---------------------------------------------------------------------------
  // 3. Reused Key Rejection
  // ---------------------------------------------------------------------------
  test("3. Reused License Key is permanently rejected with generic failure message", async ({
    page,
  }) => {
    await page.route("**/api/v1/lab/activation/validate", async (route) => {
      await route.fulfill({
        status: 400,
        contentType: "application/json",
        body: JSON.stringify({
          code: "LICENSE_ALREADY_REDEEMED",
          message: "Invalid activation credentials or license is ineligible for redemption.",
        }),
      });
    });

    await page.goto("/lab/activate");
    await page.fill("#registered_admin_email", "already.activated@diagnosticlab.com");
    await page.fill('input[name="license_activation_key_no_autocomplete"]', "1111222233334444");

    await page.getByRole("button", { name: "Validate & Proceed" }).click();

    await expect(
      page
        .getByText("Invalid activation credentials or license is ineligible for redemption.")
        .first()
    ).toBeVisible();
  });

  // ---------------------------------------------------------------------------
  // 4. Password Strength Meter Validation Rules
  // ---------------------------------------------------------------------------
  test("4. Password Strength Meter enforces all 5 platform complexity rules", async ({ page }) => {
    await page.route("**/api/v1/lab/activation/validate", async (route) => {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          activation_token: "token-pwd-test",
          laboratory_name: "Test Lab",
          registered_email: "test@lab.com",
          expires_in_seconds: 900,
        }),
      });
    });

    await page.route("**/api/v1/lab/activation/send-otp", async (route) => {
      await route.fulfill({ status: 200, contentType: "application/json", body: "{}" });
    });

    await page.route("**/api/v1/lab/activation/verify-otp", async (route) => {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({ verified: true }),
      });
    });

    await page.goto("/lab/activate");
    await page.fill("#registered_admin_email", "test@lab.com");
    await page.fill('input[name="license_activation_key_no_autocomplete"]', "1234567890123456");
    await page.getByRole("button", { name: "Validate & Proceed" }).click();

    await page.fill("#activation_otp_code", "123456");
    await page.getByRole("button", { name: "Verify & Continue" }).click();

    // Test weak password (only lowercase, too short)
    await page.fill("#new_admin_password", "weakpass");
    await page.fill("#confirm_admin_password", "weakpass");

    // Submit button should be disabled
    const completeBtn = page.getByRole("button", { name: "Complete Activation & Launch" });
    await expect(completeBtn).toBeDisabled();

    // Now fill compliant password
    await page.fill("#new_admin_password", "Valid!StrongPass2026#");
    await page.fill("#confirm_admin_password", "Valid!StrongPass2026#");

    await expect(page.getByText("Very Strong")).toBeVisible();
    await expect(completeBtn).toBeEnabled();
  });

  // ---------------------------------------------------------------------------
  // 5. Subscription Expired Screen Spec Section 6.2 Verbatim Match
  // ---------------------------------------------------------------------------
  test("5. Subscription Expired page displays exact Spec Section 6.2 content verbatim", async ({
    page,
  }) => {
    // Provide active mock token but expired subscription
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
          laboratory: {
            id: "lab-1",
            name: "ABC Testing Laboratory",
            status: "ACTIVE",
          },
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

    // Directly visit /lab/subscription-expired
    await page.goto("/lab/subscription-expired");

    // Spec Section 6.2 required text verbatim:
    await expect(page.getByText("Subscription expired")).toBeVisible();
    await expect(page.getByText("Your laboratory subscription has expired.")).toBeVisible();
    await expect(
      page.getByText(
        "Your laboratory account is temporarily suspended. Please contact Imperium Official to complete your renewal and restore access."
      )
    ).toBeVisible();
    await expect(page.getByText("Your laboratory data remains securely preserved.")).toBeVisible();
    await expect(page.getByText("ABC Testing Laboratory")).toBeVisible();
    await expect(page.getByText("Expired", { exact: true })).toBeVisible();
    await expect(page.getByText("Contact Imperium Official for renewal.")).toBeVisible();
    await expect(
      page.getByText("Do not delete accounts or laboratory records because of non-payment.")
    ).toBeVisible();
  });

  // ---------------------------------------------------------------------------
  // 6. Suspended Laboratory Standalone Notice
  // ---------------------------------------------------------------------------
  test("6. Suspended Laboratory page displays administrative suspension notice", async ({
    page,
  }) => {
    await page.goto("/lab/suspended");

    await expect(page.getByText("Access Suspended", { exact: true })).toBeVisible();
    await expect(page.getByRole("heading", { name: "Laboratory Access Suspended" })).toBeVisible();
    await expect(
      page.getByText(
        "This laboratory facility has been temporarily suspended by Imperium Official administration."
      )
    ).toBeVisible();
    await expect(
      page.getByText("Your diagnostic records and audit history remain safely preserved.")
    ).toBeVisible();
    await expect(page.getByText("Contact Support for Compliance Review")).toBeVisible();
  });

  // ---------------------------------------------------------------------------
  // 7. Forgot Password & Account Recovery Journey
  // ---------------------------------------------------------------------------
  test("7. Forgot Password & Account Recovery Flow", async ({ page }) => {
    let capturedForgotPayload: any = null;
    let capturedResetPayload: any = null;

    await page.route("**/api/v1/lab/auth/forgot-password", async (route) => {
      capturedForgotPayload = JSON.parse(route.request().postData() || "{}");
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          message: "If the email is registered, password reset instructions have been sent.",
        }),
      });
    });

    await page.route("**/api/v1/lab/auth/reset-password", async (route) => {
      capturedResetPayload = JSON.parse(route.request().postData() || "{}");
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          message: "Password reset successfully. You may now log in with your new password.",
        }),
      });
    });

    await page.goto("/lab/login");
    await page.getByRole("link", { name: "Forgot Password?" }).click();

    await page.waitForURL("**/lab/forgot-password**");
    await expect(page.getByRole("heading", { name: "Reset Password" })).toBeVisible();

    // Submit registered email
    await page.fill("#reset_account_email", "recovery@pathologylab.com");
    await page.getByRole("button", { name: "Send Verification Code" }).click();

    expect(capturedForgotPayload.email).toBe("recovery@pathologylab.com");

    // Step 2: Input reset OTP and new password
    await expect(page.getByText("recovery@pathologylab.com")).toBeVisible();
    await page.fill("#activation_otp_code", "789123");
    await page.fill("#new_reset_password", "BrandNew!Passw0rd2026#");
    await page.fill("#confirm_reset_password", "BrandNew!Passw0rd2026#");

    await page.getByRole("button", { name: "Update Password" }).click();

    expect(capturedResetPayload.email).toBe("recovery@pathologylab.com");
    expect(capturedResetPayload.otp_code).toBe("789123");
    expect(capturedResetPayload.new_password).toBe("BrandNew!Passw0rd2026#");

    // Success confirmation screen
    await expect(page.getByRole("heading", { name: "Password Updated" })).toBeVisible();
    await page.getByRole("button", { name: "Proceed to Sign In" }).click();
    await page.waitForURL("**/lab/login**");
  });
});
