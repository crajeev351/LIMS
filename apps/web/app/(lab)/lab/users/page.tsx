"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import {
  ChevronRight,
  Mail,
  RefreshCw,
  Search,
  ShieldAlert,
  Trash2,
  UserCheck,
  UserMinus,
  UserPlus,
  Users,
  XCircle,
} from "lucide-react";
import { useLabAuth } from "@/modules/auth/LabAuthProvider";
import { LabGuard } from "@/modules/auth/LabGuard";
import { DashboardShell } from "@/components/layout/DashboardShell";
import { labNavItems } from "@/modules/lab/navigation";
import { DataTable, type Column } from "@/components/ui/DataTable";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { ConfirmationDialog } from "@/components/ui/ConfirmationDialog";
import { useToast } from "@/components/ui/Toast";
import { api } from "@/services/api";
import type {
  LabInvitationItem,
  LabRoleItem,
  LabSectionItem,
  LabUserListItem,
} from "@lims/shared-types";

export default function LabUsersDirectoryPage() {
  const { user, laboratory, logout, isAuthenticated, isLoading: isAuthLoading } = useLabAuth();
  const { success: toastSuccess, error: toastError } = useToast();

  const [activeTab, setActiveTab] = useState<"users" | "invitations">("users");

  // Users State
  const [users, setUsers] = useState<LabUserListItem[]>([]);
  const [isLoadingUsers, setIsLoadingUsers] = useState(true);
  const [totalUsers, setTotalUsers] = useState(0);
  const [userPage, setUserPage] = useState(1);
  const [userSearch, setUserSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState<string>("");
  const [roleFilter, setRoleFilter] = useState<string>("");
  const [sectionFilter, setSectionFilter] = useState<string>("");

  // Invitations State
  const [invitations, setInvitations] = useState<LabInvitationItem[]>([]);
  const [isLoadingInvites, setIsLoadingInvites] = useState(false);
  const [totalInvites, setTotalInvites] = useState(0);
  const [invitePage, setInvitePage] = useState(1);
  const [inviteSearch, setInviteSearch] = useState("");

  // Filter Lookups
  const [roles, setRoles] = useState<LabRoleItem[]>([]);
  const [sections, setSections] = useState<LabSectionItem[]>([]);

  // Action Dialog State
  const [dialogState, setDialogState] = useState<{
    isOpen: boolean;
    title: string;
    message: string;
    confirmText: string;
    variant: "danger" | "warning" | "primary";
    action: () => Promise<void>;
  }>({
    isOpen: false,
    title: "",
    message: "",
    confirmText: "Confirm",
    variant: "primary",
    action: async () => {},
  });

  // Load Filter Lookups
  useEffect(() => {
    if (isAuthLoading || !isAuthenticated) return;
    async function fetchLookups() {
      try {
        const [rolesData, sectionsData] = await Promise.all([
          api.getLabRoles(),
          api.getLabSections(),
        ]);
        setRoles(Array.isArray(rolesData) ? rolesData : (rolesData as any)?.roles || []);
        setSections(
          Array.isArray(sectionsData) ? sectionsData : (sectionsData as any)?.sections || []
        );
      } catch (err: any) {
        console.error("Failed to load roles or sections lookup:", err);
      }
    }
    fetchLookups();
  }, [isAuthLoading, isAuthenticated]);

  // Fetch Users
  const fetchUsers = async () => {
    setIsLoadingUsers(true);
    try {
      const res = await api.getLabUsers({
        page: userPage,
        page_size: 10,
        search: userSearch || undefined,
        status: statusFilter || undefined,
        role_id: roleFilter || undefined,
        section_id: sectionFilter || undefined,
      });
      const items = res?.items || (res as any)?.users || (Array.isArray(res) ? res : []);
      setUsers(items);
      setTotalUsers(res?.total ?? items.length);
    } catch (err: any) {
      toastError("Failed to fetch employees", err?.message || "Could not retrieve employee list");
    } finally {
      setIsLoadingUsers(false);
    }
  };

  // Fetch Invitations
  const fetchInvitations = async () => {
    setIsLoadingInvites(true);
    try {
      const res = await api.getLabInvitations({
        page: invitePage,
        page_size: 10,
        search: inviteSearch || undefined,
      });
      const items = res?.items || (res as any)?.invitations || (Array.isArray(res) ? res : []);
      setInvitations(items);
      setTotalInvites(res?.total ?? items.length);
    } catch (err: any) {
      toastError("Failed to fetch invitations", err?.message || "Could not retrieve invitations");
    } finally {
      setIsLoadingInvites(false);
    }
  };

  useEffect(() => {
    if (isAuthLoading || !isAuthenticated) return;
    if (activeTab === "users") {
      fetchUsers();
    } else {
      fetchInvitations();
    }
  }, [
    isAuthLoading,
    isAuthenticated,
    activeTab,
    userPage,
    userSearch,
    statusFilter,
    roleFilter,
    sectionFilter,
    invitePage,
    inviteSearch,
  ]);

  // Status Change Handlers
  const handleSuspendUser = (target: LabUserListItem) => {
    setDialogState({
      isOpen: true,
      title: "Suspend Employee Access",
      message: `Are you sure you want to suspend access for ${target.full_name} (${target.employee_id})? All their active sessions will be terminated immediately.`,
      confirmText: "Suspend Access",
      variant: "danger",
      action: async () => {
        try {
          await api.suspendLabUser(target.membership_id, {
            reason: "Administrative suspension by Lab Admin",
          });
          toastSuccess("Employee Suspended", `${target.full_name} has been suspended.`);
          fetchUsers();
        } catch (err: any) {
          toastError("Suspension Failed", err?.message || "Could not suspend employee");
        }
      },
    });
  };

  const handleActivateUser = (target: LabUserListItem) => {
    setDialogState({
      isOpen: true,
      title: "Reactivate Employee Access",
      message: `Reactivate facility access for ${target.full_name}? The user will be able to sign in immediately.`,
      confirmText: "Reactivate",
      variant: "primary",
      action: async () => {
        try {
          await api.activateLabUser(target.membership_id);
          toastSuccess("Employee Reactivated", `${target.full_name} is now active.`);
          fetchUsers();
        } catch (err: any) {
          toastError("Reactivation Failed", err?.message || "Could not reactivate employee");
        }
      },
    });
  };

  const handleDeactivateUser = (target: LabUserListItem) => {
    setDialogState({
      isOpen: true,
      title: "Deactivate Employee",
      message: `Are you sure you want to deactivate ${target.full_name}? This prevents all future logins. (Last active Lab Admin cannot be deactivated).`,
      confirmText: "Deactivate",
      variant: "danger",
      action: async () => {
        try {
          await api.deactivateLabUser(target.membership_id, {
            reason: "Administrative deactivation by Lab Admin",
          });
          toastSuccess("Employee Deactivated", `${target.full_name} has been deactivated.`);
          fetchUsers();
        } catch (err: any) {
          toastError("Deactivation Failed", err?.message || "Could not deactivate employee");
        }
      },
    });
  };

  const handleDeleteUser = (target: LabUserListItem) => {
    setDialogState({
      isOpen: true,
      title: "Delete Employee",
      message: `Are you sure you want to permanently delete ${target.full_name} (${target.employee_id})? All facility permissions, assignments, and account records will be removed. (Last active Lab Admin cannot be deleted).`,
      confirmText: "Delete Permanently",
      variant: "danger",
      action: async () => {
        try {
          await api.deleteLabUser(target.membership_id);
          toastSuccess("Employee Deleted", `${target.full_name} has been permanently deleted.`);
          fetchUsers();
        } catch (err: any) {
          toastError("Delete Failed", err?.message || "Could not delete employee");
        }
      },
    });
  };

  const handleRevokeInvitation = (inv: LabInvitationItem) => {
    setDialogState({
      isOpen: true,
      title: "Revoke Pending Invitation",
      message: `Are you sure you want to revoke the onboarding invitation sent to ${inv.email}? The registration link will become immediately invalid.`,
      confirmText: "Revoke Invite",
      variant: "danger",
      action: async () => {
        try {
          await api.revokeLabInvitation(inv.id);
          toastSuccess("Invitation Revoked", `Revoked invitation for ${inv.email}.`);
          fetchInvitations();
        } catch (err: any) {
          toastError("Revocation Failed", err?.message || "Could not revoke invitation");
        }
      },
    });
  };

  const handleResendInvitation = async (inv: LabInvitationItem) => {
    try {
      const res = await api.resendLabInvitation(inv.id);
      const url = res?.raw_invitation_url;
      if (url && typeof navigator !== "undefined" && navigator.clipboard) {
        try {
          await navigator.clipboard.writeText(url);
          toastSuccess(
            "Invitation Dispatched & Link Copied",
            `A fresh link was sent to ${inv.email} and automatically copied to your clipboard!`
          );
        } catch {
          toastSuccess(
            "Invitation Dispatched",
            `A fresh invitation link was sent to ${inv.email}.`
          );
        }
      } else {
        toastSuccess("Invitation Dispatched", `A fresh invitation link was sent to ${inv.email}.`);
      }
      fetchInvitations();
    } catch (err: any) {
      toastError("Resend Failed", err?.message || "Could not resend invitation");
    }
  };

  // User Table Columns
  const userColumns: Column<LabUserListItem>[] = [
    {
      key: "employee",
      header: "Employee",
      render: (u) => (
        <div className="flex items-center gap-3">
          <div className="w-9 h-9 rounded-xl bg-gradient-to-br from-[#003EED] to-[#0033C7] text-white flex items-center justify-center font-bold text-xs shadow-2xs">
            {(u.full_name || "U")
              .split(" ")
              .map((n) => n[0])
              .join("")
              .slice(0, 2)
              .toUpperCase()}
          </div>
          <div>
            <Link
              href={`/lab/users/${u.membership_id}`}
              className="text-xs font-bold text-[#0E0E0F] hover:text-[#003EED] transition"
            >
              {u.full_name}
            </Link>
            <div className="flex items-center gap-2 mt-0.5">
              <span className="text-2xs font-mono text-[#8794A2]">{u.employee_id}</span>
              <span className="text-2xs text-[#8794A2]">•</span>
              <span className="text-2xs text-[#8794A2]">{u.email}</span>
            </div>
          </div>
        </div>
      ),
    },
    {
      key: "roles",
      header: "Roles & Privileges",
      render: (u) => {
        const rolesList = (u.roles as any[]) || [];
        return (
          <div className="flex flex-wrap gap-1.5">
            {rolesList.map((r: any) => {
              const code = r.role_code || r.code || "";
              const name = r.role_name || r.name || code;
              return (
                <span
                  key={r.role_id || r.id || code}
                  className={`inline-flex items-center px-2 py-0.5 rounded-md text-2xs font-semibold ${
                    code === "LAB_ADMIN"
                      ? "bg-purple-50 text-purple-700 border border-purple-200"
                      : "bg-blue-50 text-[#003EED] border border-blue-200"
                  }`}
                >
                  {name}
                </span>
              );
            })}
            {u.is_initial_admin && (
              <span className="inline-flex items-center px-2 py-0.5 rounded-md text-2xs font-bold bg-amber-50 text-amber-700 border border-amber-200">
                Initial Admin
              </span>
            )}
          </div>
        );
      },
    },
    {
      key: "section",
      header: "Department / Section",
      render: (u) => {
        const sectionAssignments = (u.section_assignments as any[]) || (u as any).sections || [];
        const primary = sectionAssignments.find((s: any) => s.is_primary);
        const sectionName = primary
          ? primary.section_name || primary.name
          : sectionAssignments[0]?.section_name ||
            sectionAssignments[0]?.name ||
            u.department ||
            "General Lab";
        return (
          <div className="space-y-0.5">
            <span className="text-xs font-semibold text-[#0E0E0F] block">{sectionName}</span>
            <span className="text-2xs text-[#8794A2]">
              {u.designation || "Diagnostic Specialist"}
            </span>
          </div>
        );
      },
    },
    {
      key: "manager",
      header: "Reports To",
      render: (u) => {
        const managerName = u.manager_name || (u as any).reporting_manager?.full_name;
        return (
          <span className="text-xs text-[#0E0E0F] font-medium">
            {managerName || <span className="text-[#8794A2] italic">Self / Laboratory Head</span>}
          </span>
        );
      },
    },
    {
      key: "status",
      header: "Status",
      render: (u) => <StatusBadge status={u.status} size="sm" />,
    },
    {
      key: "actions",
      header: "Actions",
      align: "right",
      render: (u) => (
        <div className="flex items-center justify-end gap-1.5">
          <Link
            href={`/lab/users/${u.membership_id}`}
            className="p-1.5 rounded-lg text-[#8794A2] hover:text-[#003EED] hover:bg-[#EDF0F3] transition"
            title="View Details"
          >
            <ChevronRight className="w-4 h-4" />
          </Link>

          {u.status === "ACTIVE" && (
            <button
              type="button"
              onClick={() => handleSuspendUser(u)}
              className="p-1.5 rounded-lg text-[#8794A2] hover:text-amber-600 hover:bg-amber-50 transition"
              title="Suspend Access"
            >
              <ShieldAlert className="w-4 h-4" />
            </button>
          )}

          {u.status === "SUSPENDED" && (
            <button
              type="button"
              onClick={() => handleActivateUser(u)}
              className="p-1.5 rounded-lg text-[#8794A2] hover:text-emerald-600 hover:bg-emerald-50 transition"
              title="Reactivate Access"
            >
              <UserCheck className="w-4 h-4" />
            </button>
          )}

          {u.status !== "DEACTIVATED" && (
            <button
              type="button"
              onClick={() => handleDeactivateUser(u)}
              className="p-1.5 rounded-lg text-[#8794A2] hover:text-rose-600 hover:bg-rose-50 transition"
              title="Deactivate Account"
            >
              <UserMinus className="w-4 h-4" />
            </button>
          )}

          <button
            type="button"
            onClick={() => handleDeleteUser(u)}
            className="p-1.5 rounded-lg text-[#8794A2] hover:text-red-600 hover:bg-red-50 transition"
            title="Delete Employee"
          >
            <Trash2 className="w-4 h-4" />
          </button>
        </div>
      ),
    },
  ];

  // Invitations Table Columns
  const inviteColumns: Column<LabInvitationItem>[] = [
    {
      key: "invitee",
      header: "Invitee",
      render: (inv) => (
        <div className="space-y-0.5">
          <span className="text-xs font-bold text-[#0E0E0F] block">
            {inv.full_name || "Prospective Employee"}
          </span>
          <span className="text-2xs text-[#8794A2] font-mono">{inv.email}</span>
        </div>
      ),
    },
    {
      key: "role",
      header: "Designated Role",
      render: (inv) => (
        <span className="inline-flex items-center px-2 py-0.5 rounded-md text-2xs font-semibold bg-blue-50 text-[#003EED] border border-blue-200">
          {inv.role_name || "Technician"}
        </span>
      ),
    },
    {
      key: "status",
      header: "Invitation Status",
      render: (inv) => <StatusBadge status={inv.status} size="sm" />,
    },
    {
      key: "dates",
      header: "Sent / Cutoff",
      render: (inv) => (
        <div className="text-2xs text-[#8794A2] space-y-0.5">
          <div>Sent: {new Date(inv.created_at).toLocaleDateString()}</div>
          <div>Expires: {new Date(inv.expires_at).toLocaleString()}</div>
        </div>
      ),
    },
    {
      key: "actions",
      header: "Actions",
      align: "right",
      render: (inv) => (
        <div className="flex items-center justify-end gap-2">
          {inv.status === "PENDING" && (
            <>
              <button
                type="button"
                onClick={() => handleResendInvitation(inv)}
                className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border border-[#EDF0F3] bg-white text-2xs font-semibold text-[#0E0E0F] hover:bg-[#EDF0F3]/50 transition"
              >
                <RefreshCw className="w-3 h-3 text-[#003EED]" />
                <span>Resend</span>
              </button>
              <button
                type="button"
                onClick={() => handleRevokeInvitation(inv)}
                className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border border-rose-200 bg-rose-50/50 text-2xs font-semibold text-rose-700 hover:bg-rose-100 transition"
              >
                <XCircle className="w-3 h-3" />
                <span>Revoke</span>
              </button>
            </>
          )}
        </div>
      ),
    },
  ];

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
          {/* Header */}
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
            <div>
              <h2 className="text-xl font-bold tracking-tight text-[#0E0E0F] flex items-center gap-2">
                <Users className="w-5 h-5 text-[#003EED]" />
                <span>Employee & User Directory</span>
              </h2>
              <p className="text-xs text-[#8794A2] mt-0.5">
                Manage laboratory staff, assign multi-role privileges, configure reporting
                hierarchies, and track onboarding invitations.
              </p>
            </div>

            <Link
              href="/lab/users/invite"
              className="inline-flex items-center gap-2 px-4 py-2 rounded-xl text-xs font-bold text-white bg-[#003EED] hover:bg-[#0033C7] shadow-sm shadow-[#003EED]/20 transition shrink-0"
            >
              <UserPlus className="w-4 h-4" />
              <span>Invite New Employee</span>
            </Link>
          </div>

          {/* Navigation Tabs */}
          <div className="flex border-b border-[#EDF0F3] gap-6 text-xs font-bold">
            <button
              type="button"
              onClick={() => setActiveTab("users")}
              className={`pb-3 relative flex items-center gap-2 transition ${
                activeTab === "users" ? "text-[#003EED]" : "text-[#8794A2] hover:text-[#0E0E0F]"
              }`}
            >
              <Users className="w-4 h-4" />
              <span>Active Staff Directory</span>
              <span className="ml-1 px-1.5 py-0.5 rounded-full text-2xs bg-[#EDF0F3] text-[#0E0E0F]">
                {totalUsers}
              </span>
              {activeTab === "users" && (
                <span className="absolute bottom-0 left-0 right-0 h-0.5 bg-[#003EED] rounded-full" />
              )}
            </button>

            <button
              type="button"
              onClick={() => setActiveTab("invitations")}
              className={`pb-3 relative flex items-center gap-2 transition ${
                activeTab === "invitations"
                  ? "text-[#003EED]"
                  : "text-[#8794A2] hover:text-[#0E0E0F]"
              }`}
            >
              <Mail className="w-4 h-4" />
              <span>Onboarding Invitations</span>
              <span className="ml-1 px-1.5 py-0.5 rounded-full text-2xs bg-[#EDF0F3] text-[#0E0E0F]">
                {totalInvites}
              </span>
              {activeTab === "invitations" && (
                <span className="absolute bottom-0 left-0 right-0 h-0.5 bg-[#003EED] rounded-full" />
              )}
            </button>
          </div>

          {/* TAB 1: USERS DIRECTORY */}
          {activeTab === "users" && (
            <div className="space-y-4">
              {/* Filter Toolbar */}
              <div className="grid grid-cols-1 sm:grid-cols-4 gap-3">
                <div className="relative">
                  <Search className="w-4 h-4 text-[#8794A2] absolute left-3 top-2.5" />
                  <input
                    type="text"
                    placeholder="Search by name, ID, or email..."
                    value={userSearch}
                    onChange={(e) => {
                      setUserSearch(e.target.value);
                      setUserPage(1);
                    }}
                    className="w-full pl-9 pr-3 py-2 text-xs rounded-xl border border-[#EDF0F3] bg-white text-[#0E0E0F] placeholder-[#8794A2] focus:outline-none focus:ring-1 focus:ring-[#003EED]"
                  />
                </div>

                <select
                  value={statusFilter}
                  onChange={(e) => {
                    setStatusFilter(e.target.value);
                    setUserPage(1);
                  }}
                  className="px-3 py-2 text-xs rounded-xl border border-[#EDF0F3] bg-white text-[#0E0E0F] focus:outline-none focus:ring-1 focus:ring-[#003EED]"
                >
                  <option value="">All Statuses</option>
                  <option value="ACTIVE">Active</option>
                  <option value="SUSPENDED">Suspended</option>
                  <option value="DEACTIVATED">Deactivated</option>
                  <option value="INVITED">Invited</option>
                </select>

                <select
                  value={roleFilter}
                  onChange={(e) => {
                    setRoleFilter(e.target.value);
                    setUserPage(1);
                  }}
                  className="px-3 py-2 text-xs rounded-xl border border-[#EDF0F3] bg-white text-[#0E0E0F] focus:outline-none focus:ring-1 focus:ring-[#003EED]"
                >
                  <option value="">All Roles</option>
                  {(roles || []).map((r) => (
                    <option key={r.id} value={r.id}>
                      {r.name}
                    </option>
                  ))}
                </select>

                <select
                  value={sectionFilter}
                  onChange={(e) => {
                    setSectionFilter(e.target.value);
                    setUserPage(1);
                  }}
                  className="px-3 py-2 text-xs rounded-xl border border-[#EDF0F3] bg-white text-[#0E0E0F] focus:outline-none focus:ring-1 focus:ring-[#003EED]"
                >
                  <option value="">All Sections</option>
                  {(sections || []).map((s) => (
                    <option key={s.id} value={s.id}>
                      {s.name}
                    </option>
                  ))}
                </select>
              </div>

              {/* Data Table */}
              <DataTable
                columns={userColumns}
                data={users || []}
                isLoading={isLoadingUsers}
                currentPage={userPage}
                totalPages={Math.ceil(totalUsers / 10) || 1}
                totalItems={totalUsers}
                pageSize={10}
                onPageChange={setUserPage}
                emptyTitle="No Employees Found"
                emptyDescription="No employees matched your search and filter parameters."
              />
            </div>
          )}

          {/* TAB 2: INVITATIONS */}
          {activeTab === "invitations" && (
            <div className="space-y-4">
              <div className="max-w-md relative">
                <Search className="w-4 h-4 text-[#8794A2] absolute left-3 top-2.5" />
                <input
                  type="text"
                  placeholder="Search invitations by email or name..."
                  value={inviteSearch}
                  onChange={(e) => {
                    setInviteSearch(e.target.value);
                    setInvitePage(1);
                  }}
                  className="w-full pl-9 pr-3 py-2 text-xs rounded-xl border border-[#EDF0F3] bg-white text-[#0E0E0F] placeholder-[#8794A2] focus:outline-none focus:ring-1 focus:ring-[#003EED]"
                />
              </div>

              <DataTable
                columns={inviteColumns}
                data={invitations || []}
                isLoading={isLoadingInvites}
                currentPage={invitePage}
                totalPages={Math.ceil(totalInvites / 10) || 1}
                totalItems={totalInvites}
                pageSize={10}
                onPageChange={setInvitePage}
                emptyTitle="No Pending Invitations"
                emptyDescription="There are no active or pending onboarding invitations for this facility."
              />
            </div>
          )}
        </div>

        {/* Global Confirmation Dialog */}
        <ConfirmationDialog
          isOpen={dialogState.isOpen}
          title={dialogState.title}
          description={dialogState.message}
          confirmText={dialogState.confirmText}
          variant={dialogState.variant === "warning" ? "primary" : dialogState.variant}
          onConfirm={async () => {
            await dialogState.action();
            setDialogState((prev) => ({ ...prev, isOpen: false }));
          }}
          onClose={() => setDialogState((prev) => ({ ...prev, isOpen: false }))}
        />
      </DashboardShell>
    </LabGuard>
  );
}
