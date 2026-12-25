"use client";

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Clock, Code2, Fingerprint, Globe, RefreshCw, Search, User, X } from "lucide-react";
import { api } from "@/services/api";
import { useSuperAdminAuth } from "@/modules/auth/SuperAdminAuthProvider";
import { SuperAdminGuard } from "@/modules/auth/SuperAdminGuard";
import { DashboardShell } from "@/components/layout/DashboardShell";
import { superAdminNavItems } from "@/modules/super-admin/navigation";
import { DataTable, type Column } from "@/components/ui/DataTable";
import type { AuditLogItem } from "@lims/shared-types";

export default function AuditLogsPage() {
  const { admin, logout } = useSuperAdminAuth();

  const [search, setSearch] = useState("");
  const [entityFilter, setEntityFilter] = useState("ALL");
  const [fromDate, setFromDate] = useState("");
  const [toDate, setToDate] = useState("");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(10);

  // Inspector modal state
  const [inspectTarget, setInspectTarget] = useState<AuditLogItem | null>(null);

  const {
    data: auditData,
    isLoading,
    refetch,
    isFetching,
  } = useQuery({
    queryKey: [
      "super-admin",
      "audit-logs",
      { search, entityFilter, fromDate, toDate, page, pageSize },
    ],
    queryFn: () =>
      api.getAuditLogs({
        search: search.trim() || undefined,
        entity_type: entityFilter !== "ALL" ? entityFilter : undefined,
        from_date: fromDate || undefined,
        to_date: toDate || undefined,
        page,
        page_size: pageSize,
      }),
  });

  const getActionBadgeColor = (action: string) => {
    if (action.includes("DELETE") || action.includes("SUSPEND") || action.includes("REVOKE")) {
      return "bg-status-error/10 text-status-error border-status-error/30";
    }
    if (
      action.includes("CREATE") ||
      action.includes("REACTIVATE") ||
      action.includes("RENEW") ||
      action.includes("VERIFY")
    ) {
      return "bg-status-success/10 text-status-success-ink border-status-success/30";
    }
    if (action.includes("UPDATE") || action.includes("ADJUST")) {
      return "bg-signal-yellow/15 text-status-warning-ink border-signal-yellow/40";
    }
    return "bg-surface-muted text-ink border-line";
  };

  const columns: Column<AuditLogItem>[] = [
    {
      key: "created_at",
      header: "Timestamp",
      sortable: true,
      render: (log) => (
        <div className="text-xs text-ink-subtle flex items-center gap-1.5 whitespace-nowrap">
          <Clock className="w-3.5 h-3.5 text-ink-subtle" />
          {new Date(log.created_at).toLocaleDateString("en-IN", {
            day: "2-digit",
            month: "short",
            year: "numeric",
            hour: "2-digit",
            minute: "2-digit",
            second: "2-digit",
          })}
        </div>
      ),
    },
    {
      key: "action",
      header: "Action",
      sortable: true,
      render: (log) => (
        <span
          className={`inline-flex items-center px-2 py-0.5 rounded-md text-[11px] font-mono font-bold border ${getActionBadgeColor(
            log.action
          )}`}
        >
          {log.action}
        </span>
      ),
    },
    {
      key: "actor_email",
      header: "Actor (Initiator)",
      render: (log) => (
        <div>
          <div className="font-semibold text-ink text-xs flex items-center gap-1.5">
            <User className="w-3 h-3 text-ink-subtle" />
            <span>{log.actor_email || "System Service"}</span>
          </div>
          <div className="text-[11px] text-ink-subtle mt-0.5">
            Type: {log.actor_type || "SYSTEM"}
          </div>
        </div>
      ),
    },
    {
      key: "entity_type",
      header: "Target Entity",
      render: (log) => (
        <div>
          <div className="font-semibold text-ink text-xs">{log.entity_type}</div>
          <div className="font-mono text-[11px] text-ink-subtle mt-0.5">
            ID: {log.entity_id?.slice(0, 10)}...
          </div>
        </div>
      ),
    },
    {
      key: "laboratory_name",
      header: "Laboratory",
      render: (log) => (
        <span className="text-xs text-ink">{log.laboratory_name || "Platform-level"}</span>
      ),
    },
    {
      key: "ip_address",
      header: "Network IP",
      render: (log) => (
        <div className="text-xs font-mono text-ink-subtle flex items-center gap-1">
          <Globe className="w-3 h-3 text-ink-subtle" />
          <span>{log.ip_address || "127.0.0.1"}</span>
        </div>
      ),
    },
    {
      key: "id",
      header: "Payload",
      render: (log) => (
        <button
          onClick={() => setInspectTarget(log)}
          className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-xs font-medium text-ink-subtle hover:text-ink hover:bg-surface-muted transition border border-line"
        >
          <Code2 className="w-3.5 h-3.5 text-ink-subtle" />
          <span>Inspect</span>
        </button>
      ),
    },
  ];

  return (
    <SuperAdminGuard>
      <DashboardShell
        portalType="super-admin"
        portalTitle="Platform Super Admin"
        navItems={superAdminNavItems}
        userFullName={admin?.fullName}
        userEmail={admin?.email}
        userRole={admin?.role}
        onLogout={logout}
      >
        <div className="space-y-6">
          {/* Header */}
          <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
            <div>
              <div className="flex items-center gap-2">
                <span className="px-2.5 py-0.5 rounded-full text-[11px] font-semibold bg-status-success/15 text-status-success-ink border border-status-success/30">
                  Compliance & Tamper-Evident Trail
                </span>
              </div>
              <h1 className="text-2xl font-bold tracking-tight text-ink mt-1">
                Security & Audit Logs
              </h1>
              <p className="text-sm text-ink-subtle mt-0.5">
                Append-only forensic event trail recording all administrative mutations across
                organizations.
              </p>
            </div>

            <button
              onClick={() => refetch()}
              disabled={isFetching}
              className="inline-flex items-center gap-2 px-3.5 py-2 rounded-xl text-xs font-semibold text-ink bg-white border border-line hover:bg-surface-muted/40 transition self-start sm:self-auto disabled:opacity-50"
            >
              <RefreshCw
                className={`w-3.5 h-3.5 ${isFetching ? "animate-spin text-status-success" : ""}`}
              />
              Refresh Events
            </button>
          </div>

          {/* Filter Bar */}
          <div className="bg-surface-subtle border border-line rounded-xl p-4 rounded-2xl border border-line bg-white flex flex-col md:flex-row gap-4 items-stretch md:items-center justify-between">
            <div className="relative flex-1 max-w-md">
              <Search className="w-4 h-4 text-ink-subtle absolute left-3.5 top-1/2 -translate-y-1/2" />
              <input
                type="text"
                placeholder="Search actor email, action name, or entity ID..."
                value={search}
                onChange={(e) => {
                  setSearch(e.target.value);
                  setPage(1);
                }}
                className="w-full pl-10 pr-4 py-2 text-xs rounded-xl border border-line bg-surface-muted/40 text-ink placeholder-ink-subtle focus:bg-white focus:outline-none focus:ring-2 focus:ring-primary/20 focus:border-primary transition"
              />
            </div>

            <div className="flex items-center gap-2 overflow-x-auto pb-1 md:pb-0">
              {["ALL", "LABORATORY", "LICENSE", "SUBSCRIPTION", "PAYMENT", "USER"].map((entity) => (
                <button
                  key={entity}
                  onClick={() => {
                    setEntityFilter(entity);
                    setPage(1);
                  }}
                  className={`px-3 py-1.5 text-xs font-semibold rounded-lg transition shrink-0 ${
                    entityFilter === entity
                      ? "bg-primary text-white "
                      : "text-ink-subtle hover:bg-surface-muted hover:text-ink"
                  }`}
                >
                  {entity === "ALL" ? "All Entities" : entity}
                </button>
              ))}
            </div>

            <div className="flex items-center gap-2">
              <input
                type="date"
                value={fromDate}
                onChange={(e) => {
                  setFromDate(e.target.value);
                  setPage(1);
                }}
                className="px-2.5 py-1.5 text-xs rounded-xl border border-line bg-white text-ink"
                placeholder="From"
              />
              <input
                type="date"
                value={toDate}
                onChange={(e) => {
                  setToDate(e.target.value);
                  setPage(1);
                }}
                className="px-2.5 py-1.5 text-xs rounded-xl border border-line bg-white text-ink"
                placeholder="To"
              />
            </div>
          </div>

          {/* Table */}
          <div className="bg-surface border border-line rounded-xl rounded-2xl border border-line bg-white overflow-hidden">
            <DataTable
              columns={columns}
              data={auditData?.items || []}
              isLoading={isLoading}
              currentPage={page}
              pageSize={pageSize}
              totalItems={auditData?.total || 0}
              totalPages={
                auditData?.total_pages || Math.ceil((auditData?.total || 0) / pageSize) || 1
              }
              onPageChange={setPage}
              onPageSizeChange={setPageSize}
              emptyTitle="No audit log events recorded"
              emptyDescription="No audit log events recorded matching your query."
            />
          </div>
        </div>

        {/* Inspector Modal */}
        {inspectTarget && (
          <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-ink/40  animate-in fade-in">
            <div className="glass-modal max-w-2xl w-full p-6 space-y-4 rounded-2xl shadow-2xl border border-line bg-white max-h-[85vh] flex flex-col">
              <div className="flex items-start justify-between gap-3 border-b border-line pb-3">
                <div className="flex items-center gap-3">
                  <div className="w-10 h-10 rounded-xl bg-surface-muted text-ink border border-line flex items-center justify-center shrink-0">
                    <Fingerprint className="w-5 h-5 text-status-success" />
                  </div>
                  <div>
                    <h3 className="text-base font-bold text-ink">Audit Event Details</h3>
                    <p className="text-xs text-ink-subtle font-mono mt-0.5">
                      Log ID: {inspectTarget.id}
                    </p>
                  </div>
                </div>
                <button
                  onClick={() => setInspectTarget(null)}
                  className="p-1 rounded-lg text-ink-subtle hover:text-ink-subtle hover:bg-surface-muted transition"
                >
                  <X className="w-5 h-5" />
                </button>
              </div>

              <div className="space-y-3 overflow-y-auto pr-1 text-xs">
                <div className="grid grid-cols-2 gap-3 p-3 rounded-xl bg-surface-muted/40 border border-line">
                  <div>
                    <span className="text-ink-subtle">Action:</span>
                    <p className="font-mono font-bold text-ink mt-0.5">{inspectTarget.action}</p>
                  </div>
                  <div>
                    <span className="text-ink-subtle">Timestamp:</span>
                    <p className="font-semibold text-ink mt-0.5">
                      {new Date(inspectTarget.created_at).toLocaleString("en-IN")}
                    </p>
                  </div>
                  <div>
                    <span className="text-ink-subtle">Actor:</span>
                    <p className="font-semibold text-ink mt-0.5">
                      {inspectTarget.actor_email || "System"} ({inspectTarget.actor_type})
                    </p>
                  </div>
                  <div>
                    <span className="text-ink-subtle">Origin IP:</span>
                    <p className="font-mono text-ink mt-0.5">
                      {inspectTarget.ip_address || "127.0.0.1"}
                    </p>
                  </div>
                  <div>
                    <span className="text-ink-subtle">Target Entity:</span>
                    <p className="font-semibold text-ink mt-0.5">
                      {inspectTarget.entity_type} ({inspectTarget.entity_id})
                    </p>
                  </div>
                  <div>
                    <span className="text-ink-subtle">Laboratory:</span>
                    <p className="font-semibold text-ink mt-0.5">
                      {inspectTarget.laboratory_name || "Platform-level"}
                    </p>
                  </div>
                </div>

                <div>
                  <span className="block font-semibold text-ink mb-1.5">
                    Mutation Payload & Structured Context
                  </span>
                  <pre className="p-3.5 rounded-xl bg-ink text-status-success font-mono text-[11px] leading-relaxed overflow-x-auto border border-ink">
                    {JSON.stringify(inspectTarget.details || {}, null, 2)}
                  </pre>
                </div>
              </div>

              <div className="flex justify-end pt-3 border-t border-line">
                <button
                  type="button"
                  onClick={() => setInspectTarget(null)}
                  className="px-4 py-2 rounded-xl text-xs font-semibold text-ink bg-surface-muted hover:bg-surface-muted transition"
                >
                  Close
                </button>
              </div>
            </div>
          </div>
        )}
      </DashboardShell>
    </SuperAdminGuard>
  );
}
