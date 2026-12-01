/**
 * Centralized typed API client for Imperium LIMS.
 *
 * Security & Architecture:
 * - Strictly in-memory token transport (NO tokens in localStorage to prevent XSS).
 * - Standardized error envelope parsing matching FastAPI backend.
 * - Automatic X-Request-ID propagation across network boundaries.
 * - Configurable 401 Unauthorized lifecycle hook for automated re-auth/redirection.
 * - Fully typed API methods for Super Admin and Lab operations.
 */

import type {
  ApiErrorEnvelope,
  LabLoginResponse,
  LabMeResponse,
  PlatformAdminUser,
  SuperAdminDashboardStats,
  SuperAdminLoginResponse,
} from "@lims/shared-types";

export * from "@lims/shared-types";

export interface ApiClientConfig {
  baseUrl: string;
  defaultHeaders?: Record<string, string>;
  timeoutMs?: number;
  onUnauthorized?: () => void | Promise<void>;
  getAccessToken?: () => string | null | Promise<string | null>;
}

export interface RequestOptions extends Omit<RequestInit, "body"> {
  params?: Record<string, string | number | boolean | undefined>;
  headers?: Record<string, string>;
  timeoutMs?: number;
}

export class ApiClientError extends Error {
  public readonly status: number;
  public readonly code: string;
  public readonly details?: unknown;
  public readonly requestId?: string;
  public readonly envelope?: ApiErrorEnvelope;

  constructor(
    status: number,
    code: string,
    message: string,
    details?: unknown,
    requestId?: string,
    envelope?: ApiErrorEnvelope
  ) {
    super(message);
    this.name = "ApiClientError";
    this.status = status;
    this.code = code;
    this.details = details;
    this.requestId = requestId;
    this.envelope = envelope;
    Object.setPrototypeOf(this, ApiClientError.prototype);
  }
}

export class ApiClient {
  private inMemoryAccessToken: string | null = null;
  private readonly config: ApiClientConfig;

  constructor(config: ApiClientConfig) {
    let cleanBaseUrl = (config.baseUrl || "http://127.0.0.1:8001").replace(/\/+$/, "");
    // On Windows/browsers, normalize localhost to 127.0.0.1 to avoid IPv6 [::1] connection drops
    cleanBaseUrl = cleanBaseUrl.replace("://localhost:", "://127.0.0.1:");
    this.config = {
      timeoutMs: 30000,
      ...config,
      baseUrl: cleanBaseUrl,
    };
  }

  /**
   * Sets in-memory access token. Never persists to localStorage or sessionStorage.
   */
  public setAccessToken(token: string | null): void {
    this.inMemoryAccessToken = token;
  }

  /**
   * Returns current in-memory access token.
   */
  public getAccessToken(): string | null {
    return this.inMemoryAccessToken;
  }

  /**
   * Executes a typed HTTP request.
   */
  public async request<T = unknown>(
    path: string,
    options: RequestOptions & { body?: unknown } = {}
  ): Promise<T> {
    const url = this.buildUrl(path, options.params);
    const headers = await this.buildHeaders(options.headers, path);

    // X-Request-ID propagation
    if (!headers.has("X-Request-ID")) {
      const requestId =
        typeof crypto !== "undefined" && crypto.randomUUID
          ? crypto.randomUUID()
          : `req_${Date.now()}_${Math.random().toString(36).substring(2, 9)}`;
      headers.set("X-Request-ID", requestId);
    }

    const controller = new AbortController();
    const timeout = setTimeout(
      () => controller.abort(),
      options.timeoutMs ?? this.config.timeoutMs
    );

    let bodyData: BodyInit | undefined;
    if (options.body !== undefined) {
      if (
        typeof options.body === "string" ||
        options.body instanceof FormData ||
        options.body instanceof Blob ||
        options.body instanceof URLSearchParams
      ) {
        bodyData = options.body;
      } else {
        headers.set("Content-Type", "application/json");
        bodyData = JSON.stringify(options.body);
      }
    }

    try {
      const response = await fetch(url.toString(), {
        ...options,
        headers,
        body: bodyData,
        signal: controller.signal,
        credentials: options.credentials ?? "include", // Essential for HttpOnly refresh cookies
      });

      if (!response.ok) {
        // Transparent single-attempt silent token refresh on 401 (skipping public auth routes)
        if (
          response.status === 401 &&
          !this.isPublicAuthPath(path) &&
          !path.includes("/auth/logout")
        ) {
          const refreshed = await this.attemptSilentRefresh(path);
          if (refreshed) {
            const retryHeaders = await this.buildHeaders(options.headers, path);
            const retryResponse = await fetch(url.toString(), {
              ...options,
              headers: retryHeaders,
              body: bodyData,
              signal: controller.signal,
              credentials: options.credentials ?? "include",
            });
            if (retryResponse.ok) {
              if (retryResponse.status === 204) {
                return undefined as unknown as T;
              }
              const contentType = retryResponse.headers.get("content-type");
              if (contentType && contentType.includes("application/json")) {
                return (await retryResponse.json()) as T;
              }
              return (await retryResponse.text()) as unknown as T;
            }
          }
        }
        await this.handleErrorResponse(response);
      }

      if (response.status === 204) {
        return undefined as unknown as T;
      }

      const contentType = response.headers.get("content-type");
      if (contentType && contentType.includes("application/json")) {
        return (await response.json()) as T;
      }

      return (await response.text()) as unknown as T;
    } catch (err: unknown) {
      if (err instanceof ApiClientError) {
        throw err;
      }
      const rawError = err as { name?: string; message?: string };
      if (rawError?.name === "AbortError") {
        throw new ApiClientError(408, "REQUEST_TIMEOUT", "Request timed out. Please try again.");
      }
      const rawMsg = String(rawError?.message || err || "");
      if (
        rawMsg.includes("Failed to fetch") ||
        rawMsg.includes("NetworkError") ||
        rawMsg.includes("ECONNREFUSED") ||
        rawMsg.includes("fetch failed")
      ) {
        // Dual-port fallback for local development (only if alternate port responds as Imperium LIMS)
        if (!options.headers?.["x-lims-port-retried"]) {
          let alternateBaseUrl: string | null = null;
          if (this.config.baseUrl.includes(":8001")) {
            alternateBaseUrl = this.config.baseUrl.replace(":8001", ":8000");
          } else if (this.config.baseUrl.includes(":8000")) {
            alternateBaseUrl = this.config.baseUrl.replace(":8000", ":8001");
          }

          if (alternateBaseUrl && (await this.isLimsBackendAlive(alternateBaseUrl))) {
            const prevBase = this.config.baseUrl;
            try {
              this.config.baseUrl = alternateBaseUrl;
              const res = await this.request<T>(path, {
                ...options,
                headers: {
                  ...(options.headers || {}),
                  "x-lims-port-retried": "true",
                },
              });
              return res;
            } catch {
              // Revert if alternate port call fails
              this.config.baseUrl = prevBase;
            }
          }
        }

        throw new ApiClientError(
          503,
          "BACKEND_OFFLINE",
          `Unable to reach Imperium LIMS API (${this.config.baseUrl}). Ensure the backend server is running and CORS allows this origin.`
        );
      }
      throw err;
    } finally {
      clearTimeout(timeout);
    }
  }

  public get<T = unknown>(path: string, options?: RequestOptions): Promise<T> {
    return this.request<T>(path, { ...options, method: "GET" });
  }

  public post<T = unknown>(path: string, data?: unknown, options?: RequestOptions): Promise<T> {
    return this.request<T>(path, { ...options, method: "POST", body: data });
  }

  public put<T = unknown>(path: string, data?: unknown, options?: RequestOptions): Promise<T> {
    return this.request<T>(path, { ...options, method: "PUT", body: data });
  }

  public patch<T = unknown>(path: string, data?: unknown, options?: RequestOptions): Promise<T> {
    return this.request<T>(path, { ...options, method: "PATCH", body: data });
  }

  public delete<T = unknown>(path: string, options?: RequestOptions): Promise<T> {
    return this.request<T>(path, { ...options, method: "DELETE" });
  }

  // -------------------------------------------------------------------------
  // Typed Domain Operations (Level L1.11)
  // -------------------------------------------------------------------------

  /**
   * Super Admin Dashboard aggregate indicators.
   */
  public async getSuperAdminDashboard(bypassCache = false): Promise<SuperAdminDashboardStats> {
    return this.get<SuperAdminDashboardStats>("/api/v1/super-admin/dashboard", {
      params: bypassCache ? { bypass_cache: true } : undefined,
    });
  }

