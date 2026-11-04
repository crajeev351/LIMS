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
      return "bg-red-50 text-red-700 border-red-200";
    }
    if (
      action.includes("CREATE") ||
      action.includes("REACTIVATE") ||
      action.includes("RENEW") ||
      action.includes("VERIFY")
    ) {
      return "bg-emerald-50 text-emerald-700 border-emerald-200";
    }
    if (action.includes("UPDATE") || action.includes("ADJUST")) {
      return "bg-amber-50 text-amber-700 border-amber-200";
    }
    return "bg-slate-100 text-slate-700 border-slate-200";
  };

  const columns: Column<AuditLogItem>[] = [
    {
      key: "created_at",
      header: "Timestamp",
      sortable: true,
      render: (log) => (
        <div className="text-xs text-slate-600 flex items-center gap-1.5 whitespace-nowrap">
          <Clock className="w-3.5 h-3.5 text-slate-400" />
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
          <div className="font-semibold text-slate-900 text-xs flex items-center gap-1.5">
            <User className="w-3 h-3 text-slate-400" />
            <span>{log.actor_email || "System Service"}</span>
          </div>
          <div className="text-[11px] text-slate-400 mt-0.5">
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
          <div className="font-semibold text-slate-800 text-xs">{log.entity_type}</div>
          <div className="font-mono text-[11px] text-slate-400 mt-0.5">
            ID: {log.entity_id?.slice(0, 10)}...
          </div>
        </div>
      ),
    },
    {
      key: "laboratory_name",
      header: "Laboratory",
      render: (log) => (
        <span className="text-xs text-slate-700">{log.laboratory_name || "Platform-level"}</span>
      ),
    },
    {
      key: "ip_address",
      header: "Network IP",
      render: (log) => (
        <div className="text-xs font-mono text-slate-500 flex items-center gap-1">
          <Globe className="w-3 h-3 text-slate-400" />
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
          className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-xs font-medium text-slate-600 hover:text-slate-900 hover:bg-slate-100 transition border border-slate-200"
        >
          <Code2 className="w-3.5 h-3.5 text-slate-500" />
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
                <span className="px-2.5 py-0.5 rounded-full text-[11px] font-semibold bg-emerald-100 text-emerald-800 border border-emerald-200">
                  Compliance & Tamper-Evident Trail
                </span>
              </div>
              <h1 className="text-2xl font-bold tracking-tight text-slate-900 mt-1">
                Security & Audit Logs
              </h1>
              <p className="text-sm text-slate-500 mt-0.5">
                Append-only forensic event trail recording all administrative mutations across
                organizations.
              </p>
            </div>

            <button
              onClick={() => refetch()}
              disabled={isFetching}
              className="inline-flex items-center gap-2 px-3.5 py-2 rounded-xl text-xs font-semibold text-slate-700 bg-white border border-slate-200 hover:bg-slate-50 shadow-sm transition self-start sm:self-auto disabled:opacity-50"
            >
              <RefreshCw
                className={`w-3.5 h-3.5 ${isFetching ? "animate-spin text-emerald-600" : ""}`}
              />
              Refresh Events
            </button>
          </div>

          {/* Filter Bar */}
          <div className="glass-panel p-4 rounded-2xl border border-slate-200/80 bg-white flex flex-col md:flex-row gap-4 items-stretch md:items-center justify-between">
            <div className="relative flex-1 max-w-md">
              <Search className="w-4 h-4 text-slate-400 absolute left-3.5 top-1/2 -translate-y-1/2" />
              <input
                type="text"
                placeholder="Search actor email, action name, or entity ID..."
                value={search}
                onChange={(e) => {
                  setSearch(e.target.value);
                  setPage(1);
                }}
                className="w-full pl-10 pr-4 py-2 text-xs rounded-xl border border-slate-200 bg-slate-50/50 text-slate-900 placeholder-slate-400 focus:bg-white focus:outline-none focus:ring-2 focus:ring-emerald-500/20 focus:border-emerald-500 transition"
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
                      ? "bg-slate-900 text-white shadow-sm"
                      : "text-slate-600 hover:bg-slate-100 hover:text-slate-900"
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
                className="px-2.5 py-1.5 text-xs rounded-xl border border-slate-200 bg-white text-slate-800"
                placeholder="From"
              />
              <input
                type="date"
                value={toDate}
                onChange={(e) => {
                  setToDate(e.target.value);
                  setPage(1);
                }}
                className="px-2.5 py-1.5 text-xs rounded-xl border border-slate-200 bg-white text-slate-800"
                placeholder="To"
              />
            </div>
          </div>

          {/* Table */}
          <div className="glass-card rounded-2xl border border-slate-200/80 bg-white overflow-hidden shadow-sm">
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
          <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-900/40 backdrop-blur-sm animate-in fade-in">
            <div className="glass-modal max-w-2xl w-full p-6 space-y-4 rounded-2xl shadow-2xl border border-slate-200/80 bg-white max-h-[85vh] flex flex-col">
              <div className="flex items-start justify-between gap-3 border-b border-slate-100 pb-3">
                <div className="flex items-center gap-3">
                  <div className="w-10 h-10 rounded-xl bg-slate-100 text-slate-800 border border-slate-200 flex items-center justify-center shrink-0">
                    <Fingerprint className="w-5 h-5 text-emerald-600" />
                  </div>
                  <div>
                    <h3 className="text-base font-bold text-slate-900">Audit Event Details</h3>
                    <p className="text-xs text-slate-500 font-mono mt-0.5">
                      Log ID: {inspectTarget.id}
                    </p>
                  </div>
                </div>
                <button
                  onClick={() => setInspectTarget(null)}
                  className="p-1 rounded-lg text-slate-400 hover:text-slate-600 hover:bg-slate-100 transition"
                >
                  <X className="w-5 h-5" />
                </button>
              </div>

              <div className="space-y-3 overflow-y-auto pr-1 text-xs">
                <div className="grid grid-cols-2 gap-3 p-3 rounded-xl bg-slate-50 border border-slate-200/80">
                  <div>
                    <span className="text-slate-500">Action:</span>
                    <p className="font-mono font-bold text-slate-900 mt-0.5">
                      {inspectTarget.action}
                    </p>
                  </div>
                  <div>
                    <span className="text-slate-500">Timestamp:</span>
                    <p className="font-semibold text-slate-900 mt-0.5">
                      {new Date(inspectTarget.created_at).toLocaleString("en-IN")}
                    </p>
                  </div>
                  <div>
                    <span className="text-slate-500">Actor:</span>
                    <p className="font-semibold text-slate-900 mt-0.5">
                      {inspectTarget.actor_email || "System"} ({inspectTarget.actor_type})
                    </p>
                  </div>
                  <div>
                    <span className="text-slate-500">Origin IP:</span>
                    <p className="font-mono text-slate-900 mt-0.5">
                      {inspectTarget.ip_address || "127.0.0.1"}
                    </p>
                  </div>
                  <div>
                    <span className="text-slate-500">Target Entity:</span>
                    <p className="font-semibold text-slate-900 mt-0.5">
                      {inspectTarget.entity_type} ({inspectTarget.entity_id})
                    </p>
                  </div>
                  <div>
                    <span className="text-slate-500">Laboratory:</span>
                    <p className="font-semibold text-slate-900 mt-0.5">
                      {inspectTarget.laboratory_name || "Platform-level"}
                    </p>
                  </div>
                </div>

                <div>
                  <span className="block font-semibold text-slate-700 mb-1.5">
                    Mutation Payload & Structured Context
                  </span>
                  <pre className="p-3.5 rounded-xl bg-slate-900 text-emerald-400 font-mono text-[11px] leading-relaxed overflow-x-auto border border-slate-800">
                    {JSON.stringify(inspectTarget.details || {}, null, 2)}
                  </pre>
                </div>
              </div>

              <div className="flex justify-end pt-3 border-t border-slate-100">
                <button
                  type="button"
                  onClick={() => setInspectTarget(null)}
                  className="px-4 py-2 rounded-xl text-xs font-semibold text-slate-700 bg-slate-100 hover:bg-slate-200 transition"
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
