"use client";

import { useEffect, useState } from "react";
import { Clock, RefreshCw, Save, Shield, UserCheck } from "lucide-react";
import { useLabAuth } from "@/modules/auth/LabAuthProvider";
import { LabGuard } from "@/modules/auth/LabGuard";
import { DashboardShell } from "@/components/layout/DashboardShell";
import { labNavItems } from "@/modules/lab/navigation";
import { useToast } from "@/components/ui/Toast";
import { api } from "@/services/api";
import type { LabSecurityPolicyItem } from "@lims/shared-types";

export default function LabSecurityPage() {
  const { laboratory, user, logout, isAuthenticated, isLoading: isAuthLoading } = useLabAuth();
  const { success: toastSuccess, error: toastError } = useToast();

  const [policy, setPolicy] = useState<LabSecurityPolicyItem | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [isSaving, setIsSaving] = useState(false);

  // Form Fields
  const [sessionIdleTimeout, setSessionIdleTimeout] = useState<number>(60);
  const [maxActiveSessions, setMaxActiveSessions] = useState<number>(3);
  const [invitationTtlHours, setInvitationTtlHours] = useState<number>(168);
  const [mfaEnforced, setMfaEnforced] = useState<boolean>(false);
  const [approvalRequired, setApprovalRequired] = useState<boolean>(false);

  const loadPolicy = async () => {
    try {
      setIsLoading(true);
      const res = await api.getLabSecurityPolicy();
      setPolicy(res);
      setSessionIdleTimeout(res.session_idle_timeout_minutes);
      setMaxActiveSessions(res.max_active_sessions_per_user);
      setInvitationTtlHours(res.invitation_ttl_hours);
      setMfaEnforced(res.mfa_enforced);
      setApprovalRequired(res.approval_required_for_new_users);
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

  const handleSavePolicy = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      setIsSaving(true);
      const updated = await api.updateLabSecurityPolicy({
        session_idle_timeout_minutes: sessionIdleTimeout,
        max_active_sessions_per_user: maxActiveSessions,
        invitation_ttl_hours: invitationTtlHours,
        mfa_enforced: mfaEnforced,
        approval_required_for_new_users: approvalRequired,
      });

      setPolicy(updated);
      toastSuccess("Security policy configuration updated successfully.");
    } catch (err: any) {
      toastError(err.message || "Failed to update security policy.");
    } finally {
      setIsSaving(false);
    }
  };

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
              <h2 className="text-lg font-bold text-slate-900">Facility Security Governance</h2>
              <p className="text-sm text-slate-500">
                Enforce stringent clinical and testing compliance across all tenant staff accounts.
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

          {isLoading ? (
            <div className="py-24 text-center text-sm text-slate-500">
              Loading security policy parameters...
            </div>
          ) : (
            <form onSubmit={handleSavePolicy} className="space-y-6">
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
                  <div>
                    <label className="block text-sm font-medium text-slate-700 mb-1">
                      Session Idle Timeout
                    </label>
                    <select
                      value={sessionIdleTimeout}
                      onChange={(e) => setSessionIdleTimeout(Number(e.target.value))}
                      className="w-full px-3 py-2 text-sm border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-indigo-500 bg-white"
                    >
                      <option value={15}>15 Minutes (High Compliance / Clinical)</option>
                      <option value={30}>30 Minutes</option>
                      <option value={60}>60 Minutes (Standard)</option>
                      <option value={120}>2 Hours</option>
                      <option value={240}>4 Hours</option>
                      <option value={480}>8 Hours (Full Shift)</option>
                    </select>
                    <p className="text-xs text-slate-500 mt-1">
                      Inactive user browser sessions will be automatically evicted after this
                      threshold.
                    </p>
                  </div>

                  <div>
                    <label className="block text-sm font-medium text-slate-700 mb-1">
                      Maximum Concurrent Sessions Per Staff Member
                    </label>
                    <select
                      value={maxActiveSessions}
                      onChange={(e) => setMaxActiveSessions(Number(e.target.value))}
                      className="w-full px-3 py-2 text-sm border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-indigo-500 bg-white"
                    >
                      <option value={1}>1 Session (Strict Single-Device Only)</option>
                      <option value={2}>2 Sessions</option>
                      <option value={3}>3 Sessions (Recommended: Workstation + Tablet)</option>
                      <option value={5}>5 Sessions</option>
                      <option value={10}>10 Sessions (Unrestricted)</option>
                    </select>
                    <p className="text-xs text-slate-500 mt-1">
                      Logging in from a new device evicts the oldest session when limit is reached.
                    </p>
                  </div>
                </div>
              </div>

              {/* MFA & Authentication Card */}
              <div className="bg-white rounded-xl border border-slate-200 shadow-sm p-6 space-y-6">
                <div className="border-b border-slate-100 pb-4">
                  <h3 className="text-base font-semibold text-slate-900 flex items-center gap-2">
                    <Shield className="w-5 h-5 text-indigo-600" />
                    Multi-Factor Authentication (MFA) Enforcement
                  </h3>
                  <p className="text-sm text-slate-500 mt-1">
                    Require TOTP authenticator app tokens (Google Authenticator, Microsoft
                    Authenticator) for sign in.
                  </p>
                </div>

                <div className="flex items-start justify-between p-4 rounded-lg border border-slate-200 bg-slate-50/50">
                  <div className="space-y-1 pr-6">
                    <span className="text-sm font-medium text-slate-900 block">
                      Enforce MFA for All Laboratory Personnel
                    </span>
                    <p className="text-xs text-slate-500">
                      When enabled, all employees must configure a TOTP authenticator before
                      accessing test datasheets and clinical reports.
                    </p>
                  </div>
                  <label className="relative inline-flex items-center cursor-pointer">
                    <input
                      type="checkbox"
                      checked={mfaEnforced}
                      onChange={(e) => setMfaEnforced(e.target.checked)}
                      className="sr-only peer"
                    />
                    <div className="w-11 h-6 bg-slate-300 peer-focus:outline-none rounded-full peer peer-checked:after:translate-x-full peer-checked:after:border-white after:content-[''] after:absolute after:top-[2px] after:left-[2px] after:bg-white after:border-slate-300 after:border after:rounded-full after:h-5 after:w-5 after:transition-all peer-checked:bg-indigo-600"></div>
                  </label>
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

                <div className="space-y-5">
                  <div>
                    <label className="block text-sm font-medium text-slate-700 mb-1">
                      Default Invitation Validity (TTL)
                    </label>
                    <select
                      value={invitationTtlHours}
                      onChange={(e) => setInvitationTtlHours(Number(e.target.value))}
                      className="w-full md:w-1/2 px-3 py-2 text-sm border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-indigo-500 bg-white"
                    >
                      <option value={24}>24 Hours (1 Day)</option>
                      <option value={72}>72 Hours (3 Days)</option>
                      <option value={168}>168 Hours (7 Days)</option>
                      <option value={336}>336 Hours (14 Days)</option>
                      <option value={720}>720 Hours (30 Days)</option>
                    </select>
                    <p className="text-xs text-slate-500 mt-1">
                      Invitations that are not accepted within this window automatically expire.
                    </p>
                  </div>

                  <div className="flex items-start justify-between p-4 rounded-lg border border-slate-200 bg-slate-50/50">
                    <div className="space-y-1 pr-6">
                      <span className="text-sm font-medium text-slate-900 block">
                        Require Lab Admin Approval for Newly Accepted Accounts
                      </span>
                      <p className="text-xs text-slate-500">
                        When activated, invited staff who accept their link will be placed into
                        PENDING_APPROVAL status until a Lab Admin confirms their identity.
                      </p>
                    </div>
                    <label className="relative inline-flex items-center cursor-pointer">
                      <input
                        type="checkbox"
                        checked={approvalRequired}
                        onChange={(e) => setApprovalRequired(e.target.checked)}
                        className="sr-only peer"
                      />
                      <div className="w-11 h-6 bg-slate-300 peer-focus:outline-none rounded-full peer peer-checked:after:translate-x-full peer-checked:after:border-white after:content-[''] after:absolute after:top-[2px] after:left-[2px] after:bg-white after:border-slate-300 after:border after:rounded-full after:h-5 after:w-5 after:transition-all peer-checked:bg-indigo-600"></div>
                    </label>
                  </div>
                </div>
              </div>

              {/* Submit & Status Bar */}
              <div className="flex items-center justify-between pt-2">
                <span className="text-xs text-slate-400">
                  {policy?.updated_at &&
                    `Last updated: ${new Date(policy.updated_at).toLocaleString()}`}
                </span>
                <button
                  type="submit"
                  disabled={isSaving}
                  className="inline-flex items-center gap-2 px-6 py-2.5 text-sm font-medium text-white bg-indigo-600 rounded-lg hover:bg-indigo-700 transition-colors shadow-sm disabled:opacity-50"
                >
                  {isSaving ? (
                    <>
                      <span className="w-4 h-4 border-2 border-white/20 border-t-white rounded-full animate-spin" />
                      Saving Policy...
                    </>
                  ) : (
                    <>
                      <Save className="w-4 h-4" />
                      Save Security Policy
                    </>
                  )}
                </button>
              </div>
            </form>
          )}
        </div>
      </DashboardShell>
    </LabGuard>
  );
}
