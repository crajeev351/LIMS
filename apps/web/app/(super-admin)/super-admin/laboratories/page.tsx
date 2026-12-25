"use client";

import { useState } from "react";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import {
  Building2,
  Calendar,
  CheckCircle,
  Clock,
  Eye,
  FileEdit,
  Mail,
  MapPin,
  Phone,
  Plus,
  PowerOff,
  RefreshCw,
  Search,
  ShieldAlert,
} from "lucide-react";
import { api } from "@/services/api";
import { useSuperAdminAuth } from "@/modules/auth/SuperAdminAuthProvider";
import { SuperAdminGuard } from "@/modules/auth/SuperAdminGuard";
import { DashboardShell } from "@/components/layout/DashboardShell";
import { superAdminNavItems } from "@/modules/super-admin/navigation";
import { DataTable, type Column } from "@/components/ui/DataTable";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { ConfirmationDialog } from "@/components/ui/ConfirmationDialog";
import { useToast } from "@/components/ui/Toast";
import type { LaboratoryListItem } from "@lims/shared-types";

export default function LaboratoriesPage() {
  const { admin, logout } = useSuperAdminAuth();
  const { success: toastSuccess, error: toastError } = useToast();

  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState<string>("ALL");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(10);

  // Dialog states for Suspend and Reactivate
  const [actionTarget, setActionTarget] = useState<{
    id: string;
    name: string;
    action: "suspend" | "reactivate";
  } | null>(null);

  const {
    data: labData,
    isLoading,
    refetch,
    isFetching,
  } = useQuery({
    queryKey: ["super-admin", "laboratories", { search, statusFilter, page, pageSize }],
    queryFn: () =>
      api.getLaboratories({
        search: search.trim() || undefined,
        status: statusFilter !== "ALL" ? statusFilter : undefined,
        page,
        page_size: pageSize,
      }),
  });

  const handleActionConfirm = async (options?: {
    reason?: string;
    confirmationPassword?: string;
  }) => {
    if (!actionTarget) return;

    try {
      if (actionTarget.action === "suspend") {
        await api.suspendLaboratory(actionTarget.id, {
          reason: options?.reason || "Administrative compliance review",
          confirmation_password: options?.confirmationPassword,
        });
        toastSuccess(
          "Laboratory Suspended",
          `Operational access for ${actionTarget.name} has been paused.`
        );
      } else {
        await api.reactivateLaboratory(actionTarget.id, {
          reason: options?.reason || "Compliance review resolved",
          confirmation_password: options?.confirmationPassword,
        });
        toastSuccess(
          "Laboratory Reactivated",
          `Operational access for ${actionTarget.name} has been restored.`
        );
      }
      refetch();
    } catch (err: any) {
      toastError(
        `Failed to ${actionTarget.action === "suspend" ? "Suspend" : "Reactivate"} Laboratory`,
        err?.message || "Operation failed"
      );
      throw err;
    } finally {
      setActionTarget(null);
    }
  };

  const columns: Column<LaboratoryListItem>[] = [
    {
      key: "name",
      header: "Laboratory",
      sortable: true,
      render: (lab) => (
        <div className="flex items-start gap-2.5">
          <div className="w-8 h-8 rounded-lg bg-surface-subtle text-primary flex items-center justify-center shrink-0 border border-line">
            <Building2 className="w-4 h-4" />
          </div>
          <div className="min-w-0">
            <Link
              href={`/super-admin/laboratories/${lab.id}`}
              className="text-[13px] font-semibold text-ink hover:text-primary transition-colors block truncate"
            >
              {lab.name}
            </Link>
            <span className="text-[11px] text-ink-muted block truncate">{lab.legal_name}</span>
            <div className="flex items-center gap-1.5 mt-1 flex-wrap">
              <span className="text-[10px] px-1.5 py-0.5 rounded-md bg-status-info-tint text-primary font-semibold uppercase tracking-wide border border-primary/15">
                {lab.lab_type?.name || "General Lab"}
              </span>
              {lab.gst_number && (
                <span className="text-[10px] font-mono text-ink-subtle tabular-nums">
                  GST: {lab.gst_number}
                </span>
              )}
            </div>
          </div>
        </div>
      ),
    },
    {
      key: "city",
      header: "Location",
      sortable: true,
      render: (lab) => (
        <div className="text-xs text-ink space-y-0.5">
          <div className="flex items-center gap-1 font-medium text-ink">
            <MapPin className="w-3.5 h-3.5 text-ink-subtle shrink-0" />
            <span>
              {lab.city}, {lab.state}
            </span>
          </div>
          <span className="text-[11px] font-mono text-ink-muted block tabular-nums">
            PIN: {lab.pincode}
          </span>
        </div>
      ),
    },
    {
      key: "official_email",
      header: "Primary Contact",
      render: (lab) => (
        <div className="text-xs text-ink space-y-0.5">
          <div className="flex items-center gap-1 font-medium text-ink">
            <Mail className="w-3.5 h-3.5 text-ink-subtle shrink-0" />
            <span className="truncate max-w-[200px]">
              {lab.primary_contact?.email || lab.official_email}
            </span>
          </div>
          <div className="flex items-center gap-1 text-[11px] text-ink-muted tabular-nums">
            <Phone className="w-3 h-3 text-ink-subtle shrink-0" />
            <span>{lab.primary_contact?.phone || lab.contact_number}</span>
            {lab.primary_contact?.full_name && (
              <>
                <span>•</span>
                <span className="truncate max-w-[120px]">{lab.primary_contact.full_name}</span>
              </>
            )}
          </div>
        </div>
      ),
    },
    {
      key: "subscription",
      header: "Subscription Plan",
      render: (lab) => (
        <div className="text-xs space-y-1">
          <span className="font-semibold text-ink block">
            {lab.subscription?.plan_name || "Diagnostic Standard"}
          </span>
          <div className="flex items-center gap-1 text-[11px] text-ink-muted tabular-nums">
            <Calendar className="w-3 h-3 text-ink-subtle shrink-0" />
            <span>
              {lab.subscription?.end_date
                ? `Expires: ${new Date(lab.subscription.end_date).toLocaleDateString()}`
                : "Pending Activation"}
            </span>
          </div>
        </div>
      ),
    },
    {
      key: "status",
      header: "Status",
      sortable: true,
      render: (lab) => <StatusBadge status={lab.status} />,
    },
    {
      key: "id",
      header: "Actions",
      render: (lab) => (
        <div className="flex items-center gap-1.5 justify-end">
          <Link
            href={`/super-admin/laboratories/${lab.id}`}
            title="Inspect Laboratory Details"
            className="p-1.5 rounded-lg border border-line bg-surface text-ink-muted hover:text-primary hover:bg-status-info-tint hover:border-primary/20 transition-colors"
          >
            <Eye className="w-3.5 h-3.5" />
          </Link>
          <Link
            href={`/super-admin/laboratories/${lab.id}/edit`}
            title="Edit Laboratory Profile"
            className="p-1.5 rounded-lg border border-line bg-surface text-ink-muted hover:text-primary hover:bg-status-info-tint hover:border-primary/20 transition-colors"
          >
            <FileEdit className="w-3.5 h-3.5" />
          </Link>

          {lab.status === "ACTIVE" ? (
            <button
              type="button"
              title="Suspend Laboratory Operational Access"
              onClick={() =>
                setActionTarget({
                  id: lab.id,
                  name: lab.name,
                  action: "suspend",
                })
              }
              className="p-1.5 rounded-lg border border-status-error/25 bg-surface text-status-error hover:bg-status-error-tint transition-colors"
            >
              <PowerOff className="w-3.5 h-3.5" />
            </button>
          ) : lab.status === "SUSPENDED" ? (
            <button
              type="button"
              title="Reactivate Laboratory Access"
              onClick={() =>
                setActionTarget({
                  id: lab.id,
                  name: lab.name,
                  action: "reactivate",
                })
              }
              className="p-1.5 rounded-lg border border-status-success/25 bg-surface text-status-success hover:bg-status-success-tint transition-colors"
            >
              <CheckCircle className="w-3.5 h-3.5" />
            </button>
          ) : null}
        </div>
      ),
    },
  ];

  const loadedItems = labData?.items || [];
  const totalCount = labData?.total ?? loadedItems.length;
  const activeOnPage = loadedItems.filter((l) => l.status === "ACTIVE").length;
  const pendingOnPage = loadedItems.filter((l) => l.status === "PENDING_ACTIVATION").length;
  const issueOnPage = loadedItems.filter(
    (l) => String(l.status) === "SUSPENDED" || String(l.status) === "EXPIRED"
  ).length;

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
        <div className="space-y-5">
          {/* Header & Primary Action */}
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
            <div>
              <h1 className="text-[22px] font-bold tracking-tight text-ink">
                Laboratories &amp; Subscriptions
              </h1>
              <p className="text-[13px] text-ink-muted mt-0.5">
                Multi-tenant ISO/IEC 17025 laboratory provisioning, license status, and
                administrative access.
              </p>
            </div>

            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => refetch()}
                disabled={isFetching}
                className="inline-flex items-center gap-1.5 px-3 py-2 text-[13px] font-medium rounded-lg border border-line-strong bg-surface text-ink hover:bg-surface-muted/60 transition-colors disabled:opacity-50"
              >
                <RefreshCw
                  className={`w-3.5 h-3.5 text-ink-muted ${
                    isFetching ? "animate-spin text-primary" : ""
                  }`}
                />
                <span>Refresh</span>
              </button>

              <Link
                href="/super-admin/laboratories/new"
                className="inline-flex items-center gap-1.5 px-3.5 py-2 text-[13px] font-semibold rounded-lg bg-primary text-white hover:bg-primary-700 transition-colors"
              >
                <Plus className="w-4 h-4" />
                <span>Add Laboratory</span>
              </Link>
            </div>
          </div>

          {/* Unified 4-Col Hairline KPI Strip (derived from API response) */}
          <div className="bg-surface border border-line rounded-xl overflow-hidden grid grid-cols-2 lg:grid-cols-4 divide-y lg:divide-y-0 lg:divide-x divide-line">
            <div className="p-4">
              <div className="flex items-center justify-between text-[11px] font-semibold text-ink-muted uppercase tracking-wider">
                <span>Matching Labs</span>
                <Building2 className="w-4 h-4 text-ink-subtle" />
              </div>
              <div className="mt-1.5 text-[24px] font-bold text-ink tabular-nums leading-tight">
                {totalCount}
              </div>
              <div className="mt-1 text-[11.5px] text-ink-muted">
                {statusFilter === "ALL" ? "Across all statuses" : `Filtered: ${statusFilter}`}
              </div>
            </div>
            <div className="p-4">
              <div className="flex items-center justify-between text-[11px] font-semibold text-ink-muted uppercase tracking-wider">
                <span>Active (Page)</span>
                <CheckCircle className="w-4 h-4 text-ink-subtle" />
              </div>
              <div className="mt-1.5 text-[24px] font-bold text-primary tabular-nums leading-tight">
                {activeOnPage}
              </div>
              <div className="mt-1 text-[11.5px] text-status-success-ink">
                Operational on this page
              </div>
            </div>
            <div className="p-4">
              <div className="flex items-center justify-between text-[11px] font-semibold text-ink-muted uppercase tracking-wider">
                <span className="inline-flex items-center gap-1.5">
                  Pending Activation
                  {pendingOnPage > 0 && (
                    <span className="w-1.5 h-1.5 rounded-full bg-signal-yellow" />
                  )}
                </span>
                <Clock className="w-4 h-4 text-ink-subtle" />
              </div>
              <div className="mt-1.5 text-[24px] font-bold text-ink tabular-nums leading-tight">
                {pendingOnPage}
              </div>
              <div className="mt-1 text-[11.5px] text-status-warning-ink">
                Awaiting license key setup
              </div>
            </div>
            <div className="p-4">
              <div className="flex items-center justify-between text-[11px] font-semibold text-ink-muted uppercase tracking-wider">
                <span>Suspended / Expired</span>
                <ShieldAlert className="w-4 h-4 text-ink-subtle" />
              </div>
              <div className="mt-1.5 text-[24px] font-bold text-ink tabular-nums leading-tight">
                {issueOnPage}
              </div>
              <div className="mt-1 text-[11.5px] text-ink-muted">Access gated on this page</div>
            </div>
          </div>

          {/* Filtering & Live Search Controls */}
          <div className="p-3 rounded-xl border border-line bg-surface flex flex-col md:flex-row gap-3 items-stretch md:items-center justify-between">
            <div className="relative flex-1 max-w-md">
              <Search className="w-4 h-4 text-ink-subtle absolute left-3 top-1/2 -translate-y-1/2" />
              <input
                type="text"
                placeholder="Search by lab name, legal entity, city or email..."
                value={search}
                onChange={(e) => {
                  setSearch(e.target.value);
                  setPage(1);
                }}
                className="w-full pl-9 pr-3 py-1.5 text-[13px] rounded-lg border border-line-strong bg-surface text-ink placeholder:text-ink-subtle focus:outline-none focus:ring-2 focus:ring-primary/10 focus:border-primary transition-colors"
              />
            </div>

            {/* Status Tabs */}
            <div className="flex items-center gap-1 overflow-x-auto pb-0.5 md:pb-0">
              {[
                { label: "All", value: "ALL" },
                { label: "Active", value: "ACTIVE" },
                { label: "Suspended", value: "SUSPENDED" },
                { label: "Pending", value: "PENDING_ACTIVATION" },
                { label: "Expired", value: "EXPIRED" },
              ].map((tab) => (
                <button
                  key={tab.value}
                  type="button"
                  onClick={() => {
                    setStatusFilter(tab.value);
                    setPage(1);
                  }}
                  className={`px-3 py-1.5 text-xs font-medium rounded-lg transition-colors shrink-0 ${
                    statusFilter === tab.value
                      ? "bg-status-info-tint text-primary font-semibold border border-primary/15"
                      : "text-ink-muted hover:text-ink hover:bg-surface-muted/70 border border-transparent"
                  }`}
                >
                  {tab.label}
                </button>
              ))}
            </div>
          </div>

          {/* Laboratories Data Table */}
          <DataTable
            data={labData?.items || []}
            columns={columns}
            isLoading={isLoading}
            currentPage={page}
            pageSize={pageSize}
            totalItems={labData?.total || 0}
            totalPages={labData?.total_pages || Math.ceil((labData?.total || 0) / pageSize) || 1}
            onPageChange={setPage}
            onPageSizeChange={(newSize) => {
              setPageSize(newSize);
              setPage(1);
            }}
            emptyTitle="No laboratory records found"
            emptyDescription="No laboratory records match the specified search or status criteria."
          />
        </div>

        {/* Action Confirmation Dialog for Suspend / Reactivate */}
        <ConfirmationDialog
          isOpen={!!actionTarget}
          title={
            actionTarget?.action === "suspend"
              ? `Suspend Laboratory: ${actionTarget?.name}`
              : `Reactivate Laboratory: ${actionTarget?.name}`
          }
          description={
            actionTarget?.action === "suspend"
              ? "Suspending a laboratory immediately invalidates all active sessions, clears cache entries, and blocks all operational API requests. Tenant data remains intact."
              : "Reactivating a laboratory restores operational access immediately, provided that its subscription remains unexpired."
          }
          confirmText={
            actionTarget?.action === "suspend"
              ? "Confirm & Suspend Laboratory"
              : "Confirm & Restore Access"
          }
          variant={actionTarget?.action === "suspend" ? "danger" : "primary"}
          requireReason={true}
          reasonPlaceholder="Enter reason for this administrative access change..."
          requirePassword={true}
          onConfirm={handleActionConfirm}
          onClose={() => setActionTarget(null)}
        />
      </DashboardShell>
    </SuperAdminGuard>
  );
}
