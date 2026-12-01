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
          <div className="bg-gradient-to-r from-indigo-700 to-indigo-900 rounded-2xl p-8 text-white shadow-md relative overflow-hidden">
            <div className="relative z-10 max-w-2xl space-y-3">
              <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-semibold bg-white/10 backdrop-blur-md text-indigo-100 border border-white/20">
                <Shield className="w-3.5 h-3.5" />
                Authorized Staff Member
              </span>
              <h1 className="text-3xl font-extrabold tracking-tight">
                Welcome back, {user?.fullName || "Colleague"}
              </h1>
              <p className="text-sm text-indigo-100 leading-relaxed">
                You are currently working in{" "}
                <span className="font-semibold text-white">{laboratory?.name}</span>. Your tenant
                session and assigned testing permissions are active.
              </p>
            </div>
            <div className="absolute right-0 bottom-0 opacity-10 pointer-events-none transform translate-x-12 translate-y-12">
              <FlaskConical className="w-96 h-96 text-white" />
            </div>
          </div>

          {/* Quick Stats Grid */}
          <div className="grid grid-cols-1 md:grid-cols-3 gap-5">
            <div className="bg-white rounded-xl border border-slate-200 p-6 shadow-sm flex items-start gap-4">
              <div className="w-12 h-12 rounded-xl bg-indigo-50 text-indigo-600 flex items-center justify-center shrink-0">
                <Building2 className="w-6 h-6" />
              </div>
              <div>
                <span className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                  Current Laboratory
                </span>
                <h3 className="text-base font-bold text-slate-900 mt-1">
                  {laboratory?.name || "Assigned Facility"}
                </h3>
                <p className="text-xs text-slate-500 mt-0.5">
                  Tenant Status: <span className="text-emerald-600 font-medium">Active</span>
                </p>
              </div>
            </div>

            <div className="bg-white rounded-xl border border-slate-200 p-6 shadow-sm flex items-start gap-4">
              <div className="w-12 h-12 rounded-xl bg-emerald-50 text-emerald-600 flex items-center justify-center shrink-0">
                <KeyRound className="w-6 h-6" />
              </div>
              <div>
                <span className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                  Assigned Role
                </span>
                <h3 className="text-base font-bold text-slate-900 mt-1">
                  {getLabRoleDisplayName(user?.role, user?.roleName)}
                </h3>
                <p className="text-xs text-slate-500 mt-0.5">Scope-enforced permissions active</p>
              </div>
            </div>

            <div className="bg-white rounded-xl border border-slate-200 p-6 shadow-sm flex items-start gap-4">
              <div className="w-12 h-12 rounded-xl bg-amber-50 text-amber-600 flex items-center justify-center shrink-0">
                <FolderTree className="w-6 h-6" />
              </div>
              <div>
                <span className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                  Operational Sections
                </span>
                <h3 className="text-base font-bold text-slate-900 mt-1">Testing Wings</h3>
                <p className="text-xs text-slate-500 mt-0.5">Assigned by Technical Manager</p>
              </div>
            </div>
          </div>

          {/* Module Roadmap Placeholder Notice */}
          <div className="bg-white rounded-xl border border-slate-200 p-8 shadow-sm">
            <div className="flex items-start gap-4">
              <div className="w-10 h-10 rounded-lg bg-blue-50 text-blue-600 flex items-center justify-center shrink-0">
                <FlaskConical className="w-5 h-5" />
              </div>
              <div className="space-y-2">
                <h2 className="text-lg font-bold text-slate-900">
                  Module 3: Master Data & Test Catalogue Initialization
                </h2>
                <p className="text-sm text-slate-600 max-w-3xl leading-relaxed">
                  Your staff credentials and tenant isolation boundary have been verified under
                  Module 2. Sample accessioning, testing datasheets, parameter entry, calibration
                  checks, and test reports will unlock automatically as Module 3 test methods and
                  measurement standards are configured for this laboratory.
                </p>
                <div className="pt-3 flex items-center gap-4">
                  {getLabRoleCategory(user?.role, user?.roleName) === "ADMIN" ? (
                    <Link
                      href="/lab/users"
                      className="inline-flex items-center text-xs font-medium text-indigo-600 hover:text-indigo-800"
                    >
                      View Colleague Directory <ArrowRight className="w-3.5 h-3.5 ml-1" />
                    </Link>
                  ) : (
                    <Link
                      href={getLabPortalHome(user?.role, user?.roleName)}
                      className="inline-flex items-center text-xs font-medium text-indigo-600 hover:text-indigo-800"
                    >
                      Open Assigned Workspace <ArrowRight className="w-3.5 h-3.5 ml-1" />
                    </Link>
                  )}
                  <Link
                    href="/employee/profile"
                    className="inline-flex items-center text-xs font-medium text-slate-600 hover:text-slate-800"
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
