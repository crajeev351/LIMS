"use client";

import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { useRouter } from "next/navigation";
import { api } from "@/services/api";
import type { PlatformAdminUser } from "@lims/shared-types";

interface SuperAdminAuthContextValue {
  admin: PlatformAdminUser | null;
  accessToken: string | null;
  isAuthenticated: boolean;
  isLoading: boolean;
  login: (credentials: { email: string; password: string }) => Promise<{
    mfaRequired: boolean;
    mfaToken?: string;
  }>;
  verifyMfa: (challenge: { mfaToken: string; code: string }) => Promise<void>;
  logout: () => Promise<void>;
}

const SuperAdminAuthContext = createContext<SuperAdminAuthContextValue | null>(null);

export function SuperAdminAuthProvider({ children }: { children: ReactNode }) {
  const router = useRouter();
  const [admin, setAdmin] = useState<PlatformAdminUser | null>(null);
  const [accessToken, setAccessTokenState] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(true);

  const setAccessToken = useCallback((token: string | null) => {
    setAccessTokenState(token);
    api.setAccessToken(token);
  }, []);

  // Initialize session on mount via silent refresh cookie or active session
  useEffect(() => {
    let isMounted = true;

    async function initSession() {
      try {
        let existingToken: string | null = null;
        let existingRefreshToken: string | null = null;
        if (typeof window !== "undefined") {
          existingToken =
            localStorage.getItem("lims_super_admin_access_token") ||
            sessionStorage.getItem("lims_super_admin_access_token");
          if (existingToken) {
            api.setAccessToken(existingToken);
          }
          existingRefreshToken =
            localStorage.getItem("lims_super_admin_refresh_token") ||
            sessionStorage.getItem("lims_super_admin_refresh_token");
        } else {
          existingToken = api.getAccessToken();
        }

        if (existingToken) {
          try {
            const profile = await api.superAdminGetMe();
            if (isMounted) {
              const latestToken =
                typeof window !== "undefined"
                  ? localStorage.getItem("lims_super_admin_access_token") ||
                    sessionStorage.getItem("lims_super_admin_access_token") ||
                    existingToken
                  : existingToken;
              setAccessToken(latestToken);
              setAdmin(profile);
              setIsLoading(false);
              return;
            }
          } catch {
            // Token and silent refresh (if attempted) did not succeed
          }
        }

        const remainingRefreshToken =
          typeof window !== "undefined"
            ? localStorage.getItem("lims_super_admin_refresh_token") ||
              sessionStorage.getItem("lims_super_admin_refresh_token")
            : existingRefreshToken;

        if (!existingToken && remainingRefreshToken) {
          try {
            const refreshRes = await api.superAdminRefreshToken(remainingRefreshToken);
            if (refreshRes && refreshRes.access_token) {
              if (!isMounted) return;
              setAccessToken(refreshRes.access_token);
              if (typeof window !== "undefined") {
                sessionStorage.setItem("lims_super_admin_access_token", refreshRes.access_token);
                localStorage.setItem("lims_super_admin_access_token", refreshRes.access_token);
                if ((refreshRes as any).refresh_token) {
                  sessionStorage.setItem(
                    "lims_super_admin_refresh_token",
                    (refreshRes as any).refresh_token
                  );
                  localStorage.setItem(
                    "lims_super_admin_refresh_token",
                    (refreshRes as any).refresh_token
                  );
                }
              }
              const profile = await api.superAdminGetMe();
              if (isMounted) setAdmin(profile);
              return;
            }
          } catch {
            // Refresh token invalid or expired
          }
        }

        // Neither access token nor refresh token is valid
        if (isMounted) {
          setAccessToken(null);
          setAdmin(null);
          if (typeof window !== "undefined") {
            sessionStorage.removeItem("lims_super_admin_access_token");
            localStorage.removeItem("lims_super_admin_access_token");
            sessionStorage.removeItem("lims_super_admin_refresh_token");
            localStorage.removeItem("lims_super_admin_refresh_token");
          }
        }
      } catch {
        // No active refresh session or invalid token
        if (isMounted) {
          setAccessToken(null);
          setAdmin(null);
          if (typeof window !== "undefined") {
            sessionStorage.removeItem("lims_super_admin_access_token");
            localStorage.removeItem("lims_super_admin_access_token");
            sessionStorage.removeItem("lims_super_admin_refresh_token");
            localStorage.removeItem("lims_super_admin_refresh_token");
          }
        }
      } finally {
        if (isMounted) setIsLoading(false);
      }
    }

    initSession();

    const handleUnauthorized = (ev: Event) => {
      const detailPath = (ev as CustomEvent<{ path?: string }>).detail?.path || "";
      if (detailPath.startsWith("/super-admin") && isMounted) {
        setAccessToken(null);
        setAdmin(null);
      }
    };
    if (typeof window !== "undefined") {
      window.addEventListener("lims:unauthorized", handleUnauthorized);
    }

    return () => {
      isMounted = false;
      if (typeof window !== "undefined") {
        window.removeEventListener("lims:unauthorized", handleUnauthorized);
      }
    };
  }, [setAccessToken]);

  const login = useCallback(
    async (credentials: { email: string; password: string }) => {
      setIsLoading(true);
      try {
        const res = await api.superAdminLogin(credentials);
        if (res.mfa_required) {
          return { mfaRequired: true, mfaToken: res.mfa_token };
        }

        if (res.access_token) {
          setAccessToken(res.access_token);
          if (typeof window !== "undefined") {
            sessionStorage.setItem("lims_super_admin_access_token", res.access_token);
            localStorage.setItem("lims_super_admin_access_token", res.access_token);
            if ((res as any).refresh_token) {
              sessionStorage.setItem("lims_super_admin_refresh_token", (res as any).refresh_token);
              localStorage.setItem("lims_super_admin_refresh_token", (res as any).refresh_token);
            }
          }
          if (res.user) {
            setAdmin(res.user);
          } else {
            const profile = await api.superAdminGetMe();
            setAdmin(profile);
          }
          return { mfaRequired: false };
        }

        throw new Error("Login failed to provide access token or MFA challenge");
      } finally {
        setIsLoading(false);
      }
    },
    [setAccessToken]
  );

  const verifyMfa = useCallback(
    async ({ mfaToken, code }: { mfaToken: string; code: string }) => {
      setIsLoading(true);
      try {
        const res = await api.superAdminVerifyMfa({ mfa_token: mfaToken, code });
        if (!res.access_token) {
          throw new Error("MFA verification did not return an access token");
        }
        setAccessToken(res.access_token);
        if (typeof window !== "undefined") {
          sessionStorage.setItem("lims_super_admin_access_token", res.access_token);
          localStorage.setItem("lims_super_admin_access_token", res.access_token);
          if ((res as any).refresh_token) {
            sessionStorage.setItem("lims_super_admin_refresh_token", (res as any).refresh_token);
            localStorage.setItem("lims_super_admin_refresh_token", (res as any).refresh_token);
          }
        }
        if (res.user) {
          setAdmin(res.user);
        } else {
          const profile = await api.superAdminGetMe();
          setAdmin(profile);
        }
      } finally {
        setIsLoading(false);
      }
    },
    [setAccessToken]
  );

  const logout = useCallback(async () => {
    try {
      await api.superAdminLogout();
    } catch {
      // Ignore network errors on logout
    } finally {
      setAccessToken(null);
      setAdmin(null);
      if (typeof window !== "undefined") {
        sessionStorage.removeItem("lims_super_admin_access_token");
        localStorage.removeItem("lims_super_admin_access_token");
        sessionStorage.removeItem("lims_super_admin_refresh_token");
        localStorage.removeItem("lims_super_admin_refresh_token");
      }
      router.replace("/login");
    }
  }, [router, setAccessToken]);

  return (
    <SuperAdminAuthContext.Provider
      value={{
        admin,
        accessToken,
        isAuthenticated: !!accessToken && !!admin,
        isLoading,
        login,
        verifyMfa,
        logout,
      }}
    >
      {children}
    </SuperAdminAuthContext.Provider>
  );
}

export function useSuperAdminAuth(): SuperAdminAuthContextValue {
  const context = useContext(SuperAdminAuthContext);
  if (!context) {
    throw new Error("useSuperAdminAuth must be used within a SuperAdminAuthProvider");
  }
  return context;
}