  /**
   * Unified Portal Login (automatically detects Super Admin vs Laboratory).
   */
  public async unifiedLogin(payload: {
    email: string;
    password: string;
  }): Promise<import("@lims/shared-types").UnifiedLoginResponse> {
    return this.post<import("@lims/shared-types").UnifiedLoginResponse>(
      "/api/v1/auth/unified-login",
      payload
    );
  }

  /**
   * Complete Multi-Workspace Login Selection for users belonging to multiple labs.
   */
  public async unifiedSelectMembership(payload: {
    user_id: string;
    membership_id: string;
    selection_token: string;
  }): Promise<import("@lims/shared-types").UnifiedLoginResponse> {
    return this.post<import("@lims/shared-types").UnifiedLoginResponse>(
      "/api/v1/auth/select-membership",
      payload
    );
  }

  /**
   * Super Admin Login step 1.
   */
  public async superAdminLogin(payload: {
    email: string;
    password: string;
  }): Promise<SuperAdminLoginResponse> {
    return this.post<SuperAdminLoginResponse>("/api/v1/super-admin/auth/login", payload);
  }

  /**
   * Super Admin Login step 2 (MFA Verify).
   */
  public async superAdminVerifyMfa(payload: {
    mfa_token: string;
    code: string;
  }): Promise<SuperAdminLoginResponse> {
    return this.post<SuperAdminLoginResponse>("/api/v1/super-admin/auth/mfa/verify", payload);
  }

  /**
   * Super Admin Session Refresh.
   */
  public async superAdminRefreshToken(
    refreshToken?: string
  ): Promise<{ access_token: string; refresh_token?: string; token_type: string }> {
    return this.post<{ access_token: string; refresh_token?: string; token_type: string }>(
      "/api/v1/super-admin/auth/refresh",
      {
        refresh_token: refreshToken,
      }
    );
  }

  /**
   * Super Admin Logout.
   */
  public async superAdminLogout(): Promise<{ message: string }> {
    return this.post<{ message: string }>("/api/v1/super-admin/auth/logout");
  }

  /**
   * Super Admin Identity / Profile.
   */
  public async superAdminGetMe(): Promise<PlatformAdminUser> {
    return this.get<PlatformAdminUser>("/api/v1/super-admin/auth/me");
  }

  /**
   * Laboratory Login.
   */
  public async labLogin(payload: { email: string; password: string }): Promise<LabLoginResponse> {
    return this.post<LabLoginResponse>("/api/v1/lab/auth/login", payload);
  }

  /**
   * Laboratory Refresh Token.
   */
  public async labRefreshToken(
    refreshToken?: string
  ): Promise<{ access_token: string; refresh_token?: string; token_type: string }> {
    return this.post<{ access_token: string; refresh_token?: string; token_type: string }>(
      "/api/v1/lab/auth/refresh",
      {
        refresh_token: refreshToken,
      }
    );
  }

  /**
   * Laboratory Logout.
   */
  public async labLogout(): Promise<{ message: string }> {
    return this.post<{ message: string }>("/api/v1/lab/auth/logout");
  }

  /**
   * Laboratory Profile & Active Tenant Gate Verification.
   */
  public async labGetMe(): Promise<LabMeResponse> {
    return this.get<LabMeResponse>("/api/v1/lab/me");
  }

  // -------------------------------------------------------------------------
  // Laboratory Single-Use License Activation (Level L1.13)
  // -------------------------------------------------------------------------

  /**
   * Validate license key and registered email (Step 1 of activation).
   */
  public async validateActivationLicense(
    payload: import("@lims/shared-types").ValidateLicenseInput
  ): Promise<import("@lims/shared-types").ValidateLicenseResponse> {
    return this.post<import("@lims/shared-types").ValidateLicenseResponse>(
      "/api/v1/lab/activation/validate",
      payload
    );
  }

  /**
   * Dispatch OTP verification code to registered email (Step 2 of activation).
   */
  public async sendActivationOtp(
    payload: import("@lims/shared-types").SendOtpInput
  ): Promise<import("@lims/shared-types").SendOtpResponse> {
    return this.post<import("@lims/shared-types").SendOtpResponse>(
      "/api/v1/lab/activation/send-otp",
      payload
    );
  }

  /**
   * Verify 6-digit OTP code (Step 3 of activation).
   */
  public async verifyActivationOtp(
    payload: import("@lims/shared-types").VerifyOtpInput
  ): Promise<import("@lims/shared-types").VerifyOtpResponse> {
    return this.post<import("@lims/shared-types").VerifyOtpResponse>(
      "/api/v1/lab/activation/verify-otp",
      payload
    );
  }

  /**
   * Establish password and redeem single-use license (Step 4 of activation).
   */
  public async completeActivation(
    payload: import("@lims/shared-types").CompleteActivationInput
  ): Promise<import("@lims/shared-types").CompleteActivationResponse> {
    return this.post<import("@lims/shared-types").CompleteActivationResponse>(
      "/api/v1/lab/activation/complete",
      payload
    );
  }

  /**
   * Request password reset code.
   */
  public async labForgotPassword(
    payload: import("@lims/shared-types").LabForgotPasswordInput
  ): Promise<import("@lims/shared-types").LabForgotPasswordResponse> {
    return this.post<import("@lims/shared-types").LabForgotPasswordResponse>(
      "/api/v1/lab/auth/forgot-password",
      payload
    );
  }

  /**
   * Verify reset OTP code and set new password.
   */
  public async labResetPassword(
    payload: import("@lims/shared-types").LabResetPasswordInput
  ): Promise<import("@lims/shared-types").LabResetPasswordResponse> {
    return this.post<import("@lims/shared-types").LabResetPasswordResponse>(
      "/api/v1/lab/auth/reset-password",
      payload
    );
  }

  // -------------------------------------------------------------------------
  // Super Admin Lookups & Master Data (Level L1.12)
  // -------------------------------------------------------------------------

  public async getLaboratoryTypes(): Promise<import("@lims/shared-types").LaboratoryTypeLookup[]> {
    return this.get<import("@lims/shared-types").LaboratoryTypeLookup[]>(
      "/api/v1/super-admin/lookups/categories"
    );
  }

  public async getSubscriptionDurations(): Promise<
    import("@lims/shared-types").SubscriptionDurationLookup[]
  > {
    return this.get<import("@lims/shared-types").SubscriptionDurationLookup[]>(
      "/api/v1/super-admin/lookups/durations"
    );
  }

  public async getSubscriptionPlans(): Promise<
    import("@lims/shared-types").SubscriptionPlanLookup[]
  > {
    return this.get<import("@lims/shared-types").SubscriptionPlanLookup[]>(
      "/api/v1/super-admin/lookups/plans"
    );
  }

  // -------------------------------------------------------------------------
  // Super Admin Laboratory Operations
  // -------------------------------------------------------------------------

  public async getLaboratories(params?: {
    search?: string;
    status?: string;
    lab_type_id?: string;
    page?: number;
    page_size?: number;
  }): Promise<
    import("@lims/shared-types").PaginatedResult<import("@lims/shared-types").LaboratoryListItem>
  > {
    return this.get<
      import("@lims/shared-types").PaginatedResult<import("@lims/shared-types").LaboratoryListItem>
    >("/api/v1/super-admin/laboratories", { params });
  }

  public async getLaboratory(id: string): Promise<import("@lims/shared-types").LaboratoryDetail> {
    return this.get<import("@lims/shared-types").LaboratoryDetail>(
      `/api/v1/super-admin/laboratories/${id}`
    );
  }

  public async createLaboratory(
    payload: import("@lims/shared-types").CreateLaboratoryInput
  ): Promise<import("@lims/shared-types").LaboratoryListItem & { raw_license_key?: string }> {
    return this.post<
      import("@lims/shared-types").LaboratoryListItem & { raw_license_key?: string }
    >("/api/v1/super-admin/laboratories", payload);
  }

  public async updateLaboratory(
    id: string,
    payload: import("@lims/shared-types").UpdateLaboratoryInput
  ): Promise<import("@lims/shared-types").LaboratoryListItem> {
    return this.patch<import("@lims/shared-types").LaboratoryListItem>(
      `/api/v1/super-admin/laboratories/${id}`,
      payload
    );
  }

