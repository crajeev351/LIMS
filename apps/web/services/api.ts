import { createApiClient } from "@lims/api-client";
import { env } from "@/lib/env";

/**
 * Singleton API Client configured for the current runtime environment.
 * Note: Tokens are stored exclusively in memory or via HttpOnly cookies (never in localStorage).
 */
export const api = createApiClient({
  baseUrl: env.NEXT_PUBLIC_API_URL,
  getAccessToken: () => {
    if (typeof window === "undefined") return null;
    const path = window.location.pathname;
    if (path.startsWith("/super-admin")) {
      return (
        localStorage.getItem("lims_super_admin_access_token") ||
        sessionStorage.getItem("lims_super_admin_access_token") ||
        null
      );
    }
    if (path.startsWith("/customer")) {
      return (
        localStorage.getItem("lims_customer_access_token") ||
        sessionStorage.getItem("lims_customer_access_token") ||
        null
      );
    }
    if (path.startsWith("/lab")) {
      return (
        localStorage.getItem("lims_lab_access_token") ||
        sessionStorage.getItem("lims_lab_access_token") ||
        null
      );
    }
    return (
      localStorage.getItem("lims_lab_access_token") ||
      sessionStorage.getItem("lims_lab_access_token") ||
      null
    );
  },
  onUnauthorized: () => {
    // In browser context: if 401 occurs and window is available, clear active portal's stale tokens
    if (typeof window !== "undefined") {
      api.setAccessToken(null);
      const path = window.location.pathname;
      if (path.startsWith("/super-admin")) {
        localStorage.removeItem("lims_super_admin_access_token");
        sessionStorage.removeItem("lims_super_admin_access_token");
      } else if (path.startsWith("/customer")) {
        localStorage.removeItem("lims_customer_access_token");
        sessionStorage.removeItem("lims_customer_access_token");
      } else {
        localStorage.removeItem("lims_lab_access_token");
        sessionStorage.removeItem("lims_lab_access_token");
      }
      window.dispatchEvent(new CustomEvent("lims:unauthorized", { detail: { path } }));
    }
  },
});
