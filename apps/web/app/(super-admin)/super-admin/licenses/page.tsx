"use client";

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  Calendar,
  CheckCircle,
  Clock,
  KeyRound,
  Mail,
  RefreshCw,
  Search,
  Send,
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
import { CopyOnceLicenseModal } from "@/components/super-admin/CopyOnceLicenseModal";
import { useToast } from "@/components/ui/Toast";
import type { LicenseListItem, IssueLicenseResponse } from "@lims/shared-types";

export default function LicenseManagementPage() {
  const { admin, logout } = useSuperAdminAuth();
  const { success: toastSuccess, error: toastError } = useToast();

  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState<string>("ALL");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(10);

  // Revoke dialog state
  const [revokeTarget, setRevokeTarget] = useState<LicenseListItem | null>(null);

  // Copy Once modal state
  const [copyModalData, setCopyModalData] = useState<{
    isOpen: boolean;
    rawKey?: string | null;
    formattedKey?: string | null;
    laboratoryName: string;
    adminEmail: string;
  }>({
    isOpen: false,
    rawKey: null,
    formattedKey: null,
    laboratoryName: "",
    adminEmail: "",
  });

  const {
    data: licensesData,
    isLoading,
    refetch,
    isFetching,
  } = useQuery({
    queryKey: ["super-admin", "licenses", { search, statusFilter, page, pageSize }],
    queryFn: () =>
      api.getLicenses({
        search: search.trim() || undefined,
        status: statusFilter !== "ALL" ? statusFilter : undefined,
        page,
        page_size: pageSize,
      }),
  });

  const handleRevokeConfirm = async (options?: { reason?: string }) => {
    if (!revokeTarget) return;

    try {
      await api.revokeLicense(revokeTarget.id, {
        reason: options?.reason || "Administrative revocation",
        confirm: true,
      });
      toastSuccess(
        "License Revoked",
        `License for ${revokeTarget.laboratory_name || "laboratory"} has been permanently revoked.`
      );
      refetch();
    } catch (err: any) {
      toastError("Failed to Revoke License", err?.message || "Operation failed");
      throw err;
    } finally {
      setRevokeTarget(null);
    }
  };

  const handleResendActivation = async (license: LicenseListItem) => {
    try {
      const res: IssueLicenseResponse = await api.resendActivation(license.laboratory_id, {
        display_raw_key: true,
        reason: "Admin manual activation re-dispatch",
      });

      if (res.raw_key || res.formatted_key) {
        setCopyModalData({
          isOpen: true,
          rawKey: res.raw_key,
          formattedKey: res.formatted_key,
          laboratoryName: license.laboratory_name || "Laboratory",
          adminEmail: license.registered_email,
        });
      } else {
        toastSuccess(
          "Activation Dispatched",
          `A fresh activation key email has been queued for ${license.registered_email}.`
        );
      }
      refetch();
    } catch (err: any) {
      toastError("Failed to Resend Activation", err?.message || "Re-dispatch failed");
    }
  };

  const columns: Column<LicenseListItem>[] = [
    {
      key: "id",
      header: "License Identification",
      render: (license) => (
        <div className="flex items-center gap-3">
          <div className="w-9 h-9 rounded-xl bg-surface-muted text-ink flex items-center justify-center shrink-0 border border-line">
            <KeyRound className="w-4 h-4 text-status-success" />
          </div>
          <div>
            <div className="font-mono text-xs font-semibold text-ink tracking-wider">
              {license.id.slice(0, 18)}...
            </div>
            <div className="text-[11px] text-ink-subtle">
              Tenant: {license.tenant_id?.slice(0, 8)}
            </div>
          </div>
        </div>
      ),
    },
    {
      key: "laboratory_name",
      header: "Laboratory / Recipient",
      sortable: true,
      render: (license) => (
        <div>
          <div className="font-semibold text-ink text-sm">
            {license.laboratory_name || "Registered Laboratory"}
          </div>
          <div className="flex items-center gap-1.5 text-xs text-ink-subtle mt-0.5">
            <Mail className="w-3 h-3 text-ink-subtle" />
            <span>{license.registered_email}</span>
          </div>
        </div>
      ),
    },
    {
      key: "status",
      header: "Status",
      render: (license) => <StatusBadge status={license.status} />,
    },
    {
      key: "issued_at",
      header: "Issued At",
      sortable: true,
      render: (license) => (
        <div className="text-xs text-ink-subtle flex items-center gap-1.5">
          <Calendar className="w-3.5 h-3.5 text-ink-subtle" />
          {license.issued_at
            ? new Date(license.issued_at).toLocaleDateString("en-IN", {
                day: "2-digit",
                month: "short",
                year: "numeric",
              })
            : "-"}
        </div>
      ),
    },
    {
      key: "expires_at",
      header: "Activation Deadline",
      sortable: true,
      render: (license) => (
        <div className="text-xs font-medium text-ink flex items-center gap-1.5">
          <Clock className="w-3.5 h-3.5 text-status-warning-ink" />
          {license.expires_at
            ? new Date(license.expires_at).toLocaleDateString("en-IN", {
                day: "2-digit",
                month: "short",
                year: "numeric",
              })
            : "No deadline"}
        </div>
      ),
    },
    {
      key: "redeemed_at",
      header: "Redemption Date",
      render: (license) => (
        <div className="text-xs text-ink-subtle">
          {license.redeemed_at ? (
            <span className="inline-flex items-center gap-1 text-status-success-ink font-medium">
              <CheckCircle className="w-3.5 h-3.5 text-status-success" />
              {new Date(license.redeemed_at).toLocaleDateString("en-IN", {
                day: "2-digit",
                month: "short",
                year: "numeric",
              })}
            </span>
          ) : (
            <span className="text-ink-subtle italic">Not redeemed</span>
          )}
        </div>
      ),
    },
    {
      key: "actions",
      header: "Actions",
      render: (license) => (
        <div className="flex items-center gap-1.5">
          {license.status === "SENT" && (
            <button
              onClick={() => handleResendActivation(license)}
              className="p-1.5 rounded-lg text-ink-subtle hover:text-primary hover:bg-status-success/10 transition border border-transparent hover:border-status-success/30"
              title="Resend activation key or view raw key"
            >
              <Send className="w-3.5 h-3.5" />
            </button>
          )}

          {license.status !== "REVOKED" && license.status !== "EXPIRED" && (
            <button
              onClick={() => setRevokeTarget(license)}
              className="p-1.5 rounded-lg text-ink-subtle hover:text-status-error hover:bg-status-error/10 transition border border-transparent hover:border-status-error/30"
              title="Revoke license"
            >
              <ShieldAlert className="w-3.5 h-3.5" />
            </button>
          )}
        </div>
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
                  Platform Security & Governance
                </span>
              </div>
              <h1 className="text-2xl font-bold tracking-tight text-ink mt-1">
                License Key Ledger
              </h1>
              <p className="text-sm text-ink-subtle mt-0.5">
                Centralized registry of single-use cryptographic 16-digit activation tokens across
                all laboratory tenants.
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
              Refresh Ledger
            </button>
          </div>

          {/* Quick Metrics Bar */}
          <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
            <div className="bg-surface border border-line rounded-xl p-4 rounded-xl border border-line bg-white">
              <span className="text-xs font-semibold text-ink-subtle">Total Issued</span>
              <p className="text-2xl font-bold text-ink mt-1">{licensesData?.total || 0}</p>
            </div>
            <div className="bg-surface border border-line rounded-xl p-4 rounded-xl border border-line bg-white">
              <span className="text-xs font-semibold text-status-warning-ink">
                Pending Activation
              </span>
              <p className="text-2xl font-bold text-status-warning-ink mt-1">
                {licensesData?.items.filter((l) => l.status === "SENT").length || 0}
              </p>
            </div>
            <div className="bg-surface border border-line rounded-xl p-4 rounded-xl border border-line bg-white">
              <span className="text-xs font-semibold text-status-success">
                Successfully Redeemed
              </span>
              <p className="text-2xl font-bold text-status-success mt-1">
                {licensesData?.items.filter((l) => l.status === "REDEEMED").length || 0}
              </p>
            </div>
            <div className="bg-surface border border-line rounded-xl p-4 rounded-xl border border-line bg-white">
              <span className="text-xs font-semibold text-status-error">Revoked / Expired</span>
              <p className="text-2xl font-bold text-status-error mt-1">
                {licensesData?.items.filter((l) => l.status === "REVOKED" || l.status === "EXPIRED")
                  .length || 0}
              </p>
            </div>
          </div>

          {/* Filter Bar */}
          <div className="bg-surface-subtle border border-line rounded-xl p-4 rounded-2xl border border-line bg-white flex flex-col md:flex-row gap-4 items-stretch md:items-center justify-between">
            <div className="relative flex-1 max-w-md">
              <Search className="w-4 h-4 text-ink-subtle absolute left-3.5 top-1/2 -translate-y-1/2" />
              <input
                type="text"
                placeholder="Search by lab name, registered email, or license ID..."
                value={search}
                onChange={(e) => {
                  setSearch(e.target.value);
                  setPage(1);
                }}
                className="w-full pl-10 pr-4 py-2 text-xs rounded-xl border border-line bg-surface-muted/40 text-ink placeholder-ink-subtle focus:bg-white focus:outline-none focus:ring-2 focus:ring-primary/20 focus:border-primary transition"
              />
            </div>

            <div className="flex items-center gap-2 overflow-x-auto pb-1 md:pb-0">
              {["ALL", "SENT", "REDEEMED", "EXPIRED", "REVOKED"].map((status) => (
                <button
                  key={status}
                  onClick={() => {
                    setStatusFilter(status);
                    setPage(1);
                  }}
                  className={`px-3 py-1.5 text-xs font-semibold rounded-lg transition shrink-0 ${
                    statusFilter === status
                      ? "bg-primary text-white "
                      : "text-ink-subtle hover:bg-surface-muted hover:text-ink"
                  }`}
                >
                  {status === "ALL" ? "All Statuses" : status}
                </button>
              ))}
            </div>
          </div>

          {/* Licenses Table */}
          <div className="bg-surface border border-line rounded-xl rounded-2xl border border-line bg-white overflow-hidden">
            <DataTable
              columns={columns}
              data={licensesData?.items || []}
              isLoading={isLoading}
              currentPage={page}
              pageSize={pageSize}
              totalItems={licensesData?.total || 0}
              totalPages={
                licensesData?.total_pages || Math.ceil((licensesData?.total || 0) / pageSize) || 1
              }
              onPageChange={setPage}
              onPageSizeChange={setPageSize}
              emptyTitle="No license keys found"
              emptyDescription="No license keys found matching your criteria."
            />
          </div>
        </div>

        {/* Revoke Confirmation Dialog */}
        <ConfirmationDialog
          isOpen={!!revokeTarget}
          onClose={() => setRevokeTarget(null)}
          onConfirm={handleRevokeConfirm}
          title="Revoke License Key"
          description={`Are you sure you want to permanently revoke the activation license for ${
            revokeTarget?.laboratory_name || "this laboratory"
          }? Once revoked, the activation link and 16-digit key can never be used.`}
          confirmText="Yes, Revoke License"
          variant="danger"
          requireReason
          reasonPlaceholder="Specify the administrative or compliance reason for revocation..."
        />

        {/* Copy Once Modal for Resend Activation */}
        <CopyOnceLicenseModal
          isOpen={copyModalData.isOpen}
          onClose={() => setCopyModalData((prev) => ({ ...prev, isOpen: false }))}
          rawKey={copyModalData.rawKey}
          formattedKey={copyModalData.formattedKey}
          laboratoryName={copyModalData.laboratoryName}
          adminEmail={copyModalData.adminEmail}
        />
      </DashboardShell>
    </SuperAdminGuard>
  );
}