  public async suspendLaboratory(
    id: string,
    payload: { reason: string; confirmation_password?: string; mfa_code?: string }
  ): Promise<{ message: string; laboratory_id: string; status: string }> {
    return this.post<{ message: string; laboratory_id: string; status: string }>(
      `/api/v1/super-admin/laboratories/${id}/suspend`,
      payload
    );
  }

  public async reactivateLaboratory(
    id: string,
    payload: { reason: string; confirmation_password?: string; mfa_code?: string }
  ): Promise<{ message: string; laboratory_id: string; status: string }> {
    return this.post<{ message: string; laboratory_id: string; status: string }>(
      `/api/v1/super-admin/laboratories/${id}/reactivate`,
      payload
    );
  }

  // -------------------------------------------------------------------------
  // Super Admin License Management
  // -------------------------------------------------------------------------

  public async getLicenses(params?: {
    search?: string;
    status?: string;
    laboratory_id?: string;
    page?: number;
    page_size?: number;
  }): Promise<
    import("@lims/shared-types").PaginatedResult<import("@lims/shared-types").LicenseListItem>
  > {
    return this.get<
      import("@lims/shared-types").PaginatedResult<import("@lims/shared-types").LicenseListItem>
    >("/api/v1/super-admin/licenses", { params });
  }

  public async issueLicense(
    laboratoryId: string,
    payload?: { display_raw_key?: boolean; send_email?: boolean; custom_expires_at?: string }
  ): Promise<import("@lims/shared-types").IssueLicenseResponse> {
    return this.post<import("@lims/shared-types").IssueLicenseResponse>(
      `/api/v1/super-admin/laboratories/${laboratoryId}/issue-license`,
      payload || {}
    );
  }

  public async resendActivation(
    laboratoryId: string,
    payload?: { display_raw_key?: boolean; reason?: string }
  ): Promise<import("@lims/shared-types").IssueLicenseResponse> {
    return this.post<import("@lims/shared-types").IssueLicenseResponse>(
      `/api/v1/super-admin/laboratories/${laboratoryId}/resend-activation`,
      payload || {}
    );
  }

  public async revokeLicense(
    licenseId: string,
    payload: { reason: string; confirm: boolean }
  ): Promise<{ message: string; license_id: string; status: string }> {
    return this.post<{ message: string; license_id: string; status: string }>(
      `/api/v1/super-admin/licenses/${licenseId}/revoke`,
      payload
    );
  }

  // -------------------------------------------------------------------------
  // Super Admin Subscriptions & Renewals
  // -------------------------------------------------------------------------

  public async getSubscriptions(params?: {
    status?: string;
    laboratory_id?: string;
    page?: number;
    page_size?: number;
  }): Promise<
    import("@lims/shared-types").PaginatedResult<import("@lims/shared-types").SubscriptionListItem>
  > {
    return this.get<
      import("@lims/shared-types").PaginatedResult<
        import("@lims/shared-types").SubscriptionListItem
      >
    >("/api/v1/super-admin/subscriptions", { params });
  }

  public async getSubscription(
    id: string
  ): Promise<import("@lims/shared-types").SubscriptionDetail> {
    return this.get<import("@lims/shared-types").SubscriptionDetail>(
      `/api/v1/super-admin/subscriptions/${id}`
    );
  }

  public async renewSubscription(
    id: string,
    payload: {
      duration_id: string;
      custom_duration_days?: number | null;
      amount?: string;
      tax_amount?: string;
      discount_amount?: string;
      total_amount?: string;
      payment_method?: string;
      payment_reference?: string;
      credit_terms_override?: boolean;
      override_reason?: string;
      override_valid_until?: string;
    }
  ): Promise<{
    message: string;
    subscription_id: string;
    new_end_date: string;
    status: string;
  }> {
    return this.post(`/api/v1/super-admin/subscriptions/${id}/renew`, payload);
  }

  // -------------------------------------------------------------------------
  // Super Admin Payments & Transactions
  // -------------------------------------------------------------------------

  public async getPayments(params?: {
    payment_status?: string;
    laboratory_id?: string;
    from_date?: string;
    to_date?: string;
    page?: number;
    page_size?: number;
  }): Promise<
    import("@lims/shared-types").PaginatedResult<import("@lims/shared-types").PaymentListItem>
  > {
    return this.get<
      import("@lims/shared-types").PaginatedResult<import("@lims/shared-types").PaymentListItem>
    >("/api/v1/super-admin/payments", { params });
  }

  public async recordPayment(
    subscriptionId: string,
    payload: {
      amount: string;
      payment_method: string;
      payment_reference?: string;
      notes?: string;
      payment_date?: string;
    }
  ): Promise<{
    message: string;
    transaction_id: string;
    payment_status: string;
    receipt_s3_key?: string;
  }> {
    return this.post(`/api/v1/super-admin/subscriptions/${subscriptionId}/payments`, payload);
  }

  public async verifyPayment(
    paymentId: string,
    payload?: { notes?: string }
  ): Promise<{ message: string; payment_id: string; status: string }> {
    return this.post(`/api/v1/super-admin/payments/${paymentId}/verify`, payload || {});
  }

  public async unverifyPayment(
    paymentId: string,
    payload?: { notes?: string }
  ): Promise<{ message: string; payment_id: string; status: string }> {
    return this.post(`/api/v1/super-admin/payments/${paymentId}/unverify`, payload || {});
  }

  public async adjustPayment(
    paymentId: string,
    payload: {
      adjustment_amount: string;
      reason: string;
      confirmation_password?: string;
      mfa_code?: string;
    }
  ): Promise<{ message: string; transaction_id: string; new_total: string }> {
    return this.post(`/api/v1/super-admin/payments/${paymentId}/adjust`, payload);
  }

  // -------------------------------------------------------------------------
  // Super Admin Platform Users & Roles
  // -------------------------------------------------------------------------

  public async getPlatformUsers(params?: {
    page?: number;
    page_size?: number;
    role?: string;
    is_active?: boolean;
  }): Promise<
    import("@lims/shared-types").PaginatedResult<import("@lims/shared-types").PlatformUserItem>
  > {
    return this.get<
      import("@lims/shared-types").PaginatedResult<import("@lims/shared-types").PlatformUserItem>
    >("/api/v1/super-admin/users", { params });
  }

  public async createPlatformUser(payload: {
    email: string;
    full_name: string;
    role_id: string;
    phone?: string;
    password?: string;
  }): Promise<import("@lims/shared-types").PlatformUserItem> {
    return this.post<import("@lims/shared-types").PlatformUserItem>(
      "/api/v1/super-admin/users",
      payload
    );
  }

  public async updatePlatformUser(
    id: string,
    payload: {
      role_id?: string;
      is_active?: boolean;
      full_name?: string;
    }
  ): Promise<import("@lims/shared-types").PlatformUserItem> {
    return this.patch<import("@lims/shared-types").PlatformUserItem>(
      `/api/v1/super-admin/users/${id}`,
      payload
    );
  }

  public async forceMfaReset(id: string): Promise<{ message: string }> {
    return this.post<{ message: string }>(`/api/v1/super-admin/users/${id}/force-mfa-reset`);
  }

  public async revokeUserSessions(id: string): Promise<{ message: string }> {
    return this.post<{ message: string }>(`/api/v1/super-admin/users/${id}/revoke-sessions`);
  }

  public async getPlatformRoles(): Promise<import("@lims/shared-types").PlatformRoleItem[]> {
    return this.get<import("@lims/shared-types").PlatformRoleItem[]>("/api/v1/super-admin/roles");
  }

  // -------------------------------------------------------------------------
  // Master Settings & Super Admin Credential Governance
  // -------------------------------------------------------------------------

  public async getMasterSettings(): Promise<import("@lims/shared-types").MasterSettingsProfile> {
    return this.get<import("@lims/shared-types").MasterSettingsProfile>(
      "/api/v1/super-admin/master-settings"
    );
  }

  public async updateMasterCredentials(
    payload: import("@lims/shared-types").MasterSettingsCredentialsInput
  ): Promise<import("@lims/shared-types").MasterSettingsProfile> {
    return this.patch<import("@lims/shared-types").MasterSettingsProfile>(
      "/api/v1/super-admin/master-settings/credentials",
      payload
    );
  }

  public async revokeMasterOtherSessions(): Promise<{ message: string }> {
    return this.post<{ message: string }>(
      "/api/v1/super-admin/master-settings/revoke-other-sessions"
    );
  }

  // -------------------------------------------------------------------------
  // Master Dropdown Configurations (Plans, Durations, Categories, Demo Options)
  // -------------------------------------------------------------------------

