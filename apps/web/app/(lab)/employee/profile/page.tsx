"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { ArrowLeft, Laptop, Save, User } from "lucide-react";
import { useLabAuth } from "@/modules/auth/LabAuthProvider";
import { LabGuard } from "@/modules/auth/LabGuard";
import { DashboardShell } from "@/components/layout/DashboardShell";
import { labNavItems } from "@/modules/lab/navigation";
import { useToast } from "@/components/ui/Toast";
import { api } from "@/services/api";
import type { LabUserDetail, LabUserSessionItem } from "@lims/shared-types";

export default function EmployeeProfilePage() {
  const { user, laboratory, logout, isAuthenticated, isLoading: isAuthLoading } = useLabAuth();
  const { success: toastSuccess, error: toastError } = useToast();

  const [profile, setProfile] = useState<LabUserDetail | null>(null);
  const [sessions, setSessions] = useState<LabUserSessionItem[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [isSaving, setIsSaving] = useState(false);

  // Form Fields
  const [fullName, setFullName] = useState("");
  const [mobileNumber, setMobileNumber] = useState("");
  const [designation, setDesignation] = useState("");
  const [bio, setBio] = useState("");
  const [qualifications, setQualifications] = useState("");

  const loadProfile = async () => {
    if (!user?.id) return;
    try {
      setIsLoading(true);
      // Fetch user profile using user.id as membershipId
      const [detailRes, sessionsRes] = await Promise.all([
        api.getLabUser(user.id),
        api.getLabUserSessions(user.id),
      ]);
      setProfile(detailRes);
      setSessions(sessionsRes || []);
      setFullName(detailRes.full_name);
      setMobileNumber(detailRes.mobile_number || "");
      setDesignation(detailRes.designation || "");
      setBio(detailRes.bio || "");
      setQualifications(detailRes.qualifications || "");
    } catch (err: any) {
      toastError(err.message || "Failed to load employee profile.");
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    if (!isAuthLoading && isAuthenticated && user?.id) {
      loadProfile();
    }
  }, [isAuthLoading, isAuthenticated, user?.id]);

  const handleSaveProfile = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!user?.id) return;

    try {
      setIsSaving(true);
      const updated = await api.updateLabUser(user.id, {
        full_name: fullName.trim() || undefined,
        mobile_number: mobileNumber.trim() || undefined,
        designation: designation.trim() || undefined,
      });

      setProfile((prev) => (prev ? { ...prev, ...updated } : prev));
      toastSuccess("Profile updated successfully.");
    } catch (err: any) {
      toastError(err.message || "Failed to save profile changes.");
    } finally {
      setIsSaving(false);
    }
  };

  const handleRevokeOtherSessions = async () => {
    if (!user?.id) return;
    try {
      await api.revokeAllLabUserSessions(user.id, { keep_current_session: true });
      toastSuccess("Revoked all other active sessions.");
      await loadProfile();
    } catch (err: any) {
      toastError(err.message || "Failed to revoke sessions.");
    }
  };

  return (
    <LabGuard>
      <DashboardShell
        portalType="lab"
        portalTitle={laboratory?.name || "Laboratory Facility"}
        navItems={labNavItems}
        userFullName={user?.fullName}
        userEmail={user?.email}
        userRole={user?.role}
        onLogout={logout}
      >
        <div className="max-w-4xl mx-auto space-y-6">
          <div className="flex items-center justify-between">
            <Link
              href="/employee/dashboard"
              className="inline-flex items-center text-sm font-medium text-slate-600 hover:text-slate-900 transition-colors"
            >
              <ArrowLeft className="w-4 h-4 mr-1.5" />
              Back to Employee Dashboard
            </Link>
          </div>

          {isLoading ? (
            <div className="py-24 text-center text-sm text-slate-500">
              Loading employee profile...
            </div>
          ) : (
            <div className="space-y-6">
              {/* Profile Card */}
              <form
                onSubmit={handleSaveProfile}
                className="bg-white rounded-xl border border-slate-200 shadow-sm p-6 space-y-6"
              >
                <div className="border-b border-slate-100 pb-4 flex items-center justify-between">
                  <div>
                    <h2 className="text-lg font-bold text-slate-900 flex items-center gap-2">
                      <User className="w-5 h-5 text-indigo-600" />
                      Personal Information & Professional Profile
                    </h2>
                    <p className="text-sm text-slate-500 mt-1">
                      Update your contact details, designation, and laboratory qualifications.
                    </p>
                  </div>
                </div>

                <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
                  <div>
                    <label className="block text-sm font-medium text-slate-700 mb-1">
                      Full Legal Name <span className="text-rose-500">*</span>
                    </label>
                    <input
                      type="text"
                      required
                      value={fullName}
                      onChange={(e) => setFullName(e.target.value)}
                      className="w-full px-3 py-2 text-sm border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-indigo-500"
                    />
                  </div>

                  <div>
                    <label className="block text-sm font-medium text-slate-700 mb-1">
                      Email Address (Identity Anchor)
                    </label>
                    <input
                      type="email"
                      disabled
                      value={profile?.email || user?.email || ""}
                      className="w-full px-3 py-2 text-sm border border-slate-200 rounded-lg bg-slate-50 text-slate-500 cursor-not-allowed font-mono"
                    />
                    <p className="text-[11px] text-slate-400 mt-1">
                      Managed by Platform Identity Engine.
                    </p>
                  </div>

                  <div>
                    <label className="block text-sm font-medium text-slate-700 mb-1">
                      Mobile Number
                    </label>
                    <input
                      type="tel"
                      placeholder="+91 98765 43210"
                      value={mobileNumber}
                      onChange={(e) => setMobileNumber(e.target.value)}
                      className="w-full px-3 py-2 text-sm border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-indigo-500"
                    />
                  </div>

                  <div>
                    <label className="block text-sm font-medium text-slate-700 mb-1">
                      Designation
                    </label>
                    <input
                      type="text"
                      placeholder="e.g. Senior Analytical Chemist"
                      value={designation}
                      onChange={(e) => setDesignation(e.target.value)}
                      className="w-full px-3 py-2 text-sm border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-indigo-500"
                    />
                  </div>

                  <div className="md:col-span-2">
                    <label className="block text-sm font-medium text-slate-700 mb-1">
                      Qualifications & Accreditations
                    </label>
                    <input
                      type="text"
                      placeholder="e.g. Ph.D. Microbiology, ISO 17025 Certified Assessor"
                      value={qualifications}
                      onChange={(e) => setQualifications(e.target.value)}
                      className="w-full px-3 py-2 text-sm border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-indigo-500"
                    />
                  </div>

                  <div className="md:col-span-2">
                    <label className="block text-sm font-medium text-slate-700 mb-1">
                      Professional Bio
                    </label>
                    <textarea
                      rows={3}
                      placeholder="Summary of experience and analytical specializations..."
                      value={bio}
                      onChange={(e) => setBio(e.target.value)}
                      className="w-full px-3 py-2 text-sm border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-indigo-500 resize-none"
                    />
                  </div>
                </div>

                <div className="pt-2 flex justify-end">
                  <button
                    type="submit"
                    disabled={isSaving}
                    className="inline-flex items-center gap-2 px-6 py-2.5 text-sm font-medium text-white bg-indigo-600 rounded-lg hover:bg-indigo-700 transition-colors shadow-sm disabled:opacity-50"
                  >
                    <Save className="w-4 h-4" />
                    {isSaving ? "Saving..." : "Save Changes"}
                  </button>
                </div>
              </form>

              {/* Active Sessions Card */}
              <div className="bg-white rounded-xl border border-slate-200 shadow-sm p-6 space-y-4">
                <div className="border-b border-slate-100 pb-4 flex items-center justify-between">
                  <div>
                    <h3 className="text-base font-semibold text-slate-900 flex items-center gap-2">
                      <Laptop className="w-5 h-5 text-indigo-600" />
                      Active Device Sessions
                    </h3>
                    <p className="text-sm text-slate-500 mt-1">
                      Browsers and devices currently logged into your account.
                    </p>
                  </div>

                  {sessions.length > 1 && (
                    <button
                      onClick={handleRevokeOtherSessions}
                      className="px-3 py-1.5 text-xs font-medium text-rose-700 bg-rose-50 border border-rose-200 rounded-lg hover:bg-rose-100 transition-colors"
                    >
                      Sign Out of Other Devices
                    </button>
                  )}
                </div>

                <div className="divide-y divide-slate-100">
                  {sessions.map((sess) => (
                    <div key={sess.id} className="py-3 flex items-center justify-between text-sm">
                      <div className="flex items-center gap-3">
                        <Laptop className="w-4 h-4 text-slate-400" />
                        <div>
                          <p className="font-medium text-slate-900">
                            {sess.device_info || "Browser Session"}
                          </p>
                          <p className="text-xs text-slate-500">
                            IP: {sess.ip_address || "Local"} • Last active:{" "}
                            {new Date(sess.last_activity_at).toLocaleString()}
                          </p>
                        </div>
                      </div>

                      <span className="text-xs font-medium text-emerald-600 bg-emerald-50 px-2 py-0.5 rounded">
                        Active
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          )}
        </div>
      </DashboardShell>
    </LabGuard>
  );
}
