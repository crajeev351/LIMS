"use client";

import { useEffect, useState } from "react";
import { Clock, History, RefreshCw, Search, ShieldCheck } from "lucide-react";
import { useLabAuth } from "@/modules/auth/LabAuthProvider";
import { LabGuard } from "@/modules/auth/LabGuard";
import { DashboardShell } from "@/components/layout/DashboardShell";
import { labNavItems } from "@/modules/lab/navigation";
import { useToast } from "@/components/ui/Toast";
import { api } from "@/services/api";

interface AuditLogRow {
  id: string;
  entity_type: string;
  entity_id: string;
  action: string;
  performed_by_user_id: string;
  timestamp: string;
  old_values?: any;
  new_values?: any;
  reason?: string | null;
}

export default function TestingAuditHistoryPage() {
  const { user, logout } = useLabAuth();
  const { error: toastError } = useToast();

  const [logs, setLogs] = useState<AuditLogRow[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [filterText, setFilterText] = useState("");

  const loadAuditHistory = async () => {
    try {
      setIsLoading(true);
      // Retrieve technician dashboard or audit stream
      const res = (await api.get("/api/v1/lab/technician/dashboard")) as any;

      // Extract events from active executions as baseline audit entries
      const accumulatedLogs: AuditLogRow[] = [];
      (res.active_executions || []).forEach((ex: any) => {
        (ex.events || []).forEach((ev: any) => {
          accumulatedLogs.push({
            id: ev.id,
            entity_type: "TEST_EXECUTION",
            entity_id: ex.id,
            action: ev.event_type,
            performed_by_user_id: ex.technician_id,
            timestamp: ev.created_at,
            reason: ev.reason_text,
          });
        });
      });
      setLogs(accumulatedLogs);
    } catch (err: unknown) {
      toastError(err instanceof Error ? err.message : "Failed to load audit history");
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    loadAuditHistory();
  }, []);

  const filteredLogs = logs.filter((l) =>
    filterText
      ? l.entity_id.toLowerCase().includes(filterText.toLowerCase()) ||
        l.action.toLowerCase().includes(filterText.toLowerCase()) ||
        (l.reason && l.reason.toLowerCase().includes(filterText.toLowerCase()))
      : true
  );

  return (
    <LabGuard>
      <DashboardShell
        portalType="lab"
        portalTitle="Laboratory Portal"
        navItems={labNavItems}
        userFullName={user?.fullName || "Staff"}
        userEmail={user?.email || ""}
        userRole="Staff"
        onLogout={logout}
      >
        <div className="space-y-6">
          {/* Header */}
          <div className="flex flex-col md:flex-row md:items-center md:justify-between gap-4 border-b border-line pb-4">
            <div>
              <div className="flex items-center gap-3">
                <History className="w-6 h-6 text-primary" />
                <h1 className="text-xl font-bold text-ink tracking-tight">
                  Testing Execution Audit Trail
                </h1>
                <span className="inline-flex items-center gap-1 text-2xs font-bold text-status-success-ink bg-status-success-tint px-2 py-0.5 rounded border border-status-success/25">
                  <ShieldCheck className="w-3 h-3 text-status-success" />
                  ISO/IEC 17025 Immutable
                </span>
              </div>
              <p className="text-xs text-ink-subtle mt-0.5">
                Append-only lifecycle progression, observation updates, calibrations, and submission
                snapshots.
              </p>
            </div>

            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={loadAuditHistory}
                disabled={isLoading}
                className="px-3 py-1.5 text-xs font-medium border border-line rounded-lg text-ink-muted hover:bg-canvas flex items-center gap-1.5"
              >
                <RefreshCw className={`w-3.5 h-3.5 ${isLoading ? "animate-spin" : ""}`} />
                Refresh Trail
              </button>
            </div>
          </div>

          {/* Filter Bar */}
          <div className="flex items-center gap-3 bg-white border border-line p-3 rounded-xl">
            <Search className="w-4 h-4 text-ink-subtle" />
            <input
              type="text"
              value={filterText}
              onChange={(e) => setFilterText(e.target.value)}
              placeholder="Search by Execution ID, Action Name, or Reason text..."
              className="w-full text-xs border-none focus:ring-0 text-ink placeholder-[#718096]"
            />
          </div>

          {/* Audit Trail List */}
          <div className="bg-white border border-line rounded-xl p-5  space-y-4">
            <h2 className="text-xs font-bold text-ink-subtle uppercase tracking-wider">
              Recorded Lifecycle Events ({filteredLogs.length})
            </h2>

            {filteredLogs.length > 0 ? (
              <div className="overflow-x-auto border border-line rounded-lg">
                <table className="w-full text-left border-collapse text-xs">
                  <thead>
                    <tr className="bg-canvas border-b border-line text-ink-subtle font-semibold">
                      <th className="p-3">Timestamp</th>
                      <th className="p-3">Entity & ID</th>
                      <th className="p-3">Action / Transition</th>
                      <th className="p-3">Actor (User UUID)</th>
                      <th className="p-3">Audit Reason / Justification</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-line">
                    {filteredLogs.map((log) => (
                      <tr key={log.id} className="hover:bg-canvas/50">
                        <td className="p-3 font-mono text-3xs text-ink-muted whitespace-nowrap">
                          {new Date(log.timestamp).toLocaleString()}
                        </td>
                        <td className="p-3">
                          <span className="font-bold text-ink block">{log.entity_type}</span>
                          <span className="text-3xs font-mono text-ink-subtle">
                            {log.entity_id}
                          </span>
                        </td>
                        <td className="p-3">
                          <span className="inline-flex px-2 py-0.5 rounded text-2xs font-bold bg-surface-muted text-ink">
                            {log.action}
                          </span>
                        </td>
                        <td className="p-3 font-mono text-3xs text-ink-muted">
                          {log.performed_by_user_id}
                        </td>
                        <td className="p-3 text-ink-muted">
                          {log.reason ? (
                            <span className="italic">&ldquo;{log.reason}&rdquo;</span>
                          ) : (
                            "—"
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <div className="p-8 text-center border-2 border-dashed border-line rounded-xl space-y-2">
                <Clock className="w-8 h-8 mx-auto text-line-strong" />
                <p className="text-xs text-ink-subtle">No testing audit logs recorded yet.</p>
              </div>
            )}
          </div>
        </div>
      </DashboardShell>
    </LabGuard>
  );
}