  public async getMasterPlans(): Promise<
    import("@lims/shared-types").MasterSubscriptionPlanItem[]
  > {
    return this.get<import("@lims/shared-types").MasterSubscriptionPlanItem[]>(
      "/api/v1/super-admin/master-settings/plans"
    );
  }

  public async createMasterPlan(
    payload: import("@lims/shared-types").MasterSubscriptionPlanInput
  ): Promise<import("@lims/shared-types").MasterSubscriptionPlanItem> {
    return this.post<import("@lims/shared-types").MasterSubscriptionPlanItem>(
      "/api/v1/super-admin/master-settings/plans",
      payload
    );
  }

  public async updateMasterPlan(
    id: string,
    payload: import("@lims/shared-types").MasterSubscriptionPlanInput
  ): Promise<import("@lims/shared-types").MasterSubscriptionPlanItem> {
    return this.patch<import("@lims/shared-types").MasterSubscriptionPlanItem>(
      `/api/v1/super-admin/master-settings/plans/${id}`,
      payload
    );
  }

  public async deleteMasterPlan(id: string): Promise<{ message: string }> {
    return this.delete<{ message: string }>(`/api/v1/super-admin/master-settings/plans/${id}`);
  }

  public async getMasterDurations(): Promise<
    import("@lims/shared-types").MasterDurationOptionItem[]
  > {
    return this.get<import("@lims/shared-types").MasterDurationOptionItem[]>(
      "/api/v1/super-admin/master-settings/durations"
    );
  }

  public async createMasterDuration(
    payload: import("@lims/shared-types").MasterDurationOptionInput
  ): Promise<import("@lims/shared-types").MasterDurationOptionItem> {
    return this.post<import("@lims/shared-types").MasterDurationOptionItem>(
      "/api/v1/super-admin/master-settings/durations",
      payload
    );
  }

  public async updateMasterDuration(
    id: string,
    payload: import("@lims/shared-types").MasterDurationOptionInput
  ): Promise<import("@lims/shared-types").MasterDurationOptionItem> {
    return this.patch<import("@lims/shared-types").MasterDurationOptionItem>(
      `/api/v1/super-admin/master-settings/durations/${id}`,
      payload
    );
  }

  public async deleteMasterDuration(id: string): Promise<{ message: string }> {
    return this.delete<{ message: string }>(`/api/v1/super-admin/master-settings/durations/${id}`);
  }

  public async getMasterCategories(): Promise<import("@lims/shared-types").MasterCategoryItem[]> {
    return this.get<import("@lims/shared-types").MasterCategoryItem[]>(
      "/api/v1/super-admin/master-settings/categories"
    );
  }

  public async createMasterCategory(
    payload: import("@lims/shared-types").MasterCategoryInput
  ): Promise<import("@lims/shared-types").MasterCategoryItem> {
    return this.post<import("@lims/shared-types").MasterCategoryItem>(
      "/api/v1/super-admin/master-settings/categories",
      payload
    );
  }

  public async updateMasterCategory(
    id: string,
    payload: import("@lims/shared-types").MasterCategoryInput
  ): Promise<import("@lims/shared-types").MasterCategoryItem> {
    return this.patch<import("@lims/shared-types").MasterCategoryItem>(
      `/api/v1/super-admin/master-settings/categories/${id}`,
      payload
    );
  }

  public async deleteMasterCategory(id: string): Promise<{ message: string }> {
    return this.delete<{ message: string }>(`/api/v1/super-admin/master-settings/categories/${id}`);
  }

  public async cleanDuplicateCategories(): Promise<{ message: string }> {
    return this.post<{ message: string }>(
      "/api/v1/super-admin/master-settings/categories/clean-duplicates"
    );
  }

  public async getMasterDemoOptions(): Promise<import("@lims/shared-types").MasterDemoOptions> {
    return this.get<import("@lims/shared-types").MasterDemoOptions>(
      "/api/v1/super-admin/master-settings/demo-options"
    );
  }

  public async updateMasterDemoOptions(
    payload: import("@lims/shared-types").MasterDemoOptions
  ): Promise<import("@lims/shared-types").MasterDemoOptions> {
    return this.put<import("@lims/shared-types").MasterDemoOptions>(
      "/api/v1/super-admin/master-settings/demo-options",
      payload
    );
  }

  // Master Disciplines
  public async getDisciplines(params?: {
    active_only?: boolean;
  }): Promise<import("@lims/shared-types").MasterDisciplineItem[]> {
    return this.get<import("@lims/shared-types").MasterDisciplineItem[]>(
      "/api/v1/super-admin/master-settings/disciplines",
      { params }
    );
  }

  public async createDiscipline(
    payload: import("@lims/shared-types").MasterDisciplineInput
  ): Promise<import("@lims/shared-types").MasterDisciplineItem> {
    return this.post<import("@lims/shared-types").MasterDisciplineItem>(
      "/api/v1/super-admin/master-settings/disciplines",
      payload
    );
  }

  public async updateDiscipline(
    code: string,
    payload: import("@lims/shared-types").MasterDisciplineInput
  ): Promise<import("@lims/shared-types").MasterDisciplineItem> {
    return this.put<import("@lims/shared-types").MasterDisciplineItem>(
      `/api/v1/super-admin/master-settings/disciplines/${encodeURIComponent(code)}`,
      payload
    );
  }

  public async deleteDiscipline(code: string): Promise<void> {
    return this.delete<void>(
      `/api/v1/super-admin/master-settings/disciplines/${encodeURIComponent(code)}`
    );
  }

  // Master Testing Departments / Sections
  public async getMasterDepartments(params?: {
    active_only?: boolean;
  }): Promise<import("@lims/shared-types").MasterDepartmentItem[]> {
    return this.get<import("@lims/shared-types").MasterDepartmentItem[]>(
      "/api/v1/super-admin/master-settings/departments",
      { params }
    );
  }

  public async createMasterDepartment(
    payload: import("@lims/shared-types").MasterDepartmentInput
  ): Promise<import("@lims/shared-types").MasterDepartmentItem> {
    return this.post<import("@lims/shared-types").MasterDepartmentItem>(
      "/api/v1/super-admin/master-settings/departments",
      payload
    );
  }

  public async updateMasterDepartment(
    code: string,
    payload: import("@lims/shared-types").MasterDepartmentInput
  ): Promise<import("@lims/shared-types").MasterDepartmentItem> {
    return this.put<import("@lims/shared-types").MasterDepartmentItem>(
      `/api/v1/super-admin/master-settings/departments/${encodeURIComponent(code)}`,
      payload
    );
  }

  public async deleteMasterDepartment(code: string): Promise<void> {
    return this.delete<void>(
      `/api/v1/super-admin/master-settings/departments/${encodeURIComponent(code)}`
    );
  }

  public async getPublicDemoOptions(): Promise<import("@lims/shared-types").MasterDemoOptions> {
    return this.get<import("@lims/shared-types").MasterDemoOptions>("/api/v1/demo-booking/options");
  }

  // -------------------------------------------------------------------------
  // Live Demo Booking & Leads Management
  // -------------------------------------------------------------------------

  public async submitDemoBooking(
    payload: import("@lims/shared-types").DemoBookingCreateInput
  ): Promise<import("@lims/shared-types").DemoBookingLeadItem> {
    return this.post<import("@lims/shared-types").DemoBookingLeadItem>(
      "/api/v1/demo-booking",
      payload
    );
  }

  public async getDemoLeads(params?: {
    page?: number;
    page_size?: number;
    status?: string;
    search?: string;
  }): Promise<import("@lims/shared-types").DemoBookingListResponse> {
    const searchParams = new URLSearchParams();
    if (params?.page) searchParams.set("page", params.page.toString());
    if (params?.page_size) searchParams.set("page_size", params.page_size.toString());
    if (params?.status) searchParams.set("status", params.status);
    if (params?.search) searchParams.set("search", params.search);

    const qs = searchParams.toString();
    return this.get<import("@lims/shared-types").DemoBookingListResponse>(
      `/api/v1/super-admin/demo-leads${qs ? `?${qs}` : ""}`
    );
  }

  public async updateDemoLeadStatus(
    id: string,
    status: string
  ): Promise<import("@lims/shared-types").DemoBookingLeadItem> {
    return this.patch<import("@lims/shared-types").DemoBookingLeadItem>(
      `/api/v1/super-admin/demo-leads/${id}/status`,
      { status }
    );
  }

