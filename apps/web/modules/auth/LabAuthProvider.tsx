"use client";

import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { useRouter } from "next/navigation";
import { api } from "@/services/api";
import type {
  LaboratoryStatus,
  LabMeResponse,
  LabUserIdentity,
  SubscriptionStatus,
} from "@lims/shared-types";

interface LabAuthContextValue {
  user: LabUserIdentity | null;
  laboratory: LabMeResponse["laboratory"] | null;
  subscription: LabMeResponse["subscription"] | null;
  laboratoryStatus: LaboratoryStatus | null;
  subscriptionStatus: SubscriptionStatus | null;
  isExpired: boolean;
  isSuspended: boolean;
  accessToken: string | null;
  isAuthenticated: boolean;
  isLoading: boolean;
  login: (credentials: { email: string; password: string }) => Promise<void>;
  logout: () => Promise<void>;
  refreshProfile: () => Promise<void>;
}

const LabAuthContext = createContext<LabAuthContextValue | null>(null);

function normalizeLabUser(raw: any): LabUserIdentity | null {
  if (!raw) return null;
  return {
    ...raw,
    id: raw.id,
    email: raw.email,
    fullName: raw.fullName || raw.full_name || raw.email || "Laboratory User",
    role: String(raw.role || "LAB_USER"),
    roleName: raw.roleName || raw.role_name || undefined,
    permissions: Array.isArray(raw.permissions) ? raw.permissions : [],
    laboratoryId: raw.laboratoryId || raw.laboratory_id || "",
    tenantId: raw.tenantId || raw.tenant_id || "",
    laboratoryName: raw.laboratoryName || raw.laboratory_name,
  };
}

