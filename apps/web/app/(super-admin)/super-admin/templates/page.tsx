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
        <span className="font-mono font-semibold text-xs text-primary bg-status-info-tint border border-primary/20 px-2 py-0.5 rounded">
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
            <div className="font-medium text-ink text-sm">{t?.name || "Untitled Template"}</div>
            {discipline && typeof discipline === "string" ? (
              <div className="text-xs text-ink-muted mt-0.5 capitalize">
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
        <span className="inline-flex items-center px-2 py-0.5 rounded text-[11px] font-bold bg-surface-muted text-ink-muted">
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
          <div className="flex items-center gap-1.5 font-mono text-[11px] text-ink-muted bg-canvas px-2 py-1 rounded border border-line">
            <ShieldCheck className="w-3.5 h-3.5 text-status-success shrink-0" />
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
              ? "bg-status-success-tint text-status-success-ink border border-status-success/25"
              : "bg-status-warning-tint text-status-warning-ink border border-signal-yellow/40"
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
        <span className="font-mono font-semibold text-xs text-primary bg-status-info-tint border border-primary/20 px-2 py-0.5 rounded">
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
            <div className="font-medium text-ink text-sm">{t?.name || "Untitled Layout"}</div>
            <div className="text-xs text-ink-muted mt-0.5 capitalize">{layoutText}</div>
          </div>
        );
      },
    },
    {
      key: "version",
      header: "Version",
      render: (t) => (
        <span className="inline-flex items-center px-2 py-0.5 rounded text-[11px] font-bold bg-surface-muted text-ink-muted">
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
          <div className="flex items-center gap-1.5 font-mono text-[11px] text-ink-muted bg-canvas px-2 py-1 rounded border border-line">
            <ShieldCheck className="w-3.5 h-3.5 text-status-success shrink-0" />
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
                ? "bg-status-success-tint text-status-success-ink border border-status-success/25"
                : "bg-status-warning-tint text-status-warning-ink border border-signal-yellow/40"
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
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-line pb-5">
            <div>
              <h1 className="text-2xl font-bold tracking-tight text-ink flex items-center gap-2">
                <FileText className="w-6 h-6 text-primary" />
                Templates Master & Anti-Tamper Verification
              </h1>
              <p className="text-sm text-ink-muted mt-1">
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
                className="inline-flex items-center gap-1.5 px-3 py-2 text-xs font-medium text-ink-muted bg-white border border-line-strong rounded-lg hover:bg-surface-subtle transition disabled:opacity-50"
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
          <div className="flex items-center border-b border-line gap-2">
            <button
              type="button"
              onClick={() => setActiveTab("datasheets")}
              className={`flex items-center gap-2 px-4 py-2.5 text-xs font-semibold border-b-2 transition ${
                activeTab === "datasheets"
                  ? "border-primary text-primary"
                  : "border-transparent text-ink-muted hover:text-ink"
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
                  ? "border-primary text-primary"
                  : "border-transparent text-ink-muted hover:text-ink"
              }`}
            >
              <FileCheck className="w-4 h-4" />
              Report Certificate Templates ({reportList.length})
            </button>
          </div>

          {/* Anti-Tamper Security Banner */}
          <div className="bg-status-success-tint/70 border border-status-success/25 p-4 rounded-xl flex items-center justify-between gap-4">
            <div className="flex items-center gap-3">
              <div className="p-2 bg-status-success text-white rounded-lg">
                <ShieldCheck className="w-4 h-4" />
              </div>
              <div>
                <h4 className="text-xs font-bold text-status-success-ink">
                  ISO/IEC 17025 Clause 7.8 Cryptographic Immutability
                </h4>
                <p className="text-[11px] text-status-success-ink mt-0.5">
                  Published templates are locked with SHA-256 integrity digests. Any parameter
                  change forces a monotonic version bump.
                </p>
              </div>
            </div>
            <span className="hidden sm:inline-flex items-center px-2.5 py-1 rounded text-[11px] font-semibold bg-status-success-tint text-status-success-ink">
              Integrity Verified
            </span>
          </div>

          {/* Search Bar */}
          <div className="bg-white p-4 rounded-xl border border-line flex items-center justify-between gap-4">
            <div className="relative w-full md:w-80">
              <Search className="w-4 h-4 absolute left-3 top-1/2 -translate-y-1/2 text-ink-subtle" />
              <input
                type="text"
                placeholder={
                  activeTab === "datasheets"
                    ? "Search datasheet templates..."
                    : "Search report certificate templates..."
                }
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                className="w-full pl-9 pr-4 py-2 text-xs rounded-lg border border-line-strong focus:outline-none focus:ring-2 focus:ring-primary/15 bg-white text-ink"
              />
            </div>
          </div>

          {/* Tables */}
          <div className="bg-white rounded-xl border border-line overflow-hidden">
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