  public async deleteDemoLead(id: string): Promise<{ message: string; id: string }> {
    return this.delete<{ message: string; id: string }>(`/api/v1/super-admin/demo-leads/${id}`);
  }

  // -------------------------------------------------------------------------
  // Super Admin Audit Logs
  // -------------------------------------------------------------------------

  public async getAuditLogs(params?: {
    page?: number;
    page_size?: number;
    actor_id?: string;
    action?: string;
    entity_type?: string;
    entity_id?: string;
    laboratory_id?: string;
    from_date?: string;
    to_date?: string;
    search?: string;
  }): Promise<
    import("@lims/shared-types").PaginatedResult<import("@lims/shared-types").AuditLogItem>
  > {
    return this.get<
      import("@lims/shared-types").PaginatedResult<import("@lims/shared-types").AuditLogItem>
    >("/api/v1/super-admin/audit-logs", { params });
  }

  // -------------------------------------------------------------------------
  // Module 2: Laboratory User Management & Employee Profiles
  // -------------------------------------------------------------------------

  public async getLabUsers(params?: {
    search?: string;
    status?: string;
    role_id?: string;
    section_id?: string;
    page?: number;
    page_size?: number;
  }): Promise<
    import("@lims/shared-types").PaginatedResult<import("@lims/shared-types").LabUserListItem>
  > {
    const res = await this.get<any>("/api/v1/lab/users", { params });
    const items = res?.users || res?.items || (Array.isArray(res) ? res : []);
    const total = res?.total ?? items.length;
    return {
      items,
      total,
      page: res?.page || params?.page || 1,
      page_size: res?.limit || res?.page_size || params?.page_size || 50,
      total_pages:
        Math.ceil(total / (res?.limit || res?.page_size || params?.page_size || 50)) || 1,
    };
  }

  public async getLabUser(
    membershipId: string
  ): Promise<import("@lims/shared-types").LabUserDetail> {
    return this.get<import("@lims/shared-types").LabUserDetail>(
      `/api/v1/lab/users/${membershipId}`
    );
  }

  public async updateLabUser(
    membershipId: string,
    payload: import("@lims/shared-types").LabUserUpdateInput
  ): Promise<import("@lims/shared-types").LabUserDetail> {
    return this.put<import("@lims/shared-types").LabUserDetail>(
      `/api/v1/lab/users/${membershipId}`,
      payload
    );
  }

  public async suspendLabUser(
    membershipId: string,
    payload?: { reason?: string }
  ): Promise<{ message: string; membership_id: string; status: string }> {
    return this.post<{ message: string; membership_id: string; status: string }>(
      `/api/v1/lab/users/${membershipId}/suspend`,
      payload || {}
    );
  }

  public async activateLabUser(
    membershipId: string
  ): Promise<{ message: string; membership_id: string; status: string }> {
    return this.post<{ message: string; membership_id: string; status: string }>(
      `/api/v1/lab/users/${membershipId}/activate`,
      {}
    );
  }

  public async deactivateLabUser(
    membershipId: string,
    payload?: { reason?: string }
  ): Promise<{ message: string; membership_id: string; status: string }> {
    return this.post<{ message: string; membership_id: string; status: string }>(
      `/api/v1/lab/users/${membershipId}/deactivate`,
      payload?.reason ? payload : { reason: "Administrative deactivation by Lab Admin" }
    );
  }

  public async deleteLabUser(
    membershipId: string
  ): Promise<{ message: string; membership_id: string; status: string }> {
    return this.delete<{ message: string; membership_id: string; status: string }>(
      `/api/v1/lab/users/${membershipId}`
    );
  }

  // -------------------------------------------------------------------------
  // Module 2: Employee Invitations
  // -------------------------------------------------------------------------

  public async getLabInvitations(params?: {
    status?: string;
    search?: string;
    page?: number;
    page_size?: number;
  }): Promise<
    import("@lims/shared-types").PaginatedResult<import("@lims/shared-types").LabInvitationItem>
  > {
    const res = await this.get<any>("/api/v1/lab/invitations", { params });
    const items = res?.invitations || res?.items || (Array.isArray(res) ? res : []);
    const total = res?.total ?? items.length;
    return {
      items,
      total,
      page: res?.page || params?.page || 1,
      page_size: res?.limit || res?.page_size || params?.page_size || 50,
      total_pages:
        Math.ceil(total / (res?.limit || res?.page_size || params?.page_size || 50)) || 1,
    };
  }

  public async inviteEmployee(
    payload: import("@lims/shared-types").LabInvitationCreateInput
  ): Promise<import("@lims/shared-types").LabInvitationItem> {
    const body = {
      ...payload,
      role_ids: payload.role_ids || (payload.role_id ? [payload.role_id] : []),
    };
    return this.post<import("@lims/shared-types").LabInvitationItem>(
      "/api/v1/lab/invitations",
      body
    );
  }

  public async revokeLabInvitation(invitationId: string): Promise<{ message: string; id: string }> {
    return this.post<{ message: string; id: string }>(
      `/api/v1/lab/invitations/${invitationId}/revoke`,
      {}
    );
  }

  public async resendLabInvitation(
    invitationId: string
  ): Promise<import("@lims/shared-types").InvitationResponse> {
    return this.post<import("@lims/shared-types").InvitationResponse>(
      `/api/v1/lab/invitations/${invitationId}/resend`,
      {}
    );
  }

  public async inspectInvitation(
    token: string
  ): Promise<import("@lims/shared-types").InspectInvitationResponse> {
    return this.get<import("@lims/shared-types").InspectInvitationResponse>(
      "/api/v1/lab/invitations/inspect",
      { params: { token } }
    );
  }

  public async acceptInvitation(
    payload: import("@lims/shared-types").AcceptInvitationInput
  ): Promise<import("@lims/shared-types").AcceptInvitationResponse> {
    return this.post<import("@lims/shared-types").AcceptInvitationResponse>(
      "/api/v1/lab/invitations/accept",
      payload
    );
  }

  // -------------------------------------------------------------------------
  // Module 2: Roles & Permissions Catalogue
  // -------------------------------------------------------------------------

  public async getLabRoles(): Promise<import("@lims/shared-types").LabRoleItem[]> {
    const res = await this.get<any>("/api/v1/lab/roles");
    if (res && Array.isArray(res.roles)) {
      return res.roles;
    }
    return Array.isArray(res) ? res : [];
  }

  public async getLabRole(roleId: string): Promise<import("@lims/shared-types").LabRoleItem> {
    return this.get<import("@lims/shared-types").LabRoleItem>(`/api/v1/lab/roles/${roleId}`);
  }

  public async createLabRole(
    payload: import("@lims/shared-types").LabRoleInput
  ): Promise<import("@lims/shared-types").LabRoleItem> {
    return this.post<import("@lims/shared-types").LabRoleItem>("/api/v1/lab/roles", payload);
  }

  public async updateLabRole(
    roleId: string,
    payload: import("@lims/shared-types").LabRoleInput
  ): Promise<import("@lims/shared-types").LabRoleItem> {
    return this.put<import("@lims/shared-types").LabRoleItem>(
      `/api/v1/lab/roles/${roleId}`,
      payload
    );
  }

  public async deleteLabRole(roleId: string): Promise<{ message: string; id: string }> {
    return this.delete<{ message: string; id: string }>(`/api/v1/lab/roles/${roleId}`);
  }

  public async cloneLabRole(
    roleId: string,
    payload: { name: string; code?: string; description?: string }
  ): Promise<import("@lims/shared-types").LabRoleItem> {
    return this.post<import("@lims/shared-types").LabRoleItem>(
      `/api/v1/lab/roles/${roleId}/clone`,
      payload
    );
  }

  public async getPermissionCatalogue(): Promise<
    import("@lims/shared-types").PermissionCatalogItem[]
  > {
    const res = await this.get<any>("/api/v1/lab/permissions");
    if (res && Array.isArray(res.permissions)) {
      return res.permissions;
    }
    return Array.isArray(res) ? res : [];
  }

  // -------------------------------------------------------------------------
  // Module 2: Testing Departments & Sections
  // -------------------------------------------------------------------------

  public async getLabSections(): Promise<import("@lims/shared-types").LabSectionItem[]> {
    return this.get<import("@lims/shared-types").LabSectionItem[]>("/api/v1/lab/sections");
  }

