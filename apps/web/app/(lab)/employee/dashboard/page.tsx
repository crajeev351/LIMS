"use client";

import Link from "next/link";
import { ArrowRight, Building2, FlaskConical, FolderTree, KeyRound, Shield } from "lucide-react";
import { useLabAuth } from "@/modules/auth/LabAuthProvider";
import { LabGuard } from "@/modules/auth/LabGuard";
import { DashboardShell } from "@/components/layout/DashboardShell";
import {
  getLabPortalHome,
  getLabRoleCategory,
  getLabRoleDisplayName,
  labNavItems,
} from "@/modules/lab/navigation";

export default function EmployeeDashboardPage() {
  const { user, laboratory, logout } = useLabAuth();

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
        <div className="space-y-6 max-w-6xl mx-auto">
          {/* Welcome Banner */}
          <div className="bg-surface border border-line rounded-xl p-6 text-ink">
            <div className="max-w-2xl space-y-2.5">
              <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-md text-[11px] font-semibold bg-status-info-tint text-primary border border-primary/15">
                <Shield className="w-3.5 h-3.5" />
                Authorized Staff Member
              </span>
              <h1 className="text-[22px] font-bold tracking-tight text-ink">
                Welcome back, {user?.fullName || "Colleague"}
              </h1>
              <p className="text-[13px] text-ink-muted leading-relaxed">
                You are currently working in{" "}
                <span className="font-semibold text-ink">{laboratory?.name}</span>. Your tenant
                session and assigned testing permissions are active.
              </p>
            </div>
          </div>

          {/* Quick Stats Grid */}
          <div className="grid grid-cols-1 md:grid-cols-3 gap-5">
            <div className="bg-white rounded-xl border border-line p-6 flex items-start gap-4">
              <div className="w-12 h-12 rounded-xl bg-status-info-tint text-primary flex items-center justify-center shrink-0">
                <Building2 className="w-6 h-6" />
              </div>
              <div>
                <span className="text-xs font-semibold uppercase tracking-wider text-ink-subtle">
                  Current Laboratory
                </span>
                <h3 className="text-base font-bold text-ink mt-1">
                  {laboratory?.name || "Assigned Facility"}
                </h3>
                <p className="text-xs text-ink-muted mt-0.5">
                  Tenant Status: <span className="text-status-success font-medium">Active</span>
                </p>
              </div>
            </div>

            <div className="bg-white rounded-xl border border-line p-6 flex items-start gap-4">
              <div className="w-12 h-12 rounded-xl bg-status-success-tint text-status-success flex items-center justify-center shrink-0">
                <KeyRound className="w-6 h-6" />
              </div>
              <div>
                <span className="text-xs font-semibold uppercase tracking-wider text-ink-subtle">
                  Assigned Role
                </span>
                <h3 className="text-base font-bold text-ink mt-1">
                  {getLabRoleDisplayName(user?.role, user?.roleName)}
                </h3>
                <p className="text-xs text-ink-muted mt-0.5">Scope-enforced permissions active</p>
              </div>
            </div>

            <div className="bg-white rounded-xl border border-line p-6 flex items-start gap-4">
              <div className="w-12 h-12 rounded-xl bg-status-warning-tint text-status-warning-ink flex items-center justify-center shrink-0">
                <FolderTree className="w-6 h-6" />
              </div>
              <div>
                <span className="text-xs font-semibold uppercase tracking-wider text-ink-subtle">
                  Operational Sections
                </span>
                <h3 className="text-base font-bold text-ink mt-1">Testing Wings</h3>
                <p className="text-xs text-ink-muted mt-0.5">Assigned by Technical Manager</p>
              </div>
            </div>
          </div>

          {/* Module Roadmap Placeholder Notice */}
          <div className="bg-white rounded-xl border border-line p-8">
            <div className="flex items-start gap-4">
              <div className="w-10 h-10 rounded-lg bg-status-info-tint text-primary flex items-center justify-center shrink-0">
                <FlaskConical className="w-5 h-5" />
              </div>
              <div className="space-y-2">
                <h2 className="text-lg font-bold text-ink">
                  Module 3: Master Data & Test Catalogue Initialization
                </h2>
                <p className="text-sm text-ink-muted max-w-3xl leading-relaxed">
                  Your staff credentials and tenant isolation boundary have been verified under
                  Module 2. Sample accessioning, testing datasheets, parameter entry, calibration
                  checks, and test reports will unlock automatically as Module 3 test methods and
                  measurement standards are configured for this laboratory.
                </p>
                <div className="pt-3 flex items-center gap-4">
                  {getLabRoleCategory(user?.role, user?.roleName) === "ADMIN" ? (
                    <Link
                      href="/lab/users"
                      className="inline-flex items-center text-xs font-medium text-primary hover:text-primary-800"
                    >
                      View Colleague Directory <ArrowRight className="w-3.5 h-3.5 ml-1" />
                    </Link>
                  ) : (
                    <Link
                      href={getLabPortalHome(user?.role, user?.roleName)}
                      className="inline-flex items-center text-xs font-medium text-primary hover:text-primary-800"
                    >
                      Open Assigned Workspace <ArrowRight className="w-3.5 h-3.5 ml-1" />
                    </Link>
                  )}
                  <Link
                    href="/employee/profile"
                    className="inline-flex items-center text-xs font-medium text-ink-muted hover:text-ink"
                  >
                    Manage My Profile <ArrowRight className="w-3.5 h-3.5 ml-1" />
                  </Link>
                </div>
              </div>
            </div>
          </div>
        </div>
      </DashboardShell>
    </LabGuard>
  );
}
