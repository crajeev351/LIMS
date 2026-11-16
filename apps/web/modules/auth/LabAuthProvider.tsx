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
      setUser(me.user);
      setLaboratory(me.laboratory);
      setSubscription(me.subscription);
      setLaboratoryStatus(me.laboratory?.status || "ACTIVE");
      setSubscriptionStatus(me.subscription?.status || "ACTIVE");
    } catch (err: any) {
      if (err?.code === "SUBSCRIPTION_EXPIRED" || err?.message?.includes("expired")) {
        setSubscriptionStatus("EXPIRED");
        if (err?.details?.laboratory) setLaboratory(err.details.laboratory);
      } else if (err?.code === "LAB_SUSPENDED" || err?.message?.includes("suspended")) {
        setLaboratoryStatus("SUSPENDED");
        if (err?.details?.laboratory) setLaboratory(err.details.laboratory);
      }
    }
  }, []);

  // Initialize session on mount
  useEffect(() => {
    let isMounted = true;

    async function initSession() {
      try {
        let existingToken = api.getAccessToken();
        if (!existingToken && typeof window !== "undefined") {
          existingToken =
            sessionStorage.getItem("lims_lab_access_token") ||
            localStorage.getItem("lims_lab_access_token");
          if (existingToken) api.setAccessToken(existingToken);
        }

        if (existingToken) {
          try {
            setAccessToken(existingToken);
            await refreshProfile();
            if (isMounted) {
              setIsLoading(false);
              return;
            }
          } catch {
            // Token might be expired, fallback to refresh
          }
        }

        const refreshRes = await api.labRefreshToken();
        if (refreshRes && refreshRes.access_token) {
          if (!isMounted) return;
          setAccessToken(refreshRes.access_token);
          if (typeof window !== "undefined") {
            sessionStorage.setItem("lims_lab_access_token", refreshRes.access_token);
            localStorage.setItem("lims_lab_access_token", refreshRes.access_token);
          }
          await refreshProfile();
        }
      } catch {
        if (isMounted) {
          setAccessToken(null);
          setUser(null);
          if (typeof window !== "undefined") {
            sessionStorage.removeItem("lims_lab_access_token");
            localStorage.removeItem("lims_lab_access_token");
          }
        }
      } finally {
        if (isMounted) setIsLoading(false);
      }
    }

    initSession();

    return () => {
      isMounted = false;
    };
  }, [refreshProfile, setAccessToken]);

  const login = useCallback(
    async (credentials: { email: string; password: string }) => {
      setIsLoading(true);
      try {
        const res = await api.labLogin(credentials);
        setAccessToken(res.access_token);
        if (typeof window !== "undefined" && res.access_token) {
          sessionStorage.setItem("lims_lab_access_token", res.access_token);
          localStorage.setItem("lims_lab_access_token", res.access_token);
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

export function useLabAuth(): LabAuthContextValue {
  const context = useContext(LabAuthContext);
  if (!context) {
    throw new Error("useLabAuth must be used within a LabAuthProvider");
  }
  return context;
}
