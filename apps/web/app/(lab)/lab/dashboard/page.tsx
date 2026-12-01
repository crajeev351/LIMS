"use client";

import Link from "next/link";
import {
  Activity,
  ArrowRight,
  BookOpen,
  Building2,
  CalendarCheck2,
  CheckCircle2,
  ClipboardCheck,
  Cpu,
  FileCheck2,
  FlaskConical,
  Gauge,
  Mail,
  Settings,
  ShieldCheck,
  UserCheck,
  Users,
} from "lucide-react";
import { useLabAuth } from "@/modules/auth/LabAuthProvider";
import { LabGuard } from "@/modules/auth/LabGuard";
import { DashboardShell } from "@/components/layout/DashboardShell";
import { labNavItems } from "@/modules/lab/navigation";

export default function LabDashboardPage() {
  const { user, laboratory, subscription, logout } = useLabAuth();

  const formattedExpiry = subscription?.end_date
    ? new Date(subscription.end_date).toLocaleDateString("en-IN", {
        day: "numeric",
        month: "long",
        year: "numeric",
      })
    : "Active Subscription Period";

  const quickNavLinks = [
    {
      title: "Lab Settings & Numbering",
      description:
        "Configure facility profile, NABL accreditation, and ISO 17025 sample numbering formats.",
      href: "/lab/settings",
      icon: <Settings className="w-5 h-5 text-blue-600" />,
      badge: "Config & Rules",
    },
    {
      title: "Test Catalogue & Pricing",
      description:
        "Manage tests offered by your lab, parameter ranges, and tenant-specific test pricing.",
      href: "/lab/catalogue/tests",
      icon: <FlaskConical className="w-5 h-5 text-indigo-600" />,
      badge: "Catalogue Master",
    },
    {
      title: "Equipment & Calibration",
      description:
        "Track lab equipment, calibration schedules, NABL compliance certificates, and maintenance.",
      href: "/lab/equipment",
      icon: <Cpu className="w-5 h-5 text-emerald-600" />,
      badge: "ISO 17025 Cl 6.4",
    },
    {
      title: "Technical: Test Methods",
      description: "Review test methods, calculate uncertainties, and monitor calibration alerts.",
      href: "/technical/tests",
      icon: <BookOpen className="w-5 h-5 text-amber-600" />,
      badge: "Technical Review",
    },
    {
      title: "Technical: Equipment Health",
      description: "Live calibration health meters, expired equipment alerts, and drift tracking.",
      href: "/technical/equipment",
      icon: <Gauge className="w-5 h-5 text-teal-600" />,
      badge: "Calibration Health",
    },
    {
      title: "Datasheet Review & Verification",
      description:
        "Inspect submitted datasheets, approve results, and trigger official report generation.",
      href: "/lab/testing/review-queue",
      icon: <ClipboardCheck className="w-5 h-5 text-emerald-600" />,
      badge: "Module 8 Step 1–2",
    },
    {
      title: "Test Reports, Signing & Release",
      description:
        "Preview generated PDFs, apply signatory approval, and release certificates to customers.",
      href: "/lab/reports/release-queue",
      icon: <FileCheck2 className="w-5 h-5 text-blue-600" />,
      badge: "Module 8 Step 3–4",
    },
    {
      title: "Employees & Roles",
      description: "Manage laboratory staff, analysts, technical managers, and role permissions.",
      href: "/lab/users",
      icon: <Users className="w-5 h-5 text-purple-600" />,
      badge: "ISO 17025 Cl 6.2",
    },
  ];

  return (
    <LabGuard>
      <DashboardShell
        portalType="lab"
        portalTitle={laboratory?.name || "Apex Diagnostic Central Laboratory"}
        navItems={labNavItems}
        userFullName={user?.fullName || "Laboratory Administrator"}
        userEmail={user?.email || "labadmin@apexlabs.com"}
        userRole={user?.role || "LAB_ADMIN"}
        onLogout={logout}
      >
        <div className="max-w-7xl mx-auto space-y-6 p-6">
          {/* Activation Complete Banner */}
          <div className="glass-card p-6 bg-gradient-to-r from-white via-white/95 to-teal-50/40 border border-teal-200/80">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
              <div className="flex items-start gap-4">
                <div className="w-12 h-12 rounded-2xl bg-teal-50 border border-teal-200 text-[#003EED] flex items-center justify-center shrink-0 shadow-2xs">
                  <CheckCircle2 className="w-6 h-6" />
                </div>
                <div className="space-y-1">
                  <div className="flex items-center gap-2">
                    <span className="inline-block px-2.5 py-0.5 rounded-full text-2xs font-bold bg-teal-100/80 text-[#003EED] border border-teal-200 uppercase tracking-wider">
                      Facility Active
                    </span>
                  </div>
                  <h2 className="text-xl font-bold tracking-tight text-[#0E0E0F]">
                    {laboratory?.name || "Apex Diagnostic Central Laboratory"}
                  </h2>
                  <p className="text-xs text-[#8794A2] max-w-2xl leading-relaxed">
                    Tenant row-level security is active, NABL ISO/IEC 17025 compliance rules are
                    enforced, and the laboratory administrator workspace is ready for operational
                    testing.
                  </p>
                </div>
              </div>

              <div className="shrink-0">
                <div className="px-4 py-2.5 rounded-xl bg-white border border-[#EDF0F3] shadow-2xs text-center sm:text-right">
                  <span className="text-2xs font-semibold text-[#8794A2] block uppercase tracking-wider">
                    Subscription Tier
                  </span>
                  <span className="text-sm font-bold text-[#0E0E0F]">
                    {subscription?.plan_name || "Enterprise Multi-Facility Tier"}
                  </span>
                </div>
              </div>
            </div>
          </div>

          {/* Quick Metrics */}
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-5">
            <div className="glass-card p-5 space-y-3">
              <div className="flex items-center justify-between">
                <span className="text-xs font-semibold text-[#8794A2] uppercase tracking-wider">
                  Access Status
                </span>
                <div className="w-8 h-8 rounded-lg bg-[#10B981]/10 text-[#10B981] flex items-center justify-center border border-[#10B981]/30">
                  <ShieldCheck className="w-4 h-4" />
                </div>
              </div>
              <div>
                <span className="text-2xl font-bold tracking-tight text-[#047857]">Authorized</span>
              </div>
              <p className="text-2xs text-[#8794A2]">Multi-Tenant Row-Level Security Enforced</p>
            </div>

            <div className="glass-card p-5 space-y-3">
              <div className="flex items-center justify-between">
                <span className="text-xs font-semibold text-[#8794A2] uppercase tracking-wider">
                  Active Subscription
                </span>
                <div className="w-8 h-8 rounded-lg bg-blue-50 text-[#003EED] flex items-center justify-center border border-blue-200/80">
                  <CalendarCheck2 className="w-4 h-4" />
                </div>
              </div>
              <div>
                <span className="text-2xl font-bold tracking-tight text-[#0E0E0F]">
                  {subscription?.status || "ACTIVE"}
                </span>
              </div>
              <p className="text-2xs text-[#8794A2]">Valid through {formattedExpiry}</p>
            </div>

            <div className="glass-card p-5 space-y-3">
              <div className="flex items-center justify-between">
                <span className="text-xs font-semibold text-[#8794A2] uppercase tracking-wider">
                  Facility Unit
                </span>
                <div className="w-8 h-8 rounded-lg bg-teal-50 text-[#003EED] flex items-center justify-center border border-teal-200/80">
                  <Building2 className="w-4 h-4" />
                </div>
              </div>
              <div>
                <span className="text-2xl font-bold tracking-tight text-[#0E0E0F]">
                  Main Facility
                </span>
              </div>
              <p className="text-2xs text-[#8794A2]">Registered Laboratory Unit</p>
            </div>
          </div>

          {/* Quick Navigation Cards */}
          <div>
            <div className="flex items-center justify-between mb-4">
              <h3 className="text-sm font-bold text-slate-900 uppercase tracking-wider flex items-center gap-2">
                <Activity className="w-4 h-4 text-blue-600" />
                <span>Laboratory Operational Modules</span>
              </h3>
              <span className="text-xs text-slate-500">ISO/IEC 17025 Ready</span>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
              {quickNavLinks.map((item) => (
                <Link
                  key={item.href}
                  href={item.href}
                  className="group bg-white p-5 rounded-xl border border-slate-200 shadow-sm hover:shadow-md hover:border-blue-300 transition-all flex flex-col justify-between"
                >
                  <div className="space-y-3">
                    <div className="flex items-center justify-between">
                      <div className="p-2.5 rounded-lg bg-slate-50 border border-slate-100 group-hover:bg-blue-50 group-hover:border-blue-200 transition">
                        {item.icon}
                      </div>
                      <span className="text-[10px] font-bold uppercase tracking-wider px-2 py-0.5 rounded bg-slate-100 text-slate-600 group-hover:bg-blue-100 group-hover:text-blue-700 transition">
                        {item.badge}
                      </span>
                    </div>
                    <div>
                      <h4 className="text-sm font-bold text-slate-900 group-hover:text-blue-600 transition">
                        {item.title}
                      </h4>
                      <p className="text-xs text-slate-500 mt-1 leading-relaxed">
                        {item.description}
                      </p>
                    </div>
                  </div>
                  <div className="mt-4 pt-3 border-t border-slate-100 flex items-center text-xs font-semibold text-blue-600 group-hover:translate-x-0.5 transition-transform">
                    <span>Open Module</span>
                    <ArrowRight className="w-3.5 h-3.5 ml-1" />
                  </div>
                </Link>
              ))}
            </div>
          </div>

          {/* Account Profile Details */}
          <div className="glass-card p-6 space-y-4">
            <h3 className="text-sm font-bold text-[#0E0E0F] uppercase tracking-wider flex items-center gap-2">
              <UserCheck className="w-4 h-4 text-[#003EED]" />
              <span>Registered Laboratory Identity Details</span>
            </h3>

            <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-xs">
              <div className="p-4 rounded-xl border border-[#EDF0F3] bg-[#EDF0F3]/40 space-y-2">
                <div className="flex justify-between py-1 border-b border-[#EDF0F3]">
                  <span className="text-[#8794A2]">Facility Code</span>
                  <span className="font-semibold text-[#0E0E0F] font-mono">
                    {user?.tenantId ? user.tenantId.slice(0, 12).toUpperCase() : "FAC-01"}
                  </span>
                </div>
                <div className="flex justify-between py-1 border-b border-[#EDF0F3]">
                  <span className="text-[#8794A2]">Official Contact Email</span>
                  <span className="font-semibold text-[#0E0E0F] flex items-center gap-1">
                    <Mail className="w-3 h-3 text-[#8794A2]" />
                    <span>{laboratory?.official_email || user?.email || "—"}</span>
                  </span>
                </div>
                <div className="flex justify-between py-1">
                  <span className="text-[#8794A2]">Tenant Reference UUID</span>
                  <span className="font-mono text-2xs text-[#0E0E0F]">
                    {user?.tenantId || "Provisioned"}
                  </span>
                </div>
              </div>

              <div className="p-4 rounded-xl border border-[#EDF0F3] bg-[#EDF0F3]/40 space-y-2">
                <div className="flex justify-between py-1 border-b border-[#EDF0F3]">
                  <span className="text-[#8794A2]">Primary Administrator</span>
                  <span className="font-semibold text-[#0E0E0F]">{user?.fullName || "—"}</span>
                </div>
                <div className="flex justify-between py-1 border-b border-[#EDF0F3]">
                  <span className="text-[#8794A2]">Administrator Email</span>
                  <span className="font-semibold text-[#0E0E0F]">{user?.email || "—"}</span>
                </div>
                <div className="flex justify-between py-1">
                  <span className="text-[#8794A2]">Assigned Access Role</span>
                  <span className="font-semibold text-[#003EED]">{user?.role || "LAB_ADMIN"}</span>
                </div>
              </div>
            </div>
          </div>
        </div>
      </DashboardShell>
    </LabGuard>
  );
}
