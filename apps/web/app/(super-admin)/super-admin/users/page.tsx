"use client";

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  AlertTriangle,
  KeyRound,
  LogOut,
  Mail,
  Power,
  RefreshCw,
  Shield,
  ShieldCheck,
  UserPlus,
} from "lucide-react";
import { api } from "@/services/api";
import { useSuperAdminAuth } from "@/modules/auth/SuperAdminAuthProvider";
import { SuperAdminGuard } from "@/modules/auth/SuperAdminGuard";
import { DashboardShell } from "@/components/layout/DashboardShell";
import { superAdminNavItems } from "@/modules/super-admin/navigation";
import { DataTable, type Column } from "@/components/ui/DataTable";
import { ConfirmationDialog } from "@/components/ui/ConfirmationDialog";
import { InvitePlatformUserModal } from "@/components/super-admin/InvitePlatformUserModal";
import { useToast } from "@/components/ui/Toast";
import type { PlatformUserItem } from "@lims/shared-types";

export default function PlatformUsersPage() {
  const { admin, logout } = useSuperAdminAuth();
  const { success: toastSuccess, error: toastError } = useToast();

  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(10);
  const [isInviteModalOpen, setIsInviteModalOpen] = useState(false);

  // Dialog targets
  const [mfaResetTarget, setMfaResetTarget] = useState<PlatformUserItem | null>(null);
  const [revokeSessionsTarget, setRevokeSessionsTarget] = useState<PlatformUserItem | null>(null);
  const [statusToggleTarget, setStatusToggleTarget] = useState<{
    user: PlatformUserItem;
    newStatus: boolean;
  } | null>(null);

  const {
    data: userData,
    isLoading,
    refetch,
    isFetching,
  } = useQuery({
    queryKey: ["super-admin", "platform-users", { page, pageSize }],
    queryFn: () =>
      api.getPlatformUsers({
        page,
        page_size: pageSize,
      }),
  });

  const handleForceMfaResetConfirm = async () => {
    if (!mfaResetTarget) return;

    try {
      await api.forceMfaReset(mfaResetTarget.id);
      toastSuccess(
        "MFA Reset Requested",
        `MFA tokens for ${mfaResetTarget.full_name} have been invalidated. They will be forced to re-enroll on next sign-in.`
      );
      refetch();
    } catch (err: any) {
      toastError("Failed to Reset MFA", err?.message || "Operation failed");
    } finally {
      setMfaResetTarget(null);
    }
  };

  const handleRevokeSessionsConfirm = async () => {
    if (!revokeSessionsTarget) return;

    try {
      await api.revokeUserSessions(revokeSessionsTarget.id);
      toastSuccess(
        "Sessions Revoked",
        `All active tokens and sessions for ${revokeSessionsTarget.full_name} have been revoked.`
      );
      refetch();
    } catch (err: any) {
      toastError("Failed to Revoke Sessions", err?.message || "Operation failed");
    } finally {
      setRevokeSessionsTarget(null);
    }
  };

  const handleStatusToggleConfirm = async () => {
    if (!statusToggleTarget) return;

    try {
      await api.updatePlatformUser(statusToggleTarget.user.id, {
        is_active: statusToggleTarget.newStatus,
      });
      toastSuccess(
        `User ${statusToggleTarget.newStatus ? "Activated" : "Deactivated"}`,
        `Account for ${statusToggleTarget.user.full_name} has been updated.`
      );
      refetch();
    } catch (err: any) {
      toastError("Failed to Update User Status", err?.message || "Operation failed");
    } finally {
      setStatusToggleTarget(null);
    }
  };

  const columns: Column<PlatformUserItem>[] = [
    {
      key: "full_name",
      header: "Platform Personnel",
      sortable: true,
      render: (u) => (
        <div className="flex items-center gap-3">
          <div className="w-9 h-9 rounded-xl bg-slate-100 text-slate-700 flex items-center justify-center font-bold text-xs shrink-0 border border-slate-200">
            {u.full_name.charAt(0).toUpperCase()}
          </div>
          <div>
            <div className="font-semibold text-slate-900 text-xs">{u.full_name}</div>
            <div className="flex items-center gap-1.5 text-[11px] text-slate-500 mt-0.5">
              <Mail className="w-3 h-3 text-slate-400" />
              <span>{u.email}</span>
            </div>
          </div>
        </div>
      ),
    },
    {
      key: "role",
      header: "Role Assignment",
      sortable: true,
      render: (u) => (
        <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg text-xs font-semibold bg-slate-100 text-slate-800 border border-slate-200">
          <Shield className="w-3 h-3 text-emerald-600" />
          {u.role.replace("ROLE_", "").replace("_", " ")}
        </span>
      ),
    },
    {
      key: "is_active",
      header: "Account State",
      render: (u) => (
        <span
          className={`inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-xs font-semibold ${
            u.is_active
              ? "bg-emerald-50 text-emerald-700 border border-emerald-200"
              : "bg-red-50 text-red-700 border border-red-200"
          }`}
        >
          {u.is_active ? "Active" : "Deactivated"}
        </span>
      ),
    },
    {
      key: "is_mfa_enabled",
      header: "2FA / MFA",
      render: (u) => (
        <span
          className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-semibold ${
            u.is_mfa_enabled
              ? "bg-emerald-50 text-emerald-800 border border-emerald-200"
              : "bg-amber-50 text-amber-800 border border-amber-200"
          }`}
        >
          {u.is_mfa_enabled ? (
            <>
              <ShieldCheck className="w-3 h-3 text-emerald-600" />
              Enrolled
            </>
          ) : (
            <>
              <AlertTriangle className="w-3 h-3 text-amber-500" />
              Not Enrolled
            </>
          )}
        </span>
      ),
    },
    {
      key: "last_login_at",
      header: "Last Login",
      render: (u) => (
        <div className="text-xs text-slate-500">
          {u.last_login_at
            ? new Date(u.last_login_at).toLocaleDateString("en-IN", {
                day: "2-digit",
                month: "short",
                year: "numeric",
                hour: "2-digit",
                minute: "2-digit",
              })
            : "Never logged in"}
        </div>
      ),
    },
    {
      key: "actions",
      header: "Actions",
      render: (u) => (
        <div className="flex items-center gap-1.5">
          <button
            onClick={() =>
              setStatusToggleTarget({
                user: u,
                newStatus: !u.is_active,
              })
            }
            className={`p-1.5 rounded-lg transition border border-transparent ${
              u.is_active
                ? "text-slate-400 hover:text-red-600 hover:bg-red-50 hover:border-red-200"
                : "text-slate-400 hover:text-emerald-600 hover:bg-emerald-50 hover:border-emerald-200"
            }`}
            title={u.is_active ? "Deactivate User" : "Activate User"}
          >
            <Power className="w-3.5 h-3.5" />
          </button>

          <button
            onClick={() => setMfaResetTarget(u)}
            className="p-1.5 rounded-lg text-slate-400 hover:text-amber-600 hover:bg-amber-50 transition border border-transparent hover:border-amber-200"
            title="Force MFA Re-enrollment"
          >
            <KeyRound className="w-3.5 h-3.5" />
          </button>

          <button
            onClick={() => setRevokeSessionsTarget(u)}
            className="p-1.5 rounded-lg text-slate-400 hover:text-slate-700 hover:bg-slate-100 transition border border-transparent hover:border-slate-200"
            title="Revoke Active Sessions"
          >
            <LogOut className="w-3.5 h-3.5" />
          </button>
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
                <span className="px-2.5 py-0.5 rounded-full text-[11px] font-semibold bg-emerald-100 text-emerald-800 border border-emerald-200">
                  Access Control & Identity
                </span>
              </div>
              <h1 className="text-2xl font-bold tracking-tight text-slate-900 mt-1">
                Platform User Management
              </h1>
              <p className="text-sm text-slate-500 mt-0.5">
                Manage high-privilege Super Admin personnel, enforce 2FA enrollment, and govern
                active session lifecycles.
              </p>
            </div>

            <div className="flex items-center gap-3">
              <button
                onClick={() => refetch()}
                disabled={isFetching}
                className="inline-flex items-center gap-2 px-3.5 py-2 rounded-xl text-xs font-semibold text-slate-700 bg-white border border-slate-200 hover:bg-slate-50 shadow-sm transition disabled:opacity-50"
              >
                <RefreshCw
                  className={`w-3.5 h-3.5 ${isFetching ? "animate-spin text-emerald-600" : ""}`}
                />
                Refresh
              </button>
              <button
                onClick={() => setIsInviteModalOpen(true)}
                className="inline-flex items-center gap-2 px-4 py-2 rounded-xl text-xs font-semibold text-white bg-slate-900 hover:bg-slate-800 shadow-sm transition"
              >
                <UserPlus className="w-4 h-4 text-emerald-400" />
                Invite Platform Admin
              </button>
            </div>
          </div>

          {/* Quick Metrics */}
          <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
            <div className="glass-card p-4 rounded-xl border border-slate-200/80 bg-white">
              <span className="text-xs font-semibold text-slate-500">Total Administrators</span>
              <p className="text-2xl font-bold text-slate-900 mt-1">{userData?.total || 0}</p>
            </div>
            <div className="glass-card p-4 rounded-xl border border-slate-200/80 bg-white">
              <span className="text-xs font-semibold text-emerald-600">Active Accounts</span>
              <p className="text-2xl font-bold text-emerald-600 mt-1">
                {userData?.items.filter((u) => u.is_active).length || 0}
              </p>
            </div>
            <div className="glass-card p-4 rounded-xl border border-slate-200/80 bg-white">
              <span className="text-xs font-semibold text-emerald-700">MFA Enrolled</span>
              <p className="text-2xl font-bold text-emerald-700 mt-1">
                {userData?.items.filter((u) => u.is_mfa_enabled).length || 0}
              </p>
            </div>
            <div className="glass-card p-4 rounded-xl border border-slate-200/80 bg-white">
              <span className="text-xs font-semibold text-amber-600">MFA Pending</span>
              <p className="text-2xl font-bold text-amber-600 mt-1">
                {userData?.items.filter((u) => !u.is_mfa_enabled).length || 0}
              </p>
            </div>
          </div>

          {/* Table */}
          <div className="glass-card rounded-2xl border border-slate-200/80 bg-white overflow-hidden shadow-sm">
            <DataTable
              columns={columns}
              data={userData?.items || []}
              isLoading={isLoading}
              currentPage={page}
              pageSize={pageSize}
              totalItems={userData?.total || 0}
              totalPages={
                userData?.total_pages || Math.ceil((userData?.total || 0) / pageSize) || 1
              }
              onPageChange={setPage}
              onPageSizeChange={setPageSize}
              emptyTitle="No platform users found"
              emptyDescription="No platform personnel matching your criteria."
            />
          </div>
        </div>

        {/* Invite Modal */}
        <InvitePlatformUserModal
          isOpen={isInviteModalOpen}
          onClose={() => setIsInviteModalOpen(false)}
          onSuccess={() => refetch()}
        />

        {/* Force MFA Reset Dialog */}
        <ConfirmationDialog
          isOpen={!!mfaResetTarget}
          onClose={() => setMfaResetTarget(null)}
          onConfirm={handleForceMfaResetConfirm}
          title="Force MFA Re-enrollment"
          description={`Are you sure you want to force MFA re-enrollment for ${mfaResetTarget?.full_name}? Their existing 2FA secret will be invalidated and they will be prompted to re-scan a QR code upon their next login.`}
          confirmText="Yes, Force MFA Reset"
          variant="primary"
        />

        {/* Revoke Sessions Dialog */}
        <ConfirmationDialog
          isOpen={!!revokeSessionsTarget}
          onClose={() => setRevokeSessionsTarget(null)}
          onConfirm={handleRevokeSessionsConfirm}
          title="Revoke Active Sessions"
          description={`Are you sure you want to revoke all active sessions for ${revokeSessionsTarget?.full_name}? The user will be immediately signed out from all browsers.`}
          confirmText="Yes, Revoke Sessions"
          variant="danger"
        />

        {/* Status Toggle Dialog */}
        <ConfirmationDialog
          isOpen={!!statusToggleTarget}
          onClose={() => setStatusToggleTarget(null)}
          onConfirm={handleStatusToggleConfirm}
          title={`${
            statusToggleTarget?.newStatus ? "Activate" : "Deactivate"
          } Platform Administrator`}
          description={`Are you sure you want to ${
            statusToggleTarget?.newStatus ? "activate" : "deactivate"
          } ${statusToggleTarget?.user.full_name}? ${
            !statusToggleTarget?.newStatus
              ? "They will lose all administrative dashboard access immediately."
              : "They will be restored platform access."
          }`}
          confirmText={`Yes, ${statusToggleTarget?.newStatus ? "Activate" : "Deactivate"}`}
          variant={statusToggleTarget?.newStatus ? "primary" : "danger"}
        />
      </DashboardShell>
    </SuperAdminGuard>
  );
}
