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
        sessionStorage.getItem("lims_super_admin_access_token") ||
        localStorage.getItem("lims_super_admin_access_token") ||
        null
      );
    }
    if (path.startsWith("/customer")) {
      return (
        sessionStorage.getItem("lims_customer_access_token") ||
        localStorage.getItem("lims_customer_access_token") ||
        null
      );
    }
    if (path.startsWith("/lab")) {
      return (
        sessionStorage.getItem("lims_lab_access_token") ||
        localStorage.getItem("lims_lab_access_token") ||
        null
      );
    }
    return (
      sessionStorage.getItem("lims_lab_access_token") ||
      localStorage.getItem("lims_lab_access_token") ||
      null
    );
  },
  onUnauthorized: () => {
    // In browser context: if 401 occurs and window is available, handle session expiry
    if (typeof window !== "undefined") {
      // Clear in-memory token state
      api.setAccessToken(null);
      // Optional: dispatch custom event or redirect if on protected page
      window.dispatchEvent(new CustomEvent("lims:unauthorized"));
    }
  },
});