  public async getLabSection(
    sectionId: string
  ): Promise<import("@lims/shared-types").LabSectionItem> {
    return this.get<import("@lims/shared-types").LabSectionItem>(
      `/api/v1/lab/sections/${sectionId}`
    );
  }

  public async createLabSection(
    payload: import("@lims/shared-types").LabSectionInput
  ): Promise<import("@lims/shared-types").LabSectionItem> {
    return this.post<import("@lims/shared-types").LabSectionItem>("/api/v1/lab/sections", payload);
  }

  public async updateLabSection(
    sectionId: string,
    payload: import("@lims/shared-types").LabSectionInput
  ): Promise<import("@lims/shared-types").LabSectionItem> {
    return this.put<import("@lims/shared-types").LabSectionItem>(
      `/api/v1/lab/sections/${sectionId}`,
      payload
    );
  }

  public async deleteLabSection(sectionId: string): Promise<{ message: string; id: string }> {
    return this.delete<{ message: string; id: string }>(`/api/v1/lab/sections/${sectionId}`);
  }

  public async assignSectionManager(
    sectionId: string,
    payload: { manager_membership_id: string | null }
  ): Promise<import("@lims/shared-types").LabSectionItem> {
    return this.post<import("@lims/shared-types").LabSectionItem>(
      `/api/v1/lab/sections/${sectionId}/manager`,
      payload
    );
  }

  // -------------------------------------------------------------------------
  // Module 2: Security Governance, Sessions & Audit Logs
  // -------------------------------------------------------------------------

  public async getLabSecurityPolicy(): Promise<import("@lims/shared-types").LabSecurityPolicyItem> {
    return this.get<import("@lims/shared-types").LabSecurityPolicyItem>(
      "/api/v1/lab/security-policy"
    );
  }

  public async updateLabSecurityPolicy(
    payload: import("@lims/shared-types").LabSecurityPolicyInput
  ): Promise<import("@lims/shared-types").LabSecurityPolicyItem> {
    return this.put<import("@lims/shared-types").LabSecurityPolicyItem>(
      "/api/v1/lab/security-policy",
      payload
    );
  }

  public async getLabUserSessions(
    membershipId: string
  ): Promise<import("@lims/shared-types").LabUserSessionItem[]> {
    const res = await this.get<any>(`/api/v1/lab/users/${membershipId}/sessions`);
    if (res && Array.isArray(res.sessions)) {
      return res.sessions;
    }
    return Array.isArray(res) ? res : [];
  }

  public async revokeLabUserSession(
    membershipId: string,
    sessionId: string
  ): Promise<{ message: string }> {
    return this.delete<{ message: string }>(
      `/api/v1/lab/users/${membershipId}/sessions/${sessionId}`
    );
  }

  public async revokeAllLabUserSessions(
    membershipId: string,
    payload?: { keep_current?: boolean; keep_current_session?: boolean }
  ): Promise<{ message: string; revoked_count?: number }> {
    return this.post<{ message: string; revoked_count?: number }>(
      `/api/v1/lab/users/${membershipId}/revoke-sessions`,
      payload || {}
    );
  }

  public async getLabAuditLogs(params?: {
    event_type?: string;
    actor_user_id?: string;
    target_membership_id?: string;
    page?: number;
    page_size?: number;
  }): Promise<
    import("@lims/shared-types").PaginatedResult<import("@lims/shared-types").LabAuditLogItem>
  > {
    const res = await this.get<any>("/api/v1/lab/audit-logs", { params });
    const total = res?.total ?? 0;
    const pageSize = res?.page_size ?? 20;
    return {
      items: res?.logs || res?.items || [],
      total,
      page: res?.page ?? 1,
      page_size: pageSize,
      total_pages: (res?.total_pages ?? Math.ceil(total / pageSize)) || 1,
    };
  }

  public async getLabActivityLogs(params?: {
    membership_id?: string;
    event_type?: string;
    page?: number;
    page_size?: number;
  }): Promise<
    import("@lims/shared-types").PaginatedResult<import("@lims/shared-types").LabActivityLogItem>
  > {
    const res = await this.get<any>("/api/v1/lab/activity-logs", { params });
    const total = res?.total ?? 0;
    const pageSize = res?.page_size ?? 20;
    return {
      items: res?.logs || res?.items || [],
      total,
      page: res?.page ?? 1,
      page_size: pageSize,
      total_pages: (res?.total_pages ?? Math.ceil(total / pageSize)) || 1,
    };
  }

  // -------------------------------------------------------------------------
  // Super Admin Catalogues & Master Data (Level L3.14)
  // -------------------------------------------------------------------------

  public async getSuperAdminMasterTests(params?: {
    discipline?: string;
    sub_discipline?: string;
    search?: string;
    is_active?: boolean;
    page?: number;
    page_size?: number;
  }): Promise<import("@lims/shared-types").MasterTestListResponse> {
    return this.get<import("@lims/shared-types").MasterTestListResponse>(
      "/api/v1/super-admin/master-tests",
      { params }
    );
  }

  public async createSuperAdminMasterTest(
    payload: import("@lims/shared-types").CreateMasterTestInput
  ): Promise<import("@lims/shared-types").MasterTestItem> {
    return this.post<import("@lims/shared-types").MasterTestItem>(
      "/api/v1/super-admin/master-tests",
      payload
    );
  }

  public async updateSuperAdminMasterTest(
    id: string,
    payload: import("@lims/shared-types").UpdateMasterTestInput
  ): Promise<import("@lims/shared-types").MasterTestItem> {
    return this.put<import("@lims/shared-types").MasterTestItem>(
      `/api/v1/super-admin/master-tests/${id}`,
      payload
    );
  }

  public async deleteSuperAdminMasterTest(id: string): Promise<void> {
    return this.delete<void>(`/api/v1/super-admin/master-tests/${id}`);
  }

  public async getSuperAdminStandards(params?: {
    organization?: string;
    status?: string;
    search?: string;
    include_inactive?: boolean;
  }): Promise<import("@lims/shared-types").TestStandardItem[]> {
    return this.get<import("@lims/shared-types").TestStandardItem[]>(
      "/api/v1/super-admin/standards",
      { params }
    );
  }

  public async createSuperAdminStandard(
    payload: import("@lims/shared-types").CreateStandardInput
  ): Promise<import("@lims/shared-types").TestStandardItem> {
    return this.post<import("@lims/shared-types").TestStandardItem>(
      "/api/v1/super-admin/standards",
      payload
    );
  }

  public async updateSuperAdminStandard(
    id: string,
    payload: import("@lims/shared-types").UpdateStandardInput
  ): Promise<import("@lims/shared-types").TestStandardItem> {
    return this.put<import("@lims/shared-types").TestStandardItem>(
      `/api/v1/super-admin/standards/${id}`,
      payload
    );
  }

  public async deleteSuperAdminStandard(id: string): Promise<void> {
    return this.delete<void>(`/api/v1/super-admin/standards/${id}`);
  }

  public async getSuperAdminStandard(
    id: string
  ): Promise<import("@lims/shared-types").TestStandardItem> {
    return this.get<import("@lims/shared-types").TestStandardItem>(
      `/api/v1/super-admin/standards/${id}`
    );
  }

  public async getSuperAdminMethods(params?: {
    search?: string;
    include_inactive?: boolean;
  }): Promise<import("@lims/shared-types").TestMethodItem[]> {
    return this.get<import("@lims/shared-types").TestMethodItem[]>("/api/v1/super-admin/methods", {
      params,
    });
  }

  public async createSuperAdminMethod(
    standardId: string,
    payload: import("@lims/shared-types").CreateMethodInput
  ): Promise<import("@lims/shared-types").TestMethodItem> {
    return this.post<import("@lims/shared-types").TestMethodItem>(
      `/api/v1/super-admin/standards/${standardId}/methods`,
      payload
    );
  }

  public async updateSuperAdminMethod(
    id: string,
    payload: import("@lims/shared-types").UpdateMethodInput
  ): Promise<import("@lims/shared-types").TestMethodItem> {
    return this.put<import("@lims/shared-types").TestMethodItem>(
      `/api/v1/super-admin/methods/${id}`,
      payload
    );
  }

  public async deleteSuperAdminMethod(id: string): Promise<void> {
    return this.delete<void>(`/api/v1/super-admin/methods/${id}`);
  }

  public async getSuperAdminUnits(params?: {
    dimension?: string;
    include_inactive?: boolean;
  }): Promise<import("@lims/shared-types").MeasurementUnitItem[]> {
    return this.get<import("@lims/shared-types").MeasurementUnitItem[]>(
      "/api/v1/super-admin/units",
      { params }
    );
  }

