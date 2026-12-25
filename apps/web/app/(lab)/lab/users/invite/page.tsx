"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowLeft, Building2, Info, Mail, Send, Shield, UserPlus } from "lucide-react";
import { useLabAuth } from "@/modules/auth/LabAuthProvider";
import { LabGuard } from "@/modules/auth/LabGuard";
import { DashboardShell } from "@/components/layout/DashboardShell";
import { getLabRoleCategory, labNavItems } from "@/modules/lab/navigation";
import { useToast } from "@/components/ui/Toast";
import { api } from "@/services/api";
import type { LabRoleItem, LabSectionItem, LabUserListItem } from "@lims/shared-types";

export default function LabInviteUserPage() {
  const router = useRouter();
  const { laboratory, user, logout, isAuthenticated, isLoading: isAuthLoading } = useLabAuth();
  const { success: toastSuccess, error: toastError } = useToast();

  const [email, setEmail] = useState("");
  const [fullName, setFullName] = useState("");
  const [designation, setDesignation] = useState("");
  const [selectedRoleIds, setSelectedRoleIds] = useState<string[]>([]);
  const [selectedSectionIds, setSelectedSectionIds] = useState<string[]>([]);
  const [reportingManagerId, setReportingManagerId] = useState<string>("");
  const [personalMessage, setPersonalMessage] = useState("");
  const [expiresInHours, setExpiresInHours] = useState<number>(168); // 7 days

  const [roles, setRoles] = useState<LabRoleItem[]>([]);
  const [sections, setSections] = useState<LabSectionItem[]>([]);
  const [managers, setManagers] = useState<LabUserListItem[]>([]);
  const [isLoadingLookups, setIsLoadingLookups] = useState(true);
  const [isSubmitting, setIsSubmitting] = useState(false);

  useEffect(() => {
    if (isAuthLoading || !isAuthenticated) return;
    async function loadLookups() {
      try {
        setIsLoadingLookups(true);
        const [rolesRes, sectionsRes, usersRes] = await Promise.all([
          api.getLabRoles(),
          api.getLabSections(),
          api.getLabUsers({ page: 1, page_size: 100, status: "ACTIVE" }),
        ]);
        setRoles(rolesRes || []);
        setSections(sectionsRes || []);
        setManagers(usersRes?.items || (usersRes as any)?.users || []);
      } catch (err: any) {
        toastError(err.message || "Failed to load roles and sections catalogue.");
      } finally {
        setIsLoadingLookups(false);
      }
    }
    loadLookups();
  }, [isAuthLoading, isAuthenticated, toastError]);

  const handleRoleToggle = (roleId: string) => {
    setSelectedRoleIds((prev) =>
      prev.includes(roleId) ? prev.filter((id) => id !== roleId) : [...prev, roleId]
    );
  };

  const handleSectionToggle = (sectionId: string) => {
    setSelectedSectionIds((prev) =>
      prev.includes(sectionId) ? prev.filter((id) => id !== sectionId) : [...prev, sectionId]
    );
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!email.trim()) {
      toastError("Please enter an email address.");
      return;
    }
    if (selectedRoleIds.length === 0) {
      toastError("Please select at least one role for the invited user.");
      return;
    }

    try {
      setIsSubmitting(true);
      await api.inviteEmployee({
        email: email.trim().toLowerCase(),
        full_name: fullName.trim() || undefined,
        designation: designation.trim() || undefined,
        role_ids: selectedRoleIds,
        section_ids: selectedSectionIds,
        reporting_manager_id: reportingManagerId || undefined,
        personal_message: personalMessage.trim() || undefined,
        expires_in_hours: expiresInHours,
      });

      toastSuccess(`Invitation sent successfully to ${email}`);
      router.push("/lab/users");
    } catch (err: any) {
      const detailMsg = Array.isArray(err?.details)
        ? err.details
            .map((d: any) => `${d.loc ? d.loc.slice(-1)[0] + ": " : ""}${d.msg || d.message}`)
            .join(", ")
        : err?.message;
      toastError(detailMsg || "Failed to send employee invitation.");
    } finally {
      setIsSubmitting(false);
    }
  };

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
        <div className="max-w-4xl mx-auto space-y-6">
          <div className="flex items-center justify-between">
            <Link
              href="/lab/users"
              className="inline-flex items-center text-sm font-medium text-ink-muted hover:text-ink transition-colors"
            >
              <ArrowLeft className="w-4 h-4 mr-1.5" />
              Back to Employee Directory
            </Link>
          </div>

          <form onSubmit={handleSubmit} className="space-y-6">
            {/* Primary Details Card */}
            <div className="bg-white rounded-xl border border-line p-6 space-y-6">
              <div className="border-b border-line pb-4">
                <h2 className="text-lg font-semibold text-ink flex items-center gap-2">
                  <UserPlus className="w-5 h-5 text-primary" />
                  Employee Identity & Contact
                </h2>
                <p className="text-sm text-ink-muted mt-1">
                  The employee will receive an official activation link to set up their password and
                  join your facility.
                </p>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
                <div>
                  <label className="block text-sm font-medium text-ink-muted mb-1">
                    Work Email Address <span className="text-status-error">*</span>
                  </label>
                  <div className="relative">
                    <Mail className="w-4 h-4 text-ink-subtle absolute left-3 top-3" />
                    <input
                      type="email"
                      required
                      placeholder="employee@laboratory.com"
                      value={email}
                      onChange={(e) => setEmail(e.target.value)}
                      className="w-full pl-9 pr-3 py-2 text-sm border border-line-strong rounded-lg focus:outline-none focus:ring-2 focus:ring-primary/15 focus:border-primary"
                    />
                  </div>
                  <p className="text-xs text-ink-muted mt-1">
                    Must be a valid, unique corporate or personal email.
                  </p>
                </div>

                <div>
                  <label className="block text-sm font-medium text-ink-muted mb-1">
                    Full Name (Optional)
                  </label>
                  <input
                    type="text"
                    placeholder="e.g. Dr. Jane Smith"
                    value={fullName}
                    onChange={(e) => setFullName(e.target.value)}
                    className="w-full px-3 py-2 text-sm border border-line-strong rounded-lg focus:outline-none focus:ring-2 focus:ring-primary/15 focus:border-primary"
                  />
                  <p className="text-xs text-ink-muted mt-1">
                    Pre-fills the employee&apos;s onboarding profile.
                  </p>
                </div>

                <div>
                  <label className="block text-sm font-medium text-ink-muted mb-1">
                    Designation / Job Title
                  </label>
                  <input
                    type="text"
                    placeholder="e.g. Senior Microbiologist / Lab Technician"
                    value={designation}
                    onChange={(e) => setDesignation(e.target.value)}
                    className="w-full px-3 py-2 text-sm border border-line-strong rounded-lg focus:outline-none focus:ring-2 focus:ring-primary/15 focus:border-primary"
                  />
                </div>

                <div>
                  <label className="block text-sm font-medium text-ink-muted mb-1">
                    Reporting Manager
                  </label>
                  <select
                    value={reportingManagerId}
                    onChange={(e) => setReportingManagerId(e.target.value)}
                    className="w-full px-3 py-2 text-sm border border-line-strong rounded-lg focus:outline-none focus:ring-2 focus:ring-primary/15 focus:border-primary bg-white"
                  >
                    <option value="">No Direct Manager Assigned</option>
                    {(managers || []).map((mgr: any) => (
                      <option key={mgr.membership_id} value={mgr.id || mgr.membership_id}>
                        {mgr.full_name} ({mgr.email})
                      </option>
                    ))}
                  </select>
                </div>
              </div>
            </div>

            {/* Role Assignment Card */}
            <div className="bg-white rounded-xl border border-line p-6 space-y-4">
              <div className="border-b border-line pb-3">
                <h2 className="text-lg font-semibold text-ink flex items-center gap-2">
                  <Shield className="w-5 h-5 text-primary" />
                  Roles & Permissions Grant <span className="text-status-error">*</span>
                </h2>
                <p className="text-sm text-ink-muted mt-1">
                  Select one or more functional roles. Permissions are additive; deny rules narrow
                  access.
                </p>
              </div>

              {isLoadingLookups ? (
                <div className="py-8 text-center text-sm text-ink-muted">
                  Loading roles catalogue...
                </div>
              ) : roles.length === 0 ? (
                <div className="py-4 text-sm text-status-warning-ink bg-status-warning-tint rounded-lg p-3">
                  No roles found for this laboratory. Please configure roles first.
                </div>
              ) : (
                <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                  {roles.map((role) => {
                    const isSelected = selectedRoleIds.includes(role.id);
                    const portalCat = getLabRoleCategory(role.code, role.name);
                    const scopeLabel =
                      portalCat === "TECHNICIAN"
                        ? "Portal: Technician Workbench Only"
                        : portalCat === "MANAGER"
                          ? "Portal: Datasheet Review & Catalogue"
                          : portalCat === "SAMPLE_RECEIVER"
                            ? "Portal: Material Inward & Handover"
                            : portalCat === "ADMIN"
                              ? "Portal: Full Lab Admin"
                              : "Portal: Restricted Employee View";
                    return (
                      <label
                        key={role.id}
                        className={`flex items-start p-3.5 rounded-lg border cursor-pointer transition-colors ${
                          isSelected
                            ? "border-primary bg-status-info-tint/50 "
                            : "border-line hover:border-line-strong bg-white"
                        }`}
                      >
                        <input
                          type="checkbox"
                          checked={isSelected}
                          onChange={() => handleRoleToggle(role.id)}
                          className="mt-1 h-4 w-4 rounded border-line-strong text-primary focus:ring-primary/15"
                        />
                        <div className="ml-3">
                          <div className="flex flex-wrap items-center gap-2">
                            <span className="text-sm font-medium text-ink">{role.name}</span>
                            {role.is_system_template && (
                              <span className="text-[10px] font-semibold tracking-wide uppercase px-1.5 py-0.5 rounded bg-surface-muted text-ink-muted">
                                System
                              </span>
                            )}
                            <span className="text-[10px] font-semibold px-1.5 py-0.5 rounded bg-status-info-tint text-primary border border-primary/20">
                              {scopeLabel}
                            </span>
                          </div>
                          {role.description && (
                            <p className="text-xs text-ink-muted mt-0.5">{role.description}</p>
                          )}
                        </div>
                      </label>
                    );
                  })}
                </div>
              )}
            </div>

            {/* Department & Operational Sections Card */}
            <div className="bg-white rounded-xl border border-line p-6 space-y-4">
              <div className="border-b border-line pb-3">
                <h2 className="text-lg font-semibold text-ink flex items-center gap-2">
                  <Building2 className="w-5 h-5 text-primary" />
                  Testing Departments & Operational Sections
                </h2>
                <p className="text-sm text-ink-muted mt-1">
                  Assign the user to specific testing wings (Chemical, Microbiology, Pathology).
                  Users with SECTION-scoped permissions will only see jobs in these sections.
                </p>
              </div>

              {isLoadingLookups ? (
                <div className="py-8 text-center text-sm text-ink-muted">
                  Loading operational sections...
                </div>
              ) : sections.length === 0 ? (
                <div className="py-4 text-sm text-ink-muted italic">
                  No active operational sections configured yet.
                </div>
              ) : (
                <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
                  {sections.map((sec) => {
                    const isSelected = selectedSectionIds.includes(sec.id);
                    return (
                      <label
                        key={sec.id}
                        className={`flex items-center p-3 rounded-lg border cursor-pointer transition-colors ${
                          isSelected
                            ? "border-primary bg-status-info-tint/50 "
                            : "border-line hover:border-line-strong bg-white"
                        }`}
                      >
                        <input
                          type="checkbox"
                          checked={isSelected}
                          onChange={() => handleSectionToggle(sec.id)}
                          className="h-4 w-4 rounded border-line-strong text-primary focus:ring-primary/15"
                        />
                        <div className="ml-2.5">
                          <p className="text-sm font-medium text-ink">{sec.name}</p>
                          <p className="text-xs text-ink-muted">{sec.code || "No code"}</p>
                        </div>
                      </label>
                    );
                  })}
                </div>
              )}
            </div>

            {/* Invitation Parameters Card */}
            <div className="bg-white rounded-xl border border-line p-6 space-y-5">
              <div className="border-b border-line pb-3">
                <h2 className="text-lg font-semibold text-ink flex items-center gap-2">
                  <Info className="w-5 h-5 text-primary" />
                  Invitation Expiry & Welcome Message
                </h2>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
                <div>
                  <label className="block text-sm font-medium text-ink-muted mb-1">
                    Invitation Validity
                  </label>
                  <select
                    value={expiresInHours}
                    onChange={(e) => setExpiresInHours(Number(e.target.value))}
                    className="w-full px-3 py-2 text-sm border border-line-strong rounded-lg focus:outline-none focus:ring-2 focus:ring-primary/15 focus:border-primary bg-white"
                  >
                    <option value={24}>24 Hours (1 Day)</option>
                    <option value={72}>72 Hours (3 Days)</option>
                    <option value={168}>168 Hours (7 Days - Standard)</option>
                    <option value={336}>336 Hours (14 Days)</option>
                    <option value={720}>720 Hours (30 Days)</option>
                  </select>
                  <p className="text-xs text-ink-muted mt-1">
                    Unused invitations expire automatically and can be resent anytime.
                  </p>
                </div>

                <div>
                  <label className="block text-sm font-medium text-ink-muted mb-1">
                    Personal Welcome Note
                  </label>
                  <textarea
                    rows={3}
                    placeholder="Welcome to our testing team! Please activate your workspace account..."
                    value={personalMessage}
                    onChange={(e) => setPersonalMessage(e.target.value)}
                    className="w-full px-3 py-2 text-sm border border-line-strong rounded-lg focus:outline-none focus:ring-2 focus:ring-primary/15 focus:border-primary resize-none"
                  />
                </div>
              </div>
            </div>

            {/* Action Bar */}
            <div className="flex items-center justify-end gap-3 pt-4">
              <Link
                href="/lab/users"
                className="px-4 py-2 text-sm font-medium text-ink-muted bg-white border border-line-strong rounded-lg hover:bg-surface-subtle transition-colors"
              >
                Cancel
              </Link>
              <button
                type="submit"
                disabled={isSubmitting || isLoadingLookups}
                className="inline-flex items-center gap-2 px-5 py-2 text-sm font-medium text-white bg-primary rounded-lg hover:bg-primary-700 transition-colors disabled:opacity-50 disabled:cursor-not-allowed"
              >
                {isSubmitting ? (
                  <>
                    <span className="w-4 h-4 border-2 border-white/20 border-t-white rounded-full animate-spin" />
                    Sending Invitation...
                  </>
                ) : (
                  <>
                    <Send className="w-4 h-4" />
                    Send Invitation
                  </>
                )}
              </button>
            </div>
          </form>
        </div>
      </DashboardShell>
    </LabGuard>
  );
}
