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
    this.config = {
      timeoutMs: 30000,
      ...config,
      baseUrl: config.baseUrl.replace(/\/+$/, ""),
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
    const headers = await this.buildHeaders(options.headers);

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
  ): Promise<{ access_token: string; token_type: string }> {
    return this.post<{ access_token: string; token_type: string }>(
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
  ): Promise<{ access_token: string; token_type: string }> {
    return this.post<{ access_token: string; token_type: string }>("/api/v1/lab/auth/refresh", {
      refresh_token: refreshToken,
    });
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

  private buildUrl(
    path: string,
    params?: Record<string, string | number | boolean | undefined>
  ): URL {
    const cleanPath = path.startsWith("/") ? path : `/${path}`;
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

  private async buildHeaders(customHeaders?: Record<string, string>): Promise<Headers> {
    const headers = new Headers(this.config.defaultHeaders);

    // Retrieve active access token from in-memory store or dynamic resolver
    let token = this.inMemoryAccessToken;
    if (!token && this.config.getAccessToken) {
      token = await this.config.getAccessToken();
    }

    if (token) {
      headers.set("Authorization", `Bearer ${token}`);
    }

    if (customHeaders) {
      Object.entries(customHeaders).forEach(([k, v]) => headers.set(k, v));
    }

    return headers;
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