  public async createSuperAdminUnit(
    payload: import("@lims/shared-types").CreateMeasurementUnitInput
  ): Promise<import("@lims/shared-types").MeasurementUnitItem> {
    return this.post<import("@lims/shared-types").MeasurementUnitItem>(
      "/api/v1/super-admin/units",
      payload
    );
  }

  public async convertUnits(
    payload: import("@lims/shared-types").ConvertUnitInput
  ): Promise<import("@lims/shared-types").ConvertUnitResult> {
    return this.post<import("@lims/shared-types").ConvertUnitResult>(
      "/api/v1/super-admin/units/convert",
      payload
    );
  }

  public async getSuperAdminFormulas(params?: {
    search?: string;
    is_active?: boolean;
    page?: number;
    page_size?: number;
  }): Promise<import("@lims/shared-types").FormulaListResponse> {
    return this.get<import("@lims/shared-types").FormulaListResponse>(
      "/api/v1/super-admin/formulas",
      { params }
    );
  }

  public async createSuperAdminFormula(
    payload: import("@lims/shared-types").CreateFormulaInput
  ): Promise<import("@lims/shared-types").FormulaItem> {
    return this.post<import("@lims/shared-types").FormulaItem>(
      "/api/v1/super-admin/formulas",
      payload
    );
  }

  public async deleteSuperAdminFormula(formulaId: string): Promise<void> {
    return this.delete<void>(`/api/v1/super-admin/formulas/${formulaId}`);
  }

  public async executeFormulaSandbox(
    payload: import("@lims/shared-types").SandboxExecutionInput
  ): Promise<import("@lims/shared-types").SandboxExecutionResult> {
    const inputs = payload.inputs || payload.parameters || {};
    return this.post<import("@lims/shared-types").SandboxExecutionResult>(
      "/api/v1/super-admin/formulas/sandbox",
      {
        expression: payload.expression,
        inputs,
        rounding_places: payload.rounding_places,
      }
    );
  }

  public async getSuperAdminDatasheets(params?: {
    test_id?: string;
    search?: string;
    is_published?: boolean;
  }): Promise<import("@lims/shared-types").DatasheetTemplateItem[]> {
    const res = await this.get<any>("/api/v1/super-admin/datasheet-templates", { params });
    return Array.isArray(res) ? res : res?.templates || res?.items || [];
  }

  public async getSuperAdminReportTemplates(params?: {
    discipline?: string;
    search?: string;
    is_published?: boolean;
  }): Promise<import("@lims/shared-types").ReportTemplateItem[]> {
    const res = await this.get<any>("/api/v1/super-admin/report-templates", { params });
    return Array.isArray(res) ? res : res?.items || res?.templates || [];
  }

  // -------------------------------------------------------------------------
  // Lab Settings, Numbering, Equipment & Pricing (Level L3.15)
  // -------------------------------------------------------------------------

  public async getFullLabSettings(): Promise<
    import("@lims/shared-types").FullLaboratorySettingsResponse
  > {
    return this.get<import("@lims/shared-types").FullLaboratorySettingsResponse>(
      "/api/v1/lab/settings"
    );
  }

  public async updateLabProfile(
    payload: import("@lims/shared-types").UpdateLaboratoryProfileInput
  ): Promise<import("@lims/shared-types").LaboratoryProfileItem> {
    return this.put<import("@lims/shared-types").LaboratoryProfileItem>(
      "/api/v1/lab/settings/profile",
      payload
    );
  }

  public async updateLabOperationalSettings(
    payload: import("@lims/shared-types").UpdateLaboratoryOperationalSettingsInput
  ): Promise<import("@lims/shared-types").LaboratoryOperationalSettingsItem> {
    return this.put<import("@lims/shared-types").LaboratoryOperationalSettingsItem>(
      "/api/v1/lab/settings/operations",
      payload
    );
  }

  public async getLabConfigurationOptions(): Promise<any> {
    return this.get<any>("/api/v1/lab/settings/options");
  }

  public async getNumberingSequences(): Promise<
    import("@lims/shared-types").NumberingSequenceListResponse
  > {
    return this.get<import("@lims/shared-types").NumberingSequenceListResponse>(
      "/api/v1/lab/numbering/sequences"
    );
  }

  public async configureNumberingSequence(
    entityType: string,
    payload: import("@lims/shared-types").ConfigureNumberingSequenceInput
  ): Promise<import("@lims/shared-types").NumberingSequenceItem> {
    return this.put<import("@lims/shared-types").NumberingSequenceItem>(
      `/api/v1/lab/numbering/sequences/${entityType}`,
      payload
    );
  }

  public async previewNumberingSequence(
    entityType: string
  ): Promise<import("@lims/shared-types").NumberPreviewResponse> {
    return this.get<import("@lims/shared-types").NumberPreviewResponse>(
      `/api/v1/lab/numbering/sequences/${entityType}/preview`
    );
  }

  public async getLabInstruments(params?: {
    section_id?: string;
    status?: string;
    is_active?: boolean;
    search?: string;
    page?: number;
    page_size?: number;
  }): Promise<import("@lims/shared-types").LabInstrumentListResponse> {
    return this.get<import("@lims/shared-types").LabInstrumentListResponse>(
      "/api/v1/lab/equipment",
      { params }
    );
  }

  public async createLabInstrument(
    payload: import("@lims/shared-types").CreateInstrumentInput
  ): Promise<import("@lims/shared-types").LabInstrumentItem> {
    return this.post<import("@lims/shared-types").LabInstrumentItem>(
      "/api/v1/lab/equipment",
      payload
    );
  }

  public async getLabInstrument(
    id: string
  ): Promise<import("@lims/shared-types").LabInstrumentItem> {
    return this.get<import("@lims/shared-types").LabInstrumentItem>(`/api/v1/lab/equipment/${id}`);
  }

  public async updateLabInstrument(
    id: string,
    payload: import("@lims/shared-types").UpdateInstrumentInput
  ): Promise<import("@lims/shared-types").LabInstrumentItem> {
    return this.put<import("@lims/shared-types").LabInstrumentItem>(
      `/api/v1/lab/equipment/${id}`,
      payload
    );
  }

  public async getInstrumentReadiness(
    id: string
  ): Promise<import("@lims/shared-types").InstrumentReadinessItem> {
    return this.get<import("@lims/shared-types").InstrumentReadinessItem>(
      `/api/v1/lab/equipment/${id}/readiness`
    );
  }

  public async getInstrumentCalibrations(
    id: string,
    params?: { page?: number; page_size?: number }
  ): Promise<import("@lims/shared-types").CalibrationListResponse> {
    return this.get<import("@lims/shared-types").CalibrationListResponse>(
      `/api/v1/lab/equipment/${id}/calibrations`,
      { params }
    );
  }

  public async createInstrumentCalibration(
    id: string,
    payload: import("@lims/shared-types").CreateCalibrationInput
  ): Promise<import("@lims/shared-types").CalibrationItem> {
    return this.post<import("@lims/shared-types").CalibrationItem>(
      `/api/v1/lab/equipment/${id}/calibrations`,
      payload
    );
  }

  public async overrideInstrumentCalibration(
    id: string,
    payload: import("@lims/shared-types").OverrideCalibrationInput
  ): Promise<import("@lims/shared-types").CalibrationItem> {
    return this.post<import("@lims/shared-types").CalibrationItem>(
      `/api/v1/lab/equipment/${id}/calibration-override`,
      payload
    );
  }

  public async getExpiringCalibrations(params?: {
    within_days?: number;
    include_overdue?: boolean;
    page?: number;
    page_size?: number;
  }): Promise<import("@lims/shared-types").ExpiringInstrumentsListResponse> {
    return this.get<import("@lims/shared-types").ExpiringInstrumentsListResponse>(
      "/api/v1/lab/equipment/calibrations/expiring",
      { params }
    );
  }

  public async getLabMasterTests(params?: {
    discipline?: string;
    sub_discipline?: string;
    search?: string;
    is_active?: boolean;
    page?: number;
    page_size?: number;
  }): Promise<import("@lims/shared-types").MasterTestListResponse> {
    return this.get<import("@lims/shared-types").MasterTestListResponse>(
      "/api/v1/lab/master-tests",
      { params }
    );
  }

