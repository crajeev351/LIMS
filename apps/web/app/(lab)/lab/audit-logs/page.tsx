"use client";

import { useEffect, useState } from "react";
import { ChevronLeft, ChevronRight, History, Info, RefreshCw, Shield, X } from "lucide-react";
import { useLabAuth } from "@/modules/auth/LabAuthProvider";
import { LabGuard } from "@/modules/auth/LabGuard";
import { DashboardShell } from "@/components/layout/DashboardShell";
import { labNavItems } from "@/modules/lab/navigation";
import { useToast } from "@/components/ui/Toast";
import { api } from "@/services/api";
import type { LabActivityLogItem, LabAuditLogItem } from "@lims/shared-types";

export default function LabAuditLogsPage() {
  const { laboratory, user, logout, isAuthenticated, isLoading: isAuthLoading } = useLabAuth();
  const { error: toastError } = useToast();

  const [activeTab, setActiveTab] = useState<"access" | "activity">("access");

  // Access Logs State
  const [accessLogs, setAccessLogs] = useState<LabAuditLogItem[]>([]);
  const [accessTotal, setAccessTotal] = useState(0);
  const [accessPage, setAccessPage] = useState(1);
  const [accessEventType, setAccessEventType] = useState("");

  // Activity Logs State
  const [activityLogs, setActivityLogs] = useState<LabActivityLogItem[]>([]);
  const [activityTotal, setActivityTotal] = useState(0);
  const [activityPage, setActivityPage] = useState(1);
  const [activityEventType, setActivityEventType] = useState("");

  const [isLoading, setIsLoading] = useState(true);
  const [selectedDetails, setSelectedDetails] = useState<Record<string, unknown> | null>(null);

  const PAGE_SIZE = 15;

  const loadAccessLogs = async () => {
    try {
      setIsLoading(true);
      const res = await api.getLabAuditLogs({
        page: accessPage,
        page_size: PAGE_SIZE,
        event_type: accessEventType || undefined,
      });
      setAccessLogs(res.items || []);
      setAccessTotal(res.total || 0);
    } catch (err: any) {
      toastError(err.message || "Failed to load access audit trail.");
    } finally {
      setIsLoading(false);
    }
  };

  const loadActivityLogs = async () => {
    try {
      setIsLoading(true);
      const res = await api.getLabActivityLogs({
        page: activityPage,
        page_size: PAGE_SIZE,
        event_type: activityEventType || undefined,
      });
      setActivityLogs(res.items || []);
      setActivityTotal(res.total || 0);
    } catch (err: any) {
      toastError(err.message || "Failed to load staff activity trail.");
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    if (isAuthLoading || !isAuthenticated) return;
    if (activeTab === "access") {
      loadAccessLogs();
    } else {
      loadActivityLogs();
    }
  }, [
    isAuthLoading,
    isAuthenticated,
    activeTab,
    accessPage,
    accessEventType,
    activityPage,
    activityEventType,
  ]);

  const totalPages =
    Math.ceil((activeTab === "access" ? accessTotal : activityTotal) / PAGE_SIZE) || 1;

  const currentPage = activeTab === "access" ? accessPage : activityPage;

  const handleNextPage = () => {
    if (currentPage < totalPages) {
      if (activeTab === "access") setAccessPage((p) => p + 1);
      else setActivityPage((p) => p + 1);
    }
  };

  const handlePrevPage = () => {
    if (currentPage > 1) {
      if (activeTab === "access") setAccessPage((p) => p - 1);
      else setActivityPage((p) => p - 1);
    }
  };

  const getEventBadgeColor = (type: string) => {
    if (type.includes("LOGIN") || type.includes("SUCCESS"))
      return "bg-emerald-50 text-emerald-700 border-emerald-200";
    if (type.includes("FAIL") || type.includes("DENIED") || type.includes("REVOKE"))
      return "bg-rose-50 text-rose-700 border-rose-200";
    if (type.includes("UPDATE") || type.includes("CHANGE"))
      return "bg-amber-50 text-amber-700 border-amber-200";
    return "bg-slate-50 text-slate-700 border-slate-200";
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
        <div className="space-y-6">
          {/* Tabs and Actions Header */}
          <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4 border-b border-slate-200 pb-4">
            <div className="flex items-center gap-2">
              <button
                onClick={() => setActiveTab("access")}
                className={`px-4 py-2 text-sm font-medium rounded-lg transition-colors flex items-center gap-2 ${
                  activeTab === "access"
                    ? "bg-indigo-600 text-white shadow-sm"
                    : "text-slate-600 hover:text-slate-900 hover:bg-slate-100"
                }`}
              >
                <Shield className="w-4 h-4" />
                Access & Security Trail ({accessTotal})
              </button>
              <button
                onClick={() => setActiveTab("activity")}
                className={`px-4 py-2 text-sm font-medium rounded-lg transition-colors flex items-center gap-2 ${
                  activeTab === "activity"
                    ? "bg-indigo-600 text-white shadow-sm"
                    : "text-slate-600 hover:text-slate-900 hover:bg-slate-100"
                }`}
              >
                <History className="w-4 h-4" />
                Staff Operations Trail ({activityTotal})
              </button>
            </div>

            <div className="flex items-center gap-3">
              {activeTab === "access" ? (
                <select
                  value={accessEventType}
                  onChange={(e) => {
                    setAccessEventType(e.target.value);
                    setAccessPage(1);
                  }}
                  className="px-3 py-1.5 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-indigo-500 bg-white"
                >
                  <option value="">All Security Events</option>
                  <option value="USER_LOGIN">User Logins</option>
                  <option value="USER_LOGOUT">User Logouts</option>
                  <option value="SESSION_REVOKED">Session Revocations</option>
                  <option value="ROLE_ASSIGNED">Role Modifications</option>
                  <option value="STATUS_CHANGED">Status Changes</option>
                  <option value="MFA_ENABLED">MFA Configuration</option>
                </select>
              ) : (
                <select
                  value={activityEventType}
                  onChange={(e) => {
                    setActivityEventType(e.target.value);
                    setActivityPage(1);
                  }}
                  className="px-3 py-1.5 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-indigo-500 bg-white"
                >
                  <option value="">All Operational Activities</option>
                  <option value="PROFILE_UPDATED">Profile Updates</option>
                  <option value="INVITATION_SENT">Invitations Sent</option>
                  <option value="SECTION_ASSIGNED">Section Assignments</option>
                  <option value="PASSWORD_RESET_REQUESTED">Password Reset Requests</option>
                </select>
              )}

              <button
                onClick={activeTab === "access" ? loadAccessLogs : loadActivityLogs}
                disabled={isLoading}
                className="p-2 text-slate-600 hover:text-slate-900 border border-slate-300 rounded-lg hover:bg-slate-50 transition-colors"
                title="Refresh Logs"
              >
                <RefreshCw className={`w-4 h-4 ${isLoading ? "animate-spin" : ""}`} />
              </button>
            </div>
          </div>

          {/* Logs Table */}
          <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
            {isLoading ? (
              <div className="py-24 text-center text-sm text-slate-500">
                Loading compliance audit entries...
              </div>
            ) : activeTab === "access" ? (
              accessLogs.length === 0 ? (
                <div className="py-20 text-center text-sm text-slate-500">
                  No access audit events recorded matching criteria.
                </div>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-sm text-slate-600">
                    <thead className="bg-slate-50 text-xs uppercase font-semibold text-slate-500 border-b border-slate-200">
                      <tr>
                        <th className="px-6 py-3">Timestamp</th>
                        <th className="px-6 py-3">Event Type</th>
                        <th className="px-6 py-3">Actor</th>
                        <th className="px-6 py-3">Target Employee</th>
                        <th className="px-6 py-3">IP Address</th>
                        <th className="px-6 py-3 text-right">Details</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {accessLogs.map((log) => (
                        <tr key={log.id} className="hover:bg-slate-50/50">
                          <td className="px-6 py-3.5 whitespace-nowrap text-xs text-slate-500 font-mono">
                            {new Date(log.created_at).toLocaleString()}
                          </td>
                          <td className="px-6 py-3.5 whitespace-nowrap">
                            <span
                              className={`inline-block text-[11px] font-semibold px-2 py-0.5 rounded border uppercase tracking-wider ${getEventBadgeColor(
                                log.event_type
                              )}`}
                            >
                              {log.event_type}
                            </span>
                          </td>
                          <td className="px-6 py-3.5 whitespace-nowrap font-medium text-slate-900">
                            {log.actor_name || "System"}
                          </td>
                          <td className="px-6 py-3.5 whitespace-nowrap text-slate-700">
                            {log.target_user_name || "—"}
                          </td>
                          <td className="px-6 py-3.5 whitespace-nowrap text-xs font-mono text-slate-500">
                            {log.ip_address || "Internal / Local"}
                          </td>
                          <td className="px-6 py-3.5 whitespace-nowrap text-right">
                            {log.details && Object.keys(log.details).length > 0 ? (
                              <button
                                onClick={() =>
                                  setSelectedDetails(log.details as Record<string, unknown>)
                                }
                                className="text-xs font-medium text-indigo-600 hover:text-indigo-800"
                              >
                                View Context
                              </button>
                            ) : (
                              <span className="text-xs text-slate-400">—</span>
                            )}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )
            ) : activityLogs.length === 0 ? (
              <div className="py-20 text-center text-sm text-slate-500">
                No staff activity logs recorded matching criteria.
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-sm text-slate-600">
                  <thead className="bg-slate-50 text-xs uppercase font-semibold text-slate-500 border-b border-slate-200">
                    <tr>
                      <th className="px-6 py-3">Timestamp</th>
                      <th className="px-6 py-3">Staff Member</th>
                      <th className="px-6 py-3">Event Type</th>
                      <th className="px-6 py-3">Description</th>
                      <th className="px-6 py-3">IP Address</th>
                      <th className="px-6 py-3 text-right">Details</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {activityLogs.map((log) => (
                      <tr key={log.id} className="hover:bg-slate-50/50">
                        <td className="px-6 py-3.5 whitespace-nowrap text-xs text-slate-500 font-mono">
                          {new Date(log.created_at).toLocaleString()}
                        </td>
                        <td className="px-6 py-3.5 whitespace-nowrap font-medium text-slate-900">
                          {log.user_name}
                        </td>
                        <td className="px-6 py-3.5 whitespace-nowrap">
                          <span
                            className={`inline-block text-[11px] font-semibold px-2 py-0.5 rounded border uppercase tracking-wider ${getEventBadgeColor(
                              log.event_type
                            )}`}
                          >
                            {log.event_type}
                          </span>
                        </td>
                        <td className="px-6 py-3.5 text-slate-700 max-w-md truncate">
                          {log.description}
                        </td>
                        <td className="px-6 py-3.5 whitespace-nowrap text-xs font-mono text-slate-500">
                          {log.ip_address || "Internal / Local"}
                        </td>
                        <td className="px-6 py-3.5 whitespace-nowrap text-right">
                          {log.details && Object.keys(log.details).length > 0 ? (
                            <button
                              onClick={() =>
                                setSelectedDetails(log.details as Record<string, unknown>)
                              }
                              className="text-xs font-medium text-indigo-600 hover:text-indigo-800"
                            >
                              View Context
                            </button>
                          ) : (
                            <span className="text-xs text-slate-400">—</span>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}

            {/* Pagination Controls */}
            <div className="p-4 border-t border-slate-200 bg-slate-50/50 flex items-center justify-between text-xs text-slate-500">
              <span>
                Showing Page {currentPage} of {totalPages} (Total:{" "}
                {activeTab === "access" ? accessTotal : activityTotal} records)
              </span>

              <div className="flex items-center gap-2">
                <button
                  onClick={handlePrevPage}
                  disabled={currentPage <= 1 || isLoading}
                  className="inline-flex items-center gap-1 px-3 py-1.5 border border-slate-300 rounded-md bg-white hover:bg-slate-50 disabled:opacity-50 disabled:cursor-not-allowed transition-colors"
                >
                  <ChevronLeft className="w-3.5 h-3.5" /> Previous
                </button>
                <button
                  onClick={handleNextPage}
                  disabled={currentPage >= totalPages || isLoading}
                  className="inline-flex items-center gap-1 px-3 py-1.5 border border-slate-300 rounded-md bg-white hover:bg-slate-50 disabled:opacity-50 disabled:cursor-not-allowed transition-colors"
                >
                  Next <ChevronRight className="w-3.5 h-3.5" />
                </button>
              </div>
            </div>
          </div>
        </div>

        {/* Details Viewer Modal */}
        {selectedDetails && (
          <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-900/50 backdrop-blur-sm">
            <div className="bg-white rounded-xl shadow-xl border border-slate-200 max-w-lg w-full p-6 space-y-4">
              <div className="flex items-center justify-between border-b border-slate-100 pb-3">
                <h3 className="text-base font-semibold text-slate-900 flex items-center gap-2">
                  <Info className="w-4 h-4 text-indigo-600" />
                  Audit Context & Metadata
                </h3>
                <button
                  onClick={() => setSelectedDetails(null)}
                  className="text-slate-400 hover:text-slate-600"
                >
                  <X className="w-5 h-5" />
                </button>
              </div>

              <div className="bg-slate-900 rounded-lg p-4 font-mono text-xs text-emerald-400 overflow-x-auto max-h-80">
                <pre>{JSON.stringify(selectedDetails, null, 2)}</pre>
              </div>

              <div className="flex justify-end pt-2">
                <button
                  onClick={() => setSelectedDetails(null)}
                  className="px-4 py-2 text-sm text-slate-700 bg-slate-100 hover:bg-slate-200 rounded-lg transition-colors"
                >
                  Close
                </button>
              </div>
            </div>
          </div>
        )}
      </DashboardShell>
    </LabGuard>
  );
}