export function LabAuthProvider({ children }: { children: ReactNode }) {
  const router = useRouter();
  const [user, setUser] = useState<LabUserIdentity | null>(null);
  const [laboratory, setLaboratory] = useState<LabMeResponse["laboratory"] | null>(null);
  const [subscription, setSubscription] = useState<LabMeResponse["subscription"] | null>(null);
  const [laboratoryStatus, setLaboratoryStatus] = useState<LaboratoryStatus | null>(null);
  const [subscriptionStatus, setSubscriptionStatus] = useState<SubscriptionStatus | null>(null);
  const [accessToken, setAccessTokenState] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(true);

  const setAccessToken = useCallback((token: string | null) => {
    setAccessTokenState(token);
    api.setAccessToken(token);
  }, []);

  const refreshProfile = useCallback(async () => {
    try {
      const me = await api.labGetMe();
      setUser(normalizeLabUser(me.user));
      setLaboratory(me.laboratory);
      setSubscription(me.subscription);
      setLaboratoryStatus(me.laboratory?.status || "ACTIVE");
      setSubscriptionStatus(me.subscription?.status || "ACTIVE");
    } catch (err: any) {
      if (
        err?.code === "SUBSCRIPTION_EXPIRED" ||
        (err?.status === 403 && err?.message?.toLowerCase().includes("subscription expired"))
      ) {
        setSubscriptionStatus("EXPIRED");
        if (err?.details?.laboratory) setLaboratory(err.details.laboratory);
      } else if (
        err?.code === "LAB_SUSPENDED" ||
        (err?.status === 403 && err?.message?.toLowerCase().includes("laboratory suspended"))
      ) {
        setLaboratoryStatus("SUSPENDED");
        if (err?.details?.laboratory) setLaboratory(err.details.laboratory);
      } else {
        throw err;
      }
    }
  }, []);

  // Initialize session on mount
  useEffect(() => {
    let isMounted = true;

    async function initSession() {
      try {
        let existingToken: string | null = null;
        let existingRefreshToken: string | null = null;
        if (typeof window !== "undefined") {
          existingToken =
            localStorage.getItem("lims_lab_access_token") ||
            sessionStorage.getItem("lims_lab_access_token");
          if (existingToken) {
            api.setAccessToken(existingToken);
          }
          existingRefreshToken =
            localStorage.getItem("lims_lab_refresh_token") ||
            sessionStorage.getItem("lims_lab_refresh_token");
        } else {
          existingToken = api.getAccessToken();
        }

        if (existingToken) {
          try {
            setAccessToken(existingToken);
            await refreshProfile();
            if (isMounted) {
              const latestToken =
                typeof window !== "undefined"
                  ? localStorage.getItem("lims_lab_access_token") ||
                    sessionStorage.getItem("lims_lab_access_token") ||
                    existingToken
                  : existingToken;
              setAccessToken(latestToken);
              setIsLoading(false);
              return;
            }
          } catch {
            // Token and silent refresh (if attempted) failed
          }
        }

        const remainingRefreshToken =
          typeof window !== "undefined"
            ? localStorage.getItem("lims_lab_refresh_token") ||
              sessionStorage.getItem("lims_lab_refresh_token")
            : existingRefreshToken;

        if (!existingToken && remainingRefreshToken) {
          try {
            const refreshRes = await api.labRefreshToken(remainingRefreshToken);
            if (refreshRes && refreshRes.access_token) {
              if (!isMounted) return;
              setAccessToken(refreshRes.access_token);
              if (typeof window !== "undefined") {
                sessionStorage.setItem("lims_lab_access_token", refreshRes.access_token);
                localStorage.setItem("lims_lab_access_token", refreshRes.access_token);
                if (refreshRes.refresh_token) {
                  sessionStorage.setItem("lims_lab_refresh_token", refreshRes.refresh_token);
                  localStorage.setItem("lims_lab_refresh_token", refreshRes.refresh_token);
                }
              }
              await refreshProfile();
              return;
            }
          } catch {
            // Refresh token also invalid or expired
          }
        }

        if (isMounted) {
          setAccessToken(null);
          setUser(null);
          if (typeof window !== "undefined") {
            sessionStorage.removeItem("lims_lab_access_token");
            localStorage.removeItem("lims_lab_access_token");
            sessionStorage.removeItem("lims_lab_refresh_token");
            localStorage.removeItem("lims_lab_refresh_token");
          }
        }
      } catch {
        if (isMounted) {
          setAccessToken(null);
          setUser(null);
          if (typeof window !== "undefined") {
            sessionStorage.removeItem("lims_lab_access_token");
            localStorage.removeItem("lims_lab_access_token");
            sessionStorage.removeItem("lims_lab_refresh_token");
            localStorage.removeItem("lims_lab_refresh_token");
          }
        }
      } finally {
        if (isMounted) setIsLoading(false);
      }
    }

    initSession();

    const handleUnauthorized = (ev: Event) => {
      const detailPath = (ev as CustomEvent<{ path?: string }>).detail?.path || "";
      if (
        !detailPath.startsWith("/super-admin") &&
        !detailPath.startsWith("/customer") &&
        isMounted
      ) {
        setAccessToken(null);
        setUser(null);
      }
    };
    const handleStorageChange = (ev: StorageEvent) => {
      if (ev.key !== "lims_lab_access_token" || !isMounted) return;
      if (!ev.newValue) {
        setAccessToken(null);
        setUser(null);
        return;
      }
      setAccessToken(ev.newValue);
      void refreshProfile().catch(() => {});
    };
    if (typeof window !== "undefined") {
      window.addEventListener("lims:unauthorized", handleUnauthorized);
      window.addEventListener("storage", handleStorageChange);
    }

    return () => {
      isMounted = false;
      if (typeof window !== "undefined") {
        window.removeEventListener("lims:unauthorized", handleUnauthorized);
        window.removeEventListener("storage", handleStorageChange);
      }
    };
  }, [refreshProfile, setAccessToken]);

  const login = useCallback(
    async (credentials: { email: string; password: string }) => {
      setIsLoading(true);
      try {
        const res = await api.labLogin(credentials);
        setAccessToken(res.access_token);
        if (typeof window !== "undefined") {
          if (res.access_token) {
            sessionStorage.setItem("lims_lab_access_token", res.access_token);
            localStorage.setItem("lims_lab_access_token", res.access_token);
          }
          if (res.refresh_token) {
            sessionStorage.setItem("lims_lab_refresh_token", res.refresh_token);
            localStorage.setItem("lims_lab_refresh_token", res.refresh_token);
          }
        }
        setUser(res.user);
        setLaboratoryStatus(res.laboratory_status);
        setSubscriptionStatus(res.subscription_status);

        // Fetch lab and subscription details
        if (res.laboratory_status === "ACTIVE" && res.subscription_status === "ACTIVE") {
          await refreshProfile();
        }
      } finally {
        setIsLoading(false);
      }
    },
    [refreshProfile, setAccessToken]
  );

  const logout = useCallback(async () => {
    try {
      await api.labLogout();
    } catch {
      // Ignore network errors
    } finally {
      setAccessToken(null);
      setUser(null);
      setLaboratory(null);
      setSubscription(null);
      setLaboratoryStatus(null);
      setSubscriptionStatus(null);
      if (typeof window !== "undefined") {
        sessionStorage.removeItem("lims_lab_access_token");
        localStorage.removeItem("lims_lab_access_token");
        sessionStorage.removeItem("lims_lab_refresh_token");
        localStorage.removeItem("lims_lab_refresh_token");
      }
      router.replace("/login");
    }
  }, [router, setAccessToken]);

  const isExpired = subscriptionStatus === "EXPIRED";
  const isSuspended = laboratoryStatus === "SUSPENDED";

  return (
    <LabAuthContext.Provider
      value={{
        user,
        laboratory,
        subscription,
        laboratoryStatus,
        subscriptionStatus,
        isExpired,
        isSuspended,
        accessToken,
        isAuthenticated: !!accessToken && (!!user || isExpired || isSuspended),
        isLoading,
        login,
        logout,
        refreshProfile,
      }}
    >
      {children}
    </LabAuthContext.Provider>
  );
}

export function useOptionalLabAuth(): LabAuthContextValue | null {
  return useContext(LabAuthContext);
}

export function useLabAuth(): LabAuthContextValue {
  const context = useContext(LabAuthContext);
  if (!context) {
    throw new Error("useLabAuth must be used within a LabAuthProvider");
  }
  return context;
}
