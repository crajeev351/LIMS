"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { ArrowLeft, FolderTree, KeyRound, Laptop, Save, Shield, Trash2, User } from "lucide-react";
import { useLabAuth } from "@/modules/auth/LabAuthProvider";
import { LabGuard } from "@/modules/auth/LabGuard";
import { DashboardShell } from "@/components/layout/DashboardShell";
import { labNavItems } from "@/modules/lab/navigation";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { ConfirmationDialog } from "@/components/ui/ConfirmationDialog";
import { LoadingSpinner } from "@/components/feedback/LoadingSpinner";
import { useToast } from "@/components/ui/Toast";
import { api } from "@/services/api";
import type {
  LabRoleItem,
  LabSectionItem,
  LabUserDetail,
  LabUserListItem,
  LabUserSessionItem,
} from "@lims/shared-types";

export default function LabUserDetailPage() {
  const params = useParams();
  const membershipId = params.id as string;

  const {
    user: currentAuthUser,
    laboratory,
    logout,
    isAuthenticated,
    isLoading: isAuthLoading,
  } = useLabAuth();
  const { success: toastSuccess, error: toastError } = useToast();

  const [employee, setEmployee] = useState<LabUserDetail | null>(null);
  const [sessions, setSessions] = useState<LabUserSessionItem[]>([]);
  const [roles, setRoles] = useState<LabRoleItem[]>([]);
  const [sections, setSections] = useState<LabSectionItem[]>([]);
  const [potentialManagers, setPotentialManagers] = useState<LabUserListItem[]>([]);

  const [isLoading, setIsLoading] = useState(true);
  const [isSaving, setIsSaving] = useState(false);

  // Edit Form State
  const [fullName, setFullName] = useState("");
  const [designation, setDesignation] = useState("");
  const [department, setDepartment] = useState("");
  const [mobileNumber, setMobileNumber] = useState("");
  const [managerId, setManagerId] = useState<string>("");
  const [selectedRoleIds, setSelectedRoleIds] = useState<string[]>([]);
  const [selectedSectionIds, setSelectedSectionIds] = useState<
    { section_id: string; is_primary: boolean }[]
  >([]);
  const [qualifications, setQualifications] = useState("");
  const [bio, setBio] = useState("");

  // Dialog State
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

  const loadData = async () => {
    setIsLoading(true);
    try {
      const [empData, sessData, rolesData, sectionsData, allUsers] = await Promise.all([
        api.getLabUser(membershipId),
        api.getLabUserSessions(membershipId),
        api.getLabRoles(),
        api.getLabSections(),
        api.getLabUsers({ page_size: 100 }),
      ]);

      const userItems =
        allUsers?.items || (allUsers as any)?.users || (Array.isArray(allUsers) ? allUsers : []);
      setEmployee(empData);
      setSessions(Array.isArray(sessData) ? sessData : (sessData as any)?.items || []);
      setRoles(Array.isArray(rolesData) ? rolesData : (rolesData as any)?.roles || []);
      setSections(
        Array.isArray(sectionsData) ? sectionsData : (sectionsData as any)?.sections || []
      );
      setPotentialManagers(
        userItems.filter((u: any) => u.membership_id !== membershipId && u.id !== empData.id)
      );

      // Populate form
      setFullName(empData.full_name || "");
      setDesignation(empData.designation || "");
      setDepartment(empData.department || "");
      setMobileNumber(empData.mobile_number || "");
      setManagerId(empData.reporting_manager?.id || (empData as any).manager_membership_id || "");

      const rolesList = (empData.roles as any[]) || [];
      setSelectedRoleIds(rolesList.map((r: any) => r.role_id || r.id));

      const sectionsList =
        (empData.section_assignments as any[]) || (empData as any).sections || [];
      setSelectedSectionIds(
        sectionsList.map((s: any) => ({
          section_id: s.section_id || s.id,
          is_primary: s.is_primary ?? false,
        }))
      );
      setQualifications((empData as any).qualifications || "");
      setBio((empData as any).bio || "");
    } catch (err: any) {
      toastError("Failed to load employee profile", err?.message || "Could not retrieve user");
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    if (!isAuthLoading && isAuthenticated && membershipId) {
      loadData();
    }
  }, [isAuthLoading, isAuthenticated, membershipId]);

  const handleSaveProfile = async (e: React.FormEvent) => {
    e.preventDefault();
    setIsSaving(true);
    try {
      const updatePayload: any = {
        full_name: fullName.trim(),
        designation: designation.trim() || null,
        department: department.trim() || null,
        mobile_number: mobileNumber.trim(),
        role_ids: selectedRoleIds,
        section_ids: selectedSectionIds.map((s) => s.section_id),
      };
      if (managerId) {
        updatePayload.reporting_manager_id = managerId;
      } else {
        updatePayload.clear_reporting_manager = true;
      }

      const updated = await api.updateLabUser(membershipId, updatePayload);

      setEmployee(updated);
      toastSuccess("Profile Updated", "Employee profile and privileges saved successfully.");
    } catch (err: any) {
      toastError("Save Failed", err?.message || "Could not update employee");
    } finally {
      setIsSaving(false);
    }
  };

  const handleRoleToggle = (roleId: string) => {
    setSelectedRoleIds((prev) =>
      prev.includes(roleId) ? prev.filter((id) => id !== roleId) : [...prev, roleId]
    );
  };

  const handleSectionToggle = (sectionId: string) => {
    setSelectedSectionIds((prev) => {
      const exists = prev.find((s) => s.section_id === sectionId);
      if (exists) {
        return prev.filter((s) => s.section_id !== sectionId);
      }
      return [...prev, { section_id: sectionId, is_primary: prev.length === 0 }];
    });
  };

  const handleSetPrimarySection = (sectionId: string) => {
    setSelectedSectionIds((prev) =>
      prev.map((s) => ({
        ...s,
        is_primary: s.section_id === sectionId,
      }))
    );
  };

  const handleRevokeSession = async (sessionId: string) => {
    try {
      await api.revokeLabUserSession(membershipId, sessionId);
      toastSuccess("Session Revoked", "The device session was terminated.");
      setSessions((prev) => prev.filter((s) => s.id !== sessionId));
    } catch (err: any) {
      toastError("Revocation Failed", err?.message || "Could not terminate session");
    }
  };

  const handleRevokeAllSessions = () => {
    setDialogState({
      isOpen: true,
      title: "Terminate All Active Sessions",
      message: `Revoke all active logins and refresh tokens for ${employee?.full_name}? The user will be required to log in again on all devices.`,
      confirmText: "Terminate All",
      variant: "danger",
      action: async () => {
        try {
          await api.revokeAllLabUserSessions(membershipId, { keep_current: false });
          toastSuccess("All Sessions Revoked", "Terminated all active employee logins.");
          setSessions([]);
        } catch (err: any) {
          toastError("Failed", err?.message || "Could not revoke sessions");
        }
      },
    });
  };

  const handleDeleteEmployee = () => {
    setDialogState({
      isOpen: true,
      title: "Delete Employee",
      message: `Are you sure you want to permanently delete ${employee?.full_name}? All account associations, permissions, and session records will be removed. This action cannot be undone.`,
      confirmText: "Delete Permanently",
      variant: "danger",
      action: async () => {
        try {
          await api.deleteLabUser(membershipId);
          toastSuccess("Employee Deleted", `${employee?.full_name} has been deleted.`);
          window.location.href = "/lab/users";
        } catch (err: any) {
          toastError("Delete Failed", err?.message || "Could not delete employee");
        }
      },
    });
  };

  if (isLoading) {
    return (
      <LabGuard>
        <DashboardShell
          portalType="lab"
          portalTitle={laboratory?.name || "Laboratory Admin"}
          navItems={labNavItems}
          userFullName={currentAuthUser?.fullName}
          userEmail={currentAuthUser?.email}
          userRole={currentAuthUser?.role}
          onLogout={logout}
        >
          <div className="flex items-center justify-center min-h-[400px]">
            <LoadingSpinner size="lg" />
          </div>
        </DashboardShell>
      </LabGuard>
    );
  }

  if (!employee) {
    return (
      <LabGuard>
        <DashboardShell
          portalType="lab"
          portalTitle={laboratory?.name || "Laboratory Admin"}
          navItems={labNavItems}
          userFullName={currentAuthUser?.fullName}
          userEmail={currentAuthUser?.email}
          userRole={currentAuthUser?.role}
          onLogout={logout}
        >
          <div className="p-8 text-center space-y-4">
            <h3 className="text-base font-bold text-[#0E0E0F]">Employee Not Found</h3>
            <p className="text-xs text-[#8794A2]">
              The requested employee record does not exist or has been removed.
            </p>
            <Link
              href="/lab/users"
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl text-xs font-bold text-white bg-[#003EED]"
            >
              <ArrowLeft className="w-4 h-4" />
              <span>Back to Directory</span>
            </Link>
          </div>
        </DashboardShell>
      </LabGuard>
    );
  }

  return (
    <LabGuard>
      <DashboardShell
        portalType="lab"
        portalTitle={laboratory?.name || "Laboratory Admin"}
        navItems={labNavItems}
        userFullName={currentAuthUser?.fullName}
        userEmail={currentAuthUser?.email}
        userRole={currentAuthUser?.role}
        onLogout={logout}
      >
        <div className="space-y-6 max-w-5xl">
          {/* Header & Back Link */}
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
            <div className="flex items-center gap-3">
              <Link
                href="/lab/users"
                className="p-2 rounded-xl border border-[#EDF0F3] bg-white text-[#0E0E0F] hover:bg-[#EDF0F3]/50 transition"
              >
                <ArrowLeft className="w-4 h-4" />
              </Link>
              <div>
                <div className="flex items-center gap-2">
                  <h2 className="text-xl font-bold tracking-tight text-[#0E0E0F]">
                    {employee.full_name}
                  </h2>
                  <StatusBadge status={employee.status} size="sm" />
                </div>
                <div className="flex items-center gap-2 text-2xs text-[#8794A2] mt-0.5">
                  <span className="font-mono">{employee.employee_id}</span>
                  <span>•</span>
                  <span>{employee.email}</span>
                  <span>•</span>
                  <span>Permission Version: v{employee.permission_version}</span>
                </div>
              </div>
            </div>

            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={handleRevokeAllSessions}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl border border-[#EDF0F3] bg-white text-xs font-semibold text-rose-700 hover:bg-rose-50 transition"
              >
                <Shield className="w-3.5 h-3.5" />
                <span>Revoke All Sessions</span>
              </button>
              <button
                type="button"
                onClick={handleDeleteEmployee}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl border border-red-200 bg-red-50 text-xs font-semibold text-red-700 hover:bg-red-100 transition"
              >
                <Trash2 className="w-3.5 h-3.5" />
                <span>Delete Employee</span>
              </button>
            </div>
          </div>

          <form onSubmit={handleSaveProfile} className="space-y-6">
            {/* Top Grid: Personal & Organizational Details */}
            <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
              {/* Left Column: Core Identity */}
              <div className="glass-card p-6 rounded-2xl space-y-4 lg:col-span-2">
                <h3 className="text-sm font-bold text-[#0E0E0F] flex items-center gap-2 border-b border-[#EDF0F3] pb-3">
                  <User className="w-4 h-4 text-[#003EED]" />
                  <span>Employee Identity & Contact Details</span>
                </h3>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                  <div>
                    <label className="text-2xs font-bold uppercase tracking-wider text-[#8794A2] block mb-1">
                      Full Name *
                    </label>
                    <input
                      type="text"
                      value={fullName}
                      onChange={(e) => setFullName(e.target.value)}
                      required
                      className="w-full px-3 py-2 text-xs rounded-xl border border-[#EDF0F3] bg-white text-[#0E0E0F] focus:outline-none focus:ring-1 focus:ring-[#003EED]"
                    />
                  </div>

                  <div>
                    <label className="text-2xs font-bold uppercase tracking-wider text-[#8794A2] block mb-1">
                      Official Email Address (Locked)
                    </label>
                    <input
                      type="email"
                      value={employee.email}
                      disabled
                      className="w-full px-3 py-2 text-xs rounded-xl border border-[#EDF0F3] bg-[#EDF0F3]/30 text-[#8794A2] cursor-not-allowed"
                    />
                  </div>

                  <div>
                    <label className="text-2xs font-bold uppercase tracking-wider text-[#8794A2] block mb-1">
                      Mobile Number *
                    </label>
                    <input
                      type="text"
                      value={mobileNumber}
                      onChange={(e) => setMobileNumber(e.target.value)}
                      required
                      className="w-full px-3 py-2 text-xs rounded-xl border border-[#EDF0F3] bg-white text-[#0E0E0F] focus:outline-none focus:ring-1 focus:ring-[#003EED]"
                    />
                  </div>

                  <div>
                    <label className="text-2xs font-bold uppercase tracking-wider text-[#8794A2] block mb-1">
                      Designation / Title
                    </label>
                    <input
                      type="text"
                      value={designation}
                      onChange={(e) => setDesignation(e.target.value)}
                      placeholder="e.g. Senior Pathologist"
                      className="w-full px-3 py-2 text-xs rounded-xl border border-[#EDF0F3] bg-white text-[#0E0E0F] focus:outline-none focus:ring-1 focus:ring-[#003EED]"
                    />
                  </div>

                  <div>
                    <label className="text-2xs font-bold uppercase tracking-wider text-[#8794A2] block mb-1">
                      Department Name
                    </label>
                    <input
                      type="text"
                      list="dept-options"
                      value={department}
                      onChange={(e) => setDepartment(e.target.value)}
                      placeholder="e.g. Building Materials, Test"
                      className="w-full px-3 py-2 text-xs rounded-xl border border-[#EDF0F3] bg-white text-[#0E0E0F] focus:outline-none focus:ring-1 focus:ring-[#003EED]"
                    />
                    <datalist id="dept-options">
                      {sections.map((s) => (
                        <option key={s.id} value={s.name} />
                      ))}
                    </datalist>
                  </div>

                  <div>
                    <label className="text-2xs font-bold uppercase tracking-wider text-[#8794A2] block mb-1">
                      Reports To (Manager)
                    </label>
                    <select
                      value={managerId}
                      onChange={(e) => setManagerId(e.target.value)}
                      className="w-full px-3 py-2 text-xs rounded-xl border border-[#EDF0F3] bg-white text-[#0E0E0F] focus:outline-none focus:ring-1 focus:ring-[#003EED]"
                    >
                      <option value="">No Manager (Self / Facility Head)</option>
                      {(potentialManagers || []).map((m: any) => (
                        <option key={m.id || m.membership_id} value={m.id || m.membership_id}>
                          {m.full_name} ({m.designation || "Staff"})
                        </option>
                      ))}
                    </select>
                  </div>
                </div>

                <div>
                  <label className="text-2xs font-bold uppercase tracking-wider text-[#8794A2] block mb-1">
                    Professional Qualifications & Licensure
                  </label>
                  <textarea
                    rows={2}
                    value={qualifications}
                    onChange={(e) => setQualifications(e.target.value)}
                    placeholder="e.g. MD Pathology, NABL Certified Signatory, ISO 15189 Internal Auditor"
                    className="w-full px-3 py-2 text-xs rounded-xl border border-[#EDF0F3] bg-white text-[#0E0E0F] focus:outline-none focus:ring-1 focus:ring-[#003EED]"
                  />
                </div>

                <div>
                  <label className="text-2xs font-bold uppercase tracking-wider text-[#8794A2] block mb-1">
                    Professional Biography
                  </label>
                  <textarea
                    rows={2}
                    value={bio}
                    onChange={(e) => setBio(e.target.value)}
                    placeholder="Brief background or notes on specializations..."
                    className="w-full px-3 py-2 text-xs rounded-xl border border-[#EDF0F3] bg-white text-[#0E0E0F] focus:outline-none focus:ring-1 focus:ring-[#003EED]"
                  />
                </div>
              </div>

              {/* Right Column: Roles & Privileges Selection */}
              <div className="glass-card p-6 rounded-2xl space-y-4">
                <h3 className="text-sm font-bold text-[#0E0E0F] flex items-center gap-2 border-b border-[#EDF0F3] pb-3">
                  <KeyRound className="w-4 h-4 text-[#003EED]" />
                  <span>Assigned Laboratory Roles</span>
                </h3>

                <p className="text-2xs text-[#8794A2]">
                  Select one or more functional roles. Privileges are aggregated additively.
                </p>

                <div className="space-y-2">
                  {(roles || []).map((r) => {
                    const isChecked = selectedRoleIds.includes(r.id);
                    return (
                      <label
                        key={r.id}
                        className={`flex items-start gap-2.5 p-2.5 rounded-xl border text-xs cursor-pointer transition ${
                          isChecked
                            ? "bg-blue-50/50 border-blue-200 text-[#003EED]"
                            : "bg-white border-[#EDF0F3] text-[#0E0E0F] hover:bg-[#EDF0F3]/30"
                        }`}
                      >
                        <input
                          type="checkbox"
                          checked={isChecked}
                          onChange={() => handleRoleToggle(r.id)}
                          className="mt-0.5 rounded text-[#003EED] focus:ring-[#003EED]"
                        />
                        <div className="flex-1">
                          <div className="flex items-center justify-between">
                            <span className="font-bold">{r.name}</span>
                            {r.is_system_template && (
                              <span className="text-3xs uppercase tracking-wider px-1.5 py-0.2 rounded bg-slate-100 text-[#8794A2]">
                                System
                              </span>
                            )}
                          </div>
                          {r.description && (
                            <p className="text-2xs text-[#8794A2] mt-0.5">{r.description}</p>
                          )}
                        </div>
                      </label>
                    );
                  })}
                </div>
              </div>
            </div>

            {/* Bottom Row: Section Assignments */}
            <div className="glass-card p-6 rounded-2xl space-y-4">
              <h3 className="text-sm font-bold text-[#0E0E0F] flex items-center gap-2 border-b border-[#EDF0F3] pb-3">
                <FolderTree className="w-4 h-4 text-[#003EED]" />
                <span>Testing Department & Section Assignments</span>
              </h3>
              <p className="text-2xs text-[#8794A2]">
                Configure which diagnostic sections this employee can access, and designate one
                primary section for standard reporting.
              </p>

              <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 gap-3">
                {(sections || []).map((sec) => {
                  const assignment = selectedSectionIds.find((s) => s.section_id === sec.id);
                  const isAssigned = !!assignment;
                  const isPrimary = assignment?.is_primary || false;

                  return (
                    <div
                      key={sec.id}
                      className={`p-3 rounded-xl border transition ${
                        isAssigned
                          ? "bg-blue-50/30 border-blue-200"
                          : "bg-white border-[#EDF0F3] opacity-70"
                      }`}
                    >
                      <div className="flex items-center justify-between">
                        <label className="flex items-center gap-2 cursor-pointer">
                          <input
                            type="checkbox"
                            checked={isAssigned}
                            onChange={() => handleSectionToggle(sec.id)}
                            className="rounded text-[#003EED] focus:ring-[#003EED]"
                          />
                          <span className="text-xs font-bold text-[#0E0E0F]">{sec.name}</span>
                        </label>
                        <span className="text-2xs font-mono text-[#8794A2]">{sec.code}</span>
                      </div>

                      {isAssigned && (
                        <div className="mt-2 pt-2 border-t border-blue-100 flex items-center justify-between">
                          <button
                            type="button"
                            onClick={() => handleSetPrimarySection(sec.id)}
                            className={`text-2xs font-semibold px-2 py-0.5 rounded transition ${
                              isPrimary
                                ? "bg-[#003EED] text-white"
                                : "text-[#8794A2] hover:text-[#003EED] bg-white border border-[#EDF0F3]"
                            }`}
                          >
                            {isPrimary ? "Primary Section" : "Make Primary"}
                          </button>
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            </div>

            {/* Save Button Bar */}
            <div className="flex items-center justify-end gap-3 pt-4 border-t border-[#EDF0F3]">
              <Link
                href="/lab/users"
                className="px-4 py-2 rounded-xl border border-[#EDF0F3] bg-white text-xs font-semibold text-[#0E0E0F] hover:bg-[#EDF0F3]/40 transition"
              >
                Cancel
              </Link>
              <button
                type="submit"
                disabled={isSaving}
                className="inline-flex items-center gap-2 px-6 py-2 rounded-xl text-xs font-bold text-white bg-[#003EED] hover:bg-[#0033C7] shadow-sm shadow-[#003EED]/20 transition disabled:opacity-50"
              >
                <Save className="w-4 h-4" />
                <span>{isSaving ? "Saving..." : "Save Profile & Privileges"}</span>
              </button>
            </div>
          </form>

          {/* Active Sessions Section */}
          <div className="glass-card p-6 rounded-2xl space-y-4">
            <div className="flex items-center justify-between border-b border-[#EDF0F3] pb-3">
              <div>
                <h3 className="text-sm font-bold text-[#0E0E0F] flex items-center gap-2">
                  <Laptop className="w-4 h-4 text-[#003EED]" />
                  <span>Logged In Browser & Device Sessions</span>
                </h3>
                <p className="text-xs text-[#8794A2]">
                  Active credentials and device tokens registered to this user account.
                </p>
              </div>
            </div>

            {sessions.length > 0 ? (
              <div className="divide-y divide-[#EDF0F3]">
                {sessions.map((s) => (
                  <div key={s.id} className="py-3 flex items-center justify-between text-xs">
                    <div className="space-y-1">
                      <div className="flex items-center gap-2">
                        <span className="font-bold text-[#0E0E0F]">
                          {s.device_info || "Web Browser"}
                        </span>
                        {s.is_active ? (
                          <span className="px-1.5 py-0.5 rounded text-3xs font-bold bg-emerald-50 text-emerald-700 border border-emerald-200">
                            Active
                          </span>
                        ) : (
                          <span className="px-1.5 py-0.5 rounded text-3xs font-bold bg-slate-100 text-[#8794A2]">
                            Revoked
                          </span>
                        )}
                      </div>
                      <div className="flex items-center gap-2 text-2xs text-[#8794A2]">
                        <span>IP: {s.ip_address || "127.0.0.1"}</span>
                        <span>•</span>
                        <span>Last Activity: {new Date(s.last_activity_at).toLocaleString()}</span>
                        <span>•</span>
                        <span>Expires: {new Date(s.expires_at).toLocaleDateString()}</span>
                      </div>
                    </div>

                    {s.is_active && (
                      <button
                        type="button"
                        onClick={() => handleRevokeSession(s.id)}
                        className="p-1.5 rounded-lg text-rose-600 hover:bg-rose-50 transition"
                        title="Kill Session"
                      >
                        <Trash2 className="w-4 h-4" />
                      </button>
                    )}
                  </div>
                ))}
              </div>
            ) : (
              <p className="text-xs text-[#8794A2] py-4 text-center">
                No active device sessions found for this employee.
              </p>
            )}
          </div>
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
