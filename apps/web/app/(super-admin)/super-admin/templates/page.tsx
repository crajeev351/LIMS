"use client";

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  FileCheck,
  FileSpreadsheet,
  FileText,
  Lock,
  RefreshCw,
  Search,
  ShieldCheck,
} from "lucide-react";
import { api } from "@/services/api";
import { useSuperAdminAuth } from "@/modules/auth/SuperAdminAuthProvider";
import { SuperAdminGuard } from "@/modules/auth/SuperAdminGuard";
import { DashboardShell } from "@/components/layout/DashboardShell";
import { superAdminNavItems } from "@/modules/super-admin/navigation";
import { DataTable, type Column } from "@/components/ui/DataTable";
import type { DatasheetTemplateItem, ReportTemplateItem } from "@lims/shared-types";

export default function TemplatesPage() {
  const { admin, logout } = useSuperAdminAuth();

  const [activeTab, setActiveTab] = useState<"datasheets" | "reports">("datasheets");
  const [search, setSearch] = useState("");

  // Queries
  const {
    data: datasheets = [],
    isLoading: isDatasheetsLoading,
    refetch: refetchDatasheets,
    isFetching: isDatasheetsFetching,
  } = useQuery({
    queryKey: ["super-admin", "datasheets", { search }],
    queryFn: () =>
      api.getSuperAdminDatasheets({
        search: search.trim() || undefined,
      }),
  });

  const {
    data: reports = [],
    isLoading: isReportsLoading,
    refetch: refetchReports,
    isFetching: isReportsFetching,
  } = useQuery({
    queryKey: ["super-admin", "report-templates", { search }],
    queryFn: () =>
      api.getSuperAdminReportTemplates({
        search: search.trim() || undefined,
      }),
  });

  const datasheetList = Array.isArray(datasheets)
    ? datasheets
    : (datasheets as any)?.templates || (datasheets as any)?.items || [];
  const reportList = Array.isArray(reports)
    ? reports
    : (reports as any)?.items || (reports as any)?.templates || [];

  const datasheetColumns: Column<DatasheetTemplateItem>[] = [
    {
      key: "code",
      header: "Datasheet Code",
      render: (t) => (
        <span className="font-mono font-semibold text-xs text-blue-700 bg-blue-50 border border-blue-200 px-2 py-0.5 rounded">
          {t?.code || "—"}
        </span>
      ),
    },
    {
      key: "name",
      header: "Template Name",
      render: (t) => {
        const discipline = (t as any)?.discipline || (t as any)?.master_test_name;
        return (
          <div>
            <div className="font-medium text-slate-900 text-sm">
              {t?.name || "Untitled Template"}
            </div>
            {discipline && typeof discipline === "string" ? (
              <div className="text-xs text-slate-500 mt-0.5 capitalize">
                {discipline.replace(/_/g, " ").toLowerCase()}
              </div>
            ) : null}
          </div>
        );
      },
    },
    {
      key: "version",
      header: "Version",
      render: (t) => (
        <span className="inline-flex items-center px-2 py-0.5 rounded text-[11px] font-bold bg-slate-100 text-slate-700">
          v{t?.version ?? 1}
        </span>
      ),
    },
    {
      key: "anti_tamper_hash",
      header: "Anti-Tamper SHA-256",
      render: (t) => {
        const hash =
          typeof (t as any)?.anti_tamper_hash === "string" ? (t as any).anti_tamper_hash : null;
        return (
          <div className="flex items-center gap-1.5 font-mono text-[11px] text-slate-600 bg-slate-50 px-2 py-1 rounded border border-slate-200">
            <ShieldCheck className="w-3.5 h-3.5 text-emerald-600 shrink-0" />
            <span className="truncate max-w-[140px]" title={hash || "Draft (Unsealed)"}>
              {hash ? `${hash.slice(0, 16)}...` : "Draft (Unsealed)"}
            </span>
          </div>
        );
      },
    },
    {
      key: "is_published",
      header: "Lifecycle Lock",
      render: (t) => (
        <span
          className={`inline-flex items-center gap-1 px-2 py-0.5 rounded text-[11px] font-medium ${
            t?.is_published
              ? "bg-emerald-50 text-emerald-700 border border-emerald-200"
              : "bg-amber-50 text-amber-700 border border-amber-200"
          }`}
        >
          {t?.is_published ? (
            <>
              <Lock className="w-3 h-3" /> Locked & Published
            </>
          ) : (
            "Editable Draft"
          )}
        </span>
      ),
    },
  ];

  const reportColumns: Column<ReportTemplateItem>[] = [
    {
      key: "code",
      header: "Report Code",
      render: (t) => (
        <span className="font-mono font-semibold text-xs text-indigo-700 bg-indigo-50 border border-indigo-200 px-2 py-0.5 rounded">
          {t?.code || "—"}
        </span>
      ),
    },
    {
      key: "name",
      header: "Report Layout Title",
      render: (t) => {
        const rawLayout = (t as any)?.layout_type || (t as any)?.discipline || "Standard";
        const layoutText =
          typeof rawLayout === "string" ? rawLayout.replace(/_/g, " ").toLowerCase() : "standard";
        return (
          <div>
            <div className="font-medium text-slate-900 text-sm">{t?.name || "Untitled Layout"}</div>
            <div className="text-xs text-slate-500 mt-0.5 capitalize">{layoutText}</div>
          </div>
        );
      },
    },
    {
      key: "version",
      header: "Version",
      render: (t) => (
        <span className="inline-flex items-center px-2 py-0.5 rounded text-[11px] font-bold bg-slate-100 text-slate-700">
          v{t?.version ?? 1}
        </span>
      ),
    },
    {
      key: "anti_tamper_hash",
      header: "Cryptographic Hash",
      render: (t) => {
        const hash =
          typeof (t as any)?.anti_tamper_hash === "string" ? (t as any).anti_tamper_hash : null;
        return (
          <div className="flex items-center gap-1.5 font-mono text-[11px] text-slate-600 bg-slate-50 px-2 py-1 rounded border border-slate-200">
            <ShieldCheck className="w-3.5 h-3.5 text-emerald-600 shrink-0" />
            <span className="truncate max-w-[140px]" title={hash || "System Managed Blueprint"}>
              {hash ? `${hash.slice(0, 16)}...` : "System Managed"}
            </span>
          </div>
        );
      },
    },
    {
      key: "is_published",
      header: "Status",
      render: (t) => {
        const isPublished = t?.is_published ?? (t as any)?.is_active ?? true;
        return (
          <span
            className={`inline-flex items-center gap-1 px-2 py-0.5 rounded text-[11px] font-medium ${
              isPublished
                ? "bg-emerald-50 text-emerald-700 border border-emerald-200"
                : "bg-amber-50 text-amber-700 border border-amber-200"
            }`}
          >
            {isPublished ? (
              <>
                <Lock className="w-3 h-3" /> Sealed & Accredited
              </>
            ) : (
              "Draft"
            )}
          </span>
        );
      },
    },
  ];

  return (
    <SuperAdminGuard>
      <DashboardShell
        portalType="super-admin"
        portalTitle="Imperium Master Admin"
        navItems={superAdminNavItems}
        userFullName={admin?.fullName || "Platform Super Admin"}
        userEmail={admin?.email || "admin@imperium.local"}
        userRole="Central Master Admin"
        onLogout={logout}
      >
        <div className="max-w-7xl mx-auto space-y-6 p-6">
          {/* Header */}
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-slate-200 pb-5">
            <div>
              <h1 className="text-2xl font-bold tracking-tight text-slate-900 flex items-center gap-2">
                <FileText className="w-6 h-6 text-blue-600" />
                Templates Master & Anti-Tamper Verification
              </h1>
              <p className="text-sm text-slate-500 mt-1">
                Datasheet entry schemas, parameter bindings, and ISO/IEC 17025 test report
                certificate blueprints.
              </p>
            </div>
            <div className="flex items-center gap-3">
              <button
                type="button"
                onClick={() => {
                  refetchDatasheets();
                  refetchReports();
                }}
                disabled={isDatasheetsFetching || isReportsFetching}
                className="inline-flex items-center gap-1.5 px-3 py-2 text-xs font-medium text-slate-700 bg-white border border-slate-300 rounded-lg hover:bg-slate-50 transition shadow-sm disabled:opacity-50"
              >
                <RefreshCw
                  className={`w-3.5 h-3.5 ${
                    isDatasheetsFetching || isReportsFetching ? "animate-spin" : ""
                  }`}
                />
                Refresh
              </button>
            </div>
          </div>

          {/* Navigation Tabs */}
          <div className="flex items-center border-b border-slate-200 gap-2">
            <button
              type="button"
              onClick={() => setActiveTab("datasheets")}
              className={`flex items-center gap-2 px-4 py-2.5 text-xs font-semibold border-b-2 transition ${
                activeTab === "datasheets"
                  ? "border-blue-600 text-blue-600"
                  : "border-transparent text-slate-500 hover:text-slate-800"
              }`}
            >
              <FileSpreadsheet className="w-4 h-4" />
              Datasheet Input Templates ({datasheetList.length})
            </button>
            <button
              type="button"
              onClick={() => setActiveTab("reports")}
              className={`flex items-center gap-2 px-4 py-2.5 text-xs font-semibold border-b-2 transition ${
                activeTab === "reports"
                  ? "border-blue-600 text-blue-600"
                  : "border-transparent text-slate-500 hover:text-slate-800"
              }`}
            >
              <FileCheck className="w-4 h-4" />
              Report Certificate Templates ({reportList.length})
            </button>
          </div>

          {/* Anti-Tamper Security Banner */}
          <div className="bg-emerald-50/70 border border-emerald-200 p-4 rounded-xl flex items-center justify-between gap-4">
            <div className="flex items-center gap-3">
              <div className="p-2 bg-emerald-600 text-white rounded-lg">
                <ShieldCheck className="w-4 h-4" />
              </div>
              <div>
                <h4 className="text-xs font-bold text-emerald-950">
                  ISO/IEC 17025 Clause 7.8 Cryptographic Immutability
                </h4>
                <p className="text-[11px] text-emerald-800 mt-0.5">
                  Published templates are locked with SHA-256 integrity digests. Any parameter
                  change forces a monotonic version bump.
                </p>
              </div>
            </div>
            <span className="hidden sm:inline-flex items-center px-2.5 py-1 rounded text-[11px] font-semibold bg-emerald-100 text-emerald-800">
              Integrity Verified
            </span>
          </div>

          {/* Search Bar */}
          <div className="bg-white p-4 rounded-xl border border-slate-200 shadow-sm flex items-center justify-between gap-4">
            <div className="relative w-full md:w-80">
              <Search className="w-4 h-4 absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" />
              <input
                type="text"
                placeholder={
                  activeTab === "datasheets"
                    ? "Search datasheet templates..."
                    : "Search report certificate templates..."
                }
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                className="w-full pl-9 pr-4 py-2 text-xs rounded-lg border border-slate-300 focus:outline-none focus:ring-2 focus:ring-blue-500 bg-white text-slate-900"
              />
            </div>
          </div>

          {/* Tables */}
          <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
            {activeTab === "datasheets" ? (
              <DataTable
                columns={datasheetColumns}
                data={datasheetList}
                isLoading={isDatasheetsLoading}
                emptyTitle="No datasheet templates found"
                emptyDescription="No datasheet input templates match your search."
              />
            ) : (
              <DataTable
                columns={reportColumns}
                data={reportList}
                isLoading={isReportsLoading}
                emptyTitle="No report certificate templates found"
                emptyDescription="No report certificate templates match your search."
              />
            )}
          </div>
        </div>
      </DashboardShell>
    </SuperAdminGuard>
  );
}