  public async getLabEnabledTests(params?: {
    section_id?: string;
    is_enabled?: boolean;
    search?: string;
    page?: number;
    page_size?: number;
  }): Promise<import("@lims/shared-types").LaboratoryEnabledTestListResponse> {
    return this.get<import("@lims/shared-types").LaboratoryEnabledTestListResponse>(
      "/api/v1/lab/catalogue/tests",
      { params }
    );
  }

  public async activateLabTest(
    payload: import("@lims/shared-types").EnableMasterTestInput
  ): Promise<import("@lims/shared-types").LaboratoryEnabledTestItem> {
    return this.post<import("@lims/shared-types").LaboratoryEnabledTestItem>(
      "/api/v1/lab/catalogue/tests",
      payload
    );
  }

  public async calculatePriceQuote(
    payload: import("@lims/shared-types").PriceQuoteCalculationInput
  ): Promise<import("@lims/shared-types").PriceQuoteCalculationResult> {
    return this.post<import("@lims/shared-types").PriceQuoteCalculationResult>(
      "/api/v1/lab/catalogue/calculate-quote",
      payload
    );
  }

  // -------------------------------------------------------------------------
  // Module 7/8: Testing Execution - Datasheet Version Comparison (L8.4)
  // -------------------------------------------------------------------------

  /**
   * Compare two datasheet versions (L8.4).
   * Returns a structured diff with field_values, observations, calculations, and validation differences.
   * GET /api/v1/lab/datasheets/{datasheet_id}/versions/{version_a}/compare/{version_b}
   */
  public async compareDatasheetVersions(
    datasheetId: string,
    versionA: number,
    versionB: number
  ): Promise<import("@lims/shared-types").VersionDiffResponse> {
    return this.get<import("@lims/shared-types").VersionDiffResponse>(
      `/api/v1/lab/datasheets/${datasheetId}/versions/${versionA}/compare/${versionB}`
    );
  }

  /**
   * Get a specific datasheet version snapshot.
   * GET /api/v1/lab/datasheets/{datasheet_id}/versions/{version_number}
   */
  public async getDatasheetVersionSnapshot(
    datasheetId: string,
    versionNumber: number
  ): Promise<import("@lims/shared-types").DatasheetRecordVersionResponse> {
    return this.get<import("@lims/shared-types").DatasheetRecordVersionResponse>(
      `/api/v1/lab/datasheets/${datasheetId}/versions/${versionNumber}`
    );
  }

  /**
   * List all datasheet versions.
   * GET /api/v1/lab/datasheets/{datasheet_id}/versions
   */
  public async listDatasheetVersions(
    datasheetId: string
  ): Promise<import("@lims/shared-types").DatasheetRecordVersionResponse[]> {
    return this.get<import("@lims/shared-types").DatasheetRecordVersionResponse[]>(
      `/api/v1/lab/datasheets/${datasheetId}/versions`
    );
  }

  private buildUrl(
    path: string,
    params?: Record<string, string | number | boolean | undefined>
  ): URL {
    let cleanPath = path.startsWith("/") ? path : `/${path}`;
    if (
      !cleanPath.startsWith("/api/v1") &&
      !cleanPath.startsWith("/health") &&
      !cleanPath.startsWith("/docs") &&
      !cleanPath.startsWith("/openapi.json")
    ) {
      cleanPath = `/api/v1${cleanPath}`;
    }
    const url = new URL(`${this.config.baseUrl}${cleanPath}`);

    if (params) {
      Object.entries(params).forEach(([key, val]) => {
        if (val !== undefined && val !== null) {
          url.searchParams.append(key, String(val));
        }
      });
    }

    return url;
  }

  private isPublicAuthPath(path?: string): boolean {
    if (!path) return false;
    const normalized = path.split("?")[0] ?? "";
    return [
      "/auth/login",
      "/auth/unified-login",
      "/auth/refresh",
      "/auth/forgot-password",
      "/auth/reset-password",
      "/super-admin/auth/login",
      "/super-admin/auth/mfa/verify",
      "/super-admin/auth/refresh",
      "/lab/auth/login",
      "/lab/auth/refresh",
      "/lab/auth/forgot-password",
      "/lab/auth/reset-password",
      "/users/auth/login",
      "/users/auth/refresh",
      "/users/auth/select-membership",
      "/customer-portal/auth/login",
      "/customer-portal/auth/refresh",
      "/customer-portal/auth/activate",
    ].some((suffix) => normalized.endsWith(suffix));
  }

  private async isLimsBackendAlive(baseUrl: string): Promise<boolean> {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 1500);
    try {
      const probe = await fetch(`${baseUrl}/health/live`, {
        method: "GET",
        signal: controller.signal,
      });
      if (!probe.ok) return false;
      const body = (await probe.json().catch(() => null)) as { status?: string } | null;
      return body?.status === "alive";
    } catch {
      return false;
    } finally {
      clearTimeout(timer);
    }
  }

  private async buildHeaders(
    customHeaders?: Record<string, string>,
    requestPath?: string
  ): Promise<Headers> {
    const headers = new Headers(this.config.defaultHeaders);

    if (!this.isPublicAuthPath(requestPath)) {
      // Consult dynamic portal-scoped token resolver first so cross-portal navigation stays isolated
      let token = this.config.getAccessToken ? await this.config.getAccessToken() : null;
      if (!token && !this.config.getAccessToken) {
        token = this.inMemoryAccessToken;
      }
      if (token) {
        this.inMemoryAccessToken = token;
        headers.set("Authorization", `Bearer ${token}`);
      }
    }

    if (customHeaders) {
      Object.entries(customHeaders).forEach(([k, v]) => headers.set(k, v));
    }

    return headers;
  }

  private async attemptSilentRefresh(requestPath: string): Promise<boolean> {
    if (typeof window === "undefined") return false;
    try {
      const isSuperAdmin = requestPath.includes("/super-admin/");
      const isCustomer = requestPath.includes("/customer-portal/");
      const refreshKey = isSuperAdmin
        ? "lims_super_admin_refresh_token"
        : isCustomer
          ? "lims_customer_refresh_token"
          : "lims_lab_refresh_token";
      const accessKey = isSuperAdmin
        ? "lims_super_admin_access_token"
        : isCustomer
          ? "lims_customer_access_token"
          : "lims_lab_access_token";
      const refreshUrl = isSuperAdmin
        ? `${this.config.baseUrl}/api/v1/super-admin/auth/refresh`
        : isCustomer
          ? `${this.config.baseUrl}/api/v1/customer-portal/auth/refresh`
          : `${this.config.baseUrl}/api/v1/lab/auth/refresh`;

      const refreshToken = sessionStorage.getItem(refreshKey) || localStorage.getItem(refreshKey);
      if (!refreshToken) return false;

      const refreshRes = await fetch(refreshUrl, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ refresh_token: refreshToken }),
      });

      if (refreshRes.ok) {
        const data = await refreshRes.json();
        if (data?.access_token) {
          this.setAccessToken(data.access_token);
          sessionStorage.setItem(accessKey, data.access_token);
          localStorage.setItem(accessKey, data.access_token);
          if (data.refresh_token) {
            sessionStorage.setItem(refreshKey, data.refresh_token);
            localStorage.setItem(refreshKey, data.refresh_token);
          }
          return true;
        }
      }
    } catch {
      // Silent refresh failed
    }
    return false;
  }

  private async handleErrorResponse(response: Response): Promise<never> {
    const requestId = response.headers.get("X-Request-ID") || undefined;
    let code = `HTTP_${response.status}`;
    let message = response.statusText || "Request failed";
    let details: unknown = undefined;
    let envelope: ApiErrorEnvelope | undefined = undefined;

    try {
      const data = await response.json();
      if (data && typeof data === "object" && "error" in data) {
        envelope = data as ApiErrorEnvelope;
        code = envelope.error.code || code;
        message = envelope.error.message || message;
        details = envelope.error.details;
      } else if (data && typeof data === "object" && "message" in data) {
        message = String(data.message);
      }
    } catch {
      // Body not JSON; retain default statusText
    }

    // Trigger 401 Unauthorized hook
    if (response.status === 401 && this.config.onUnauthorized) {
      try {
        await this.config.onUnauthorized();
      } catch {
        // Suppress hook failure to ensure ApiClientError propagates
      }
    }

    throw new ApiClientError(response.status, code, message, details, requestId, envelope);
  }
}

/**
 * Creates an instance of ApiClient with preconfigured options.
 */
export function createApiClient(config: ApiClientConfig): ApiClient {
  return new ApiClient(config);
}
