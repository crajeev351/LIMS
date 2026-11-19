"use client";

import { useEffect, useState } from "react";
import { CheckCircle2, Clock, Lock, RefreshCw, ShieldCheck, UserCheck } from "lucide-react";
import { useLabAuth } from "@/modules/auth/LabAuthProvider";
import { LabGuard } from "@/modules/auth/LabGuard";
import { DashboardShell } from "@/components/layout/DashboardShell";
import { labNavItems } from "@/modules/lab/navigation";
import { useToast } from "@/components/ui/Toast";
import { api } from "@/services/api";
import type { LabSecurityPolicyItem } from "@lims/shared-types";

export default function LabSecurityPage() {
  const { laboratory, user, logout, isAuthenticated, isLoading: isAuthLoading } = useLabAuth();
  const { error: toastError } = useToast();

  const [policy, setPolicy] = useState<LabSecurityPolicyItem | null>(null);
  const [isLoading, setIsLoading] = useState(true);

  const loadPolicy = async () => {
    try {
      setIsLoading(true);
      const res = await api.getLabSecurityPolicy();
      setPolicy(res);
    } catch (err: any) {
      toastError(err.message || "Failed to load laboratory security policy.");
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    if (!isAuthLoading && isAuthenticated) {
      loadPolicy();
    }
  }, [isAuthLoading, isAuthenticated]);

  return (
    <LabGuard>
      <DashboardShell
        portalType="lab"
        portalTitle={laboratory?.name || "Laboratory Admin"}
        navItems={labNavItems}
        userFullName={user?.fullName}
        userEmail={user?.email}
        userRole={user?.role}
        onLogout={logout}
      >
        <div className="max-w-4xl mx-auto space-y-6">
          <div className="flex items-center justify-between">
            <div>
              <div className="flex items-center gap-2">
                <h2 className="text-lg font-bold text-slate-900">Facility Security Governance</h2>
                <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-xs font-semibold bg-emerald-50 text-emerald-700 border border-emerald-200">
                  <Lock className="w-3 h-3" /> Hardcoded System Policy
                </span>
              </div>
              <p className="text-sm text-slate-500 mt-1">
                Security parameters and session controls are hardcoded and centrally governed under
                NABL ISO/IEC 17025 compliance.
              </p>
            </div>
            <button
              onClick={loadPolicy}
              disabled={isLoading}
              className="p-2 text-slate-600 hover:text-slate-900 border border-slate-300 rounded-lg hover:bg-slate-50 transition-colors"
              title="Reload Policy"
            >
              <RefreshCw className={`w-4 h-4 ${isLoading ? "animate-spin" : ""}`} />
            </button>
          </div>

          <div className="p-4 rounded-xl border border-blue-200 bg-blue-50/70 text-blue-900 text-xs flex items-start gap-3">
            <Lock className="w-4 h-4 text-blue-600 shrink-0 mt-0.5" />
            <div className="space-y-1">
              <span className="font-semibold block">Centrally Enforced Governance</span>
              <p className="text-blue-700 leading-relaxed">
                All laboratory security configurations (session lifecycle, concurrent device logins,
                administrator MFA, and invitation token validity) are locked and enforced by
                enterprise policy. Manual overrides are disabled.
              </p>
            </div>
          </div>

          {isLoading ? (
            <div className="py-24 text-center text-sm text-slate-500">
              Loading security policy parameters...
            </div>
          ) : (
            <div className="space-y-6">
              {/* Session Control Card */}
              <div className="bg-white rounded-xl border border-slate-200 shadow-sm p-6 space-y-6">
                <div className="border-b border-slate-100 pb-4">
                  <h3 className="text-base font-semibold text-slate-900 flex items-center gap-2">
                    <Clock className="w-5 h-5 text-indigo-600" />
                    Session Lifecycle & Device Limits
                  </h3>
                  <p className="text-sm text-slate-500 mt-1">
                    Control how long user sessions remain active before requiring re-authentication.
                  </p>
                </div>

                <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
                  <div className="p-4 rounded-lg border border-slate-200 bg-slate-50/60">
                    <div className="flex items-center justify-between mb-1">
                      <span className="text-xs font-semibold text-slate-500 uppercase tracking-wider">
                        Session Idle Timeout
                      </span>
                      <span className="inline-flex items-center gap-1 text-[11px] font-medium px-2 py-0.5 rounded-full bg-slate-200/80 text-slate-700">
                        <Lock className="w-3 h-3 text-slate-500" /> Hardcoded
                      </span>
                    </div>
                    <div className="text-base font-bold text-slate-900 mt-1">
                      Never (Persistent Session)
                    </div>
                    <p className="text-xs text-slate-500 mt-2">
                      User browser sessions remain active continuously without automatic idle
                      eviction.
                    </p>
                  </div>

                  <div className="p-4 rounded-lg border border-slate-200 bg-slate-50/60">
                    <div className="flex items-center justify-between mb-1">
                      <span className="text-xs font-semibold text-slate-500 uppercase tracking-wider">
                        Maximum Concurrent Sessions
                      </span>
                      <span className="inline-flex items-center gap-1 text-[11px] font-medium px-2 py-0.5 rounded-full bg-slate-200/80 text-slate-700">
                        <Lock className="w-3 h-3 text-slate-500" /> Hardcoded
                      </span>
                    </div>
                    <div className="text-base font-bold text-slate-900 mt-1">
                      5 Sessions Per Staff Member
                    </div>
                    <p className="text-xs text-slate-500 mt-2">
                      Logging in from a 6th device automatically evicts the oldest active session.
                    </p>
                  </div>
                </div>
              </div>

              {/* MFA & Authentication Card */}
              <div className="bg-white rounded-xl border border-slate-200 shadow-sm p-6 space-y-6">
                <div className="border-b border-slate-100 pb-4">
                  <h3 className="text-base font-semibold text-slate-900 flex items-center gap-2">
                    <ShieldCheck className="w-5 h-5 text-indigo-600" />
                    Multi-Factor Authentication (MFA) Enforcement
                  </h3>
                  <p className="text-sm text-slate-500 mt-1">
                    Require TOTP authenticator app tokens (Google Authenticator, Microsoft
                    Authenticator) for sign in.
                  </p>
                </div>

                <div className="p-4 rounded-lg border border-indigo-100 bg-indigo-50/40 flex items-start justify-between">
                  <div className="space-y-1 pr-6">
                    <div className="flex items-center gap-2">
                      <span className="text-sm font-semibold text-slate-900 block">
                        Administrator Multi-Factor Authentication
                      </span>
                      <span className="inline-flex items-center gap-1 text-[11px] font-semibold px-2 py-0.5 rounded-full bg-emerald-100 text-emerald-800">
                        <CheckCircle2 className="w-3 h-3 text-emerald-600" /> Enforced
                      </span>
                    </div>
                    <p className="text-xs text-slate-600 mt-1 leading-relaxed">
                      MFA setup is hardcoded and mandatory for all Laboratory Administrator logins (
                      <code className="px-1 py-0.5 rounded bg-indigo-100 text-indigo-800 font-mono text-[11px]">
                        LAB_ADMIN
                      </code>
                      ).
                    </p>
                  </div>
                  <div className="shrink-0 pt-1">
                    <span className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold bg-white border border-indigo-200 text-indigo-700 shadow-xs">
                      <Lock className="w-3.5 h-3.5" /> Locked
                    </span>
                  </div>
                </div>
              </div>

              {/* Onboarding & Invitations Policy Card */}
              <div className="bg-white rounded-xl border border-slate-200 shadow-sm p-6 space-y-6">
                <div className="border-b border-slate-100 pb-4">
                  <h3 className="text-base font-semibold text-slate-900 flex items-center gap-2">
                    <UserCheck className="w-5 h-5 text-indigo-600" />
                    Employee Onboarding & Registration Gates
                  </h3>
                  <p className="text-sm text-slate-500 mt-1">
                    Configure invitation token longevity and registration approval workflows.
                  </p>
                </div>

                <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
                  <div className="p-4 rounded-lg border border-slate-200 bg-slate-50/60">
                    <div className="flex items-center justify-between mb-1">
                      <span className="text-xs font-semibold text-slate-500 uppercase tracking-wider">
                        Default Invitation Validity (TTL)
                      </span>
                      <span className="inline-flex items-center gap-1 text-[11px] font-medium px-2 py-0.5 rounded-full bg-slate-200/80 text-slate-700">
                        <Lock className="w-3 h-3 text-slate-500" /> Hardcoded
                      </span>
                    </div>
                    <div className="text-base font-bold text-slate-900 mt-1">24 Hours (1 Day)</div>
                    <p className="text-xs text-slate-500 mt-2">
                      Invitations that are not accepted within 24 hours automatically expire.
                    </p>
                  </div>

                  <div className="p-4 rounded-lg border border-slate-200 bg-slate-50/60">
                    <div className="flex items-center justify-between mb-1">
                      <span className="text-xs font-semibold text-slate-500 uppercase tracking-wider">
                        New Account Activation Gate
                      </span>
                      <span className="inline-flex items-center gap-1 text-[11px] font-semibold px-2 py-0.5 rounded-full bg-emerald-100 text-emerald-800">
                        <CheckCircle2 className="w-3 h-3 text-emerald-600" /> Enforced
                      </span>
                    </div>
                    <div className="text-base font-bold text-slate-900 mt-1">
                      Lab Admin Approval Required
                    </div>
                    <p className="text-xs text-slate-500 mt-2">
                      Invited staff who accept their link remain in pending verification until
                      confirmed by a Lab Admin.
                    </p>
                  </div>
                </div>
              </div>

              {/* Status Bar */}
              <div className="flex items-center justify-between pt-2 text-xs text-slate-400">
                <span>
                  {policy?.updated_at &&
                    `Last synchronized: ${new Date(policy.updated_at).toLocaleString()}`}
                </span>
                <span className="flex items-center gap-1 text-slate-500">
                  <Lock className="w-3.5 h-3.5" /> All security settings are hardcoded and
                  tamper-proof.
                </span>
              </div>
            </div>
          )}
        </div>
      </DashboardShell>
    </LabGuard>
  );
}
