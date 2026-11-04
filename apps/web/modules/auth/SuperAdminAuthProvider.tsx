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

  // Initialize session on mount via silent refresh cookie
  useEffect(() => {
    let isMounted = true;

    async function initSession() {
      try {
        const refreshRes = await api.superAdminRefreshToken();
        if (refreshRes && refreshRes.access_token) {
          if (!isMounted) return;
          setAccessToken(refreshRes.access_token);
          const profile = await api.superAdminGetMe();
          if (isMounted) setAdmin(profile);
        }
      } catch {
        // No active refresh session or invalid token
        if (isMounted) {
          setAccessToken(null);
          setAdmin(null);
        }
      } finally {
        if (isMounted) setIsLoading(false);
      }
    }

    initSession();

    return () => {
      isMounted = false;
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
      router.push("/super-admin/login");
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
