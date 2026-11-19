"use client";

import { useState } from "react";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import {
  Building2,
  Calendar,
  CheckCircle,
  Eye,
  FileEdit,
  Mail,
  MapPin,
  Phone,
  PowerOff,
  RefreshCw,
  Search,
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
        <div className="flex items-start gap-3">
          <div className="w-9 h-9 rounded-xl bg-[#EDF0F3] text-[#003EED] flex items-center justify-center shrink-0 border border-[#EDF0F3]">
            <Building2 className="w-4 h-4" />
          </div>
          <div>
            <Link
              href={`/super-admin/laboratories/${lab.id}`}
              className="text-xs font-bold text-[#0E0E0F] hover:text-[#003EED] transition block"
            >
              {lab.name}
            </Link>
            <span className="text-2xs text-[#8794A2] block">{lab.legal_name}</span>
            <div className="flex items-center gap-2 mt-0.5">
              <span className="text-2xs px-1.5 py-0.2 rounded bg-[#EDF0F3] text-[#0E0E0F] font-medium border border-[#EDF0F3]">
                {lab.lab_type?.name || "General Lab"}
              </span>
              {lab.gst_number && (
                <span className="text-2xs font-mono text-[#8794A2]">GST: {lab.gst_number}</span>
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
        <div className="text-xs text-[#0E0E0F] space-y-0.5">
          <div className="flex items-center gap-1 font-semibold text-[#0E0E0F]">
            <MapPin className="w-3.5 h-3.5 text-[#8794A2]" />
            <span>
              {lab.city}, {lab.state}
            </span>
          </div>
          <span className="text-2xs text-[#8794A2] block">PIN: {lab.pincode}</span>
        </div>
      ),
    },
    {
      key: "official_email",
      header: "Primary Contact",
      render: (lab) => (
        <div className="text-xs text-[#0E0E0F] space-y-0.5">
          <div className="flex items-center gap-1 font-medium text-[#0E0E0F]">
            <Mail className="w-3.5 h-3.5 text-[#8794A2]" />
            <span>{lab.primary_contact?.email || lab.official_email}</span>
          </div>
          <div className="flex items-center gap-1 text-2xs text-[#8794A2]">
            <Phone className="w-3 h-3 text-[#8794A2]" />
            <span>{lab.primary_contact?.phone || lab.contact_number}</span>
            {lab.primary_contact?.full_name && (
              <>
                <span>•</span>
                <span>{lab.primary_contact.full_name}</span>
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
          <span className="font-bold text-[#0E0E0F] block">
            {lab.subscription?.plan_name || "Diagnostic Standard"}
          </span>
          <div className="flex items-center gap-1.5 text-2xs text-[#8794A2]">
            <Calendar className="w-3 h-3 text-[#8794A2]" />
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
            className="p-1.5 rounded-lg border border-[#EDF0F3] bg-white text-[#8794A2] hover:text-[#003EED] hover:bg-[#EDF0F3]/40 transition shadow-2xs"
          >
            <Eye className="w-3.5 h-3.5" />
          </Link>
          <Link
            href={`/super-admin/laboratories/${lab.id}/edit`}
            title="Edit Laboratory Profile"
            className="p-1.5 rounded-lg border border-[#EDF0F3] bg-white text-[#8794A2] hover:text-[#003EED] hover:bg-[#EDF0F3]/40 transition shadow-2xs"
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
              className="p-1.5 rounded-lg border border-[#EF4444]/30 bg-white text-[#EF4444] hover:bg-[#EF4444]/10 transition shadow-2xs"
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
              className="p-1.5 rounded-lg border border-[#10B981]/30 bg-white text-[#10B981] hover:bg-[#10B981]/10 transition shadow-2xs"
            >
              <CheckCircle className="w-3.5 h-3.5" />
            </button>
          ) : null}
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
          {/* Header & New Action */}
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
            <div>
              <h2 className="text-xl font-bold tracking-tight text-[#0E0E0F]">
                Registered Diagnostic Laboratories
              </h2>
              <p className="text-xs text-[#8794A2] mt-1">
                Centralized registry of clinical laboratories, commercial licenses, tenant states,
                and tenant administrative access.
              </p>
            </div>

            <div className="flex items-center gap-3">
              <button
                type="button"
                onClick={() => refetch()}
                disabled={isFetching}
                className="inline-flex items-center gap-2 px-3.5 py-2 text-xs font-semibold rounded-xl border border-[#EDF0F3] bg-white text-[#0E0E0F] hover:bg-[#EDF0F3]/40 shadow-2xs transition disabled:opacity-50"
              >
                <RefreshCw
                  className={`w-3.5 h-3.5 ${isFetching ? "animate-spin text-[#10B981]" : ""}`}
                />
                <span>Refresh</span>
              </button>

              <Link
                href="/super-admin/laboratories/new"
                className="inline-flex items-center gap-2 px-4 py-2 text-xs font-semibold rounded-xl bg-[#003EED] text-white hover:bg-[#0033C7] shadow-sm transition"
              >
                <span>Add Laboratory</span>
              </Link>
            </div>
          </div>

          {/* Filtering & Live Search Controls */}
          <div className="glass-panel p-4 rounded-2xl border border-[#EDF0F3] bg-white flex flex-col md:flex-row gap-4 items-stretch md:items-center justify-between">
            <div className="relative flex-1 max-w-md">
              <Search className="w-4 h-4 text-[#8794A2] absolute left-3.5 top-1/2 -translate-y-1/2" />
              <input
                type="text"
                placeholder="Search by lab name, legal entity, city or email..."
                value={search}
                onChange={(e) => {
                  setSearch(e.target.value);
                  setPage(1);
                }}
                className="w-full pl-10 pr-4 py-2 text-xs rounded-xl border border-[#EDF0F3] bg-[#EDF0F3]/40 text-[#0E0E0F] placeholder-[#8794A2] focus:bg-white focus:outline-none focus:ring-2 focus:ring-[#003EED]/20 focus:border-[#003EED] transition"
              />
            </div>

            {/* Status Tabs */}
            <div className="flex items-center gap-1.5 overflow-x-auto pb-1 md:pb-0">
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
                  className={`px-3 py-1.5 text-xs font-semibold rounded-lg transition shrink-0 ${
                    statusFilter === tab.value
                      ? "bg-[#003EED] text-white shadow-xs"
                      : "text-[#8794A2] hover:text-[#0E0E0F] hover:bg-[#EDF0F3]"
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
