"use client";

import Link from "next/link";
import {
  ArrowRight,
  BookOpen,
  Calendar,
  CalendarCheck2,
  ClipboardCheck,
  Cpu,
  FileCheck2,
  FlaskConical,
  Gauge,
  Mail,
  Plus,
  Receipt,
  Settings,
  ShieldCheck,
  Users,
} from "lucide-react";
import { useLabAuth } from "@/modules/auth/LabAuthProvider";
import { LabGuard } from "@/modules/auth/LabGuard";
import { DashboardShell } from "@/components/layout/DashboardShell";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { labNavItems } from "@/modules/lab/navigation";

export default function LabDashboardPage() {
  const { user, laboratory, subscription, logout } = useLabAuth();

  const formattedExpiry = subscription?.end_date
    ? new Date(subscription.end_date).toLocaleDateString("en-IN", {
        day: "numeric",
        month: "short",
        year: "numeric",
      })
    : "Active Subscription Period";

  const quickModules = [
    {
      title: "Material Inward Register",
      description: "Log incoming samples, POs & requested tests",
      href: "/lab/inward/new",
      icon: <FlaskConical className="w-4 h-4 text-ink-muted" />,
      tag: "Workflow",
    },
    {
      title: "Testing Execution Workbench",
      description: "Record readings & dynamic formula datasheets",
      href: "/lab/testing",
      icon: <ClipboardCheck className="w-4 h-4 text-ink-muted" />,
      tag: "Execution",
    },
    {
      title: "Report Preview & Signing",
      description: "ULR sign-off, verification & PDF release",
      href: "/lab/reports/release-queue",
      icon: <FileCheck2 className="w-4 h-4 text-ink-muted" />,
      tag: "Reports",
    },
    {
      title: "Create Tax Invoice",
      description: "GST CGST/SGST/IGST billing & receipts",
      href: "/lab/billing/invoices/new",
      icon: <Receipt className="w-4 h-4 text-ink-muted" />,
      tag: "Billing",
    },
  ];

  const operationalRows = [
    {
      code: "CFG-01",
      title: "Lab Settings & Numbering",
      detail: "Facility profile, NABL accreditation & ISO 17025 numbering",
      scope: "Config & Rules",
      href: "/lab/settings",
      icon: <Settings className="w-4 h-4 text-ink-muted" />,
    },
    {
      code: "CAT-02",
      title: "Test Catalogue & Pricing",
      detail: "Tests offered by your lab, linked formulas & customer pricing",
      scope: "Catalogue Master",
      href: "/lab/catalogue/tests",
      icon: <FlaskConical className="w-4 h-4 text-ink-muted" />,
    },
    {
      code: "EQP-03",
      title: "Equipment & Calibration",
      detail: "Track instruments, calibration due dates & certificates",
      scope: "ISO 17025 Cl 6.4",
      href: "/lab/equipment",
      icon: <Cpu className="w-4 h-4 text-ink-muted" />,
    },
    {
      code: "TEC-04",
      title: "Technical: Test Methods",
      detail: "Review test methods, uncertainties & calibration alerts",
      scope: "Technical Review",
      href: "/technical/tests",
      icon: <BookOpen className="w-4 h-4 text-ink-muted" />,
    },
    {
      code: "TEC-05",
      title: "Technical: Equipment Health",
      detail: "Live calibration health meters & expired equipment alerts",
      scope: "Calibration Health",
      href: "/technical/equipment",
      icon: <Gauge className="w-4 h-4 text-ink-muted" />,
    },
    {
      code: "REV-06",
      title: "Datasheet Review & Verification",
      detail: "Inspect submitted datasheets & approve results for reporting",
      scope: "Module 8 Step 1–2",
      href: "/lab/testing/review-queue",
      icon: <ClipboardCheck className="w-4 h-4 text-ink-muted" />,
    },
    {
      code: "USR-07",
      title: "Employees & Roles",
      detail: "Manage lab staff, analysts, managers & role permissions",
      scope: "ISO 17025 Cl 6.2",
      href: "/lab/users",
      icon: <Users className="w-4 h-4 text-ink-muted" />,
    },
  ];

  return (
    <LabGuard>
      <DashboardShell
        portalType="lab"
        portalTitle={laboratory?.name || "Laboratory Portal"}
        navItems={labNavItems}
        userFullName={user?.fullName || "Laboratory Administrator"}
        userEmail={user?.email || "labadmin@apexlabs.com"}
        userRole={user?.role || "LAB_ADMIN"}
        onLogout={logout}
      >
        <div className="max-w-[1400px] mx-auto space-y-5">
          {/* Flat Header Row (Matches Stitch Lab Dashboard) */}
          <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4">
            <div className="space-y-1.5 min-w-0">
              <div className="flex flex-wrap items-center gap-2.5">
                <h1 className="text-[22px] font-bold tracking-[-0.02em] text-ink">
                  {laboratory?.name || "Laboratory Workspace"}
                </h1>
                <StatusBadge status={subscription?.status || "ACTIVE"} size="sm" />
                <span className="inline-flex items-center px-2 py-0.5 rounded-md text-[11px] font-semibold bg-status-info-tint text-primary border border-primary/15">
                  {subscription?.plan_name || "Enterprise Tier"}
                </span>
              </div>
              <p className="text-[13px] text-ink-muted flex flex-wrap items-center gap-x-2 gap-y-1 tabular-nums">
                <span className="font-mono text-xs text-ink">
                  {user?.tenantId ? user.tenantId.slice(0, 12).toUpperCase() : "FAC-01"}
                </span>
                <span className="text-line-strong">•</span>
                <span>Renewal: {formattedExpiry}</span>
                <span className="text-line-strong">•</span>
                <span>ISO/IEC 17025 RLS Active</span>
              </p>
            </div>

            <div className="flex items-center gap-2 shrink-0">
              <Link
                href="/lab/scheduling"
                className="inline-flex items-center gap-1.5 px-3.5 py-2 text-[13px] font-medium text-ink bg-white border border-line-strong rounded-lg hover:bg-surface-muted/60 transition-colors duration-100"
              >
                <Calendar className="w-4 h-4 text-ink-muted" />
                <span>Schedule</span>
              </Link>
              <Link
                href="/lab/inward/new"
                className="inline-flex items-center gap-1.5 px-3.5 py-2 text-[13px] font-medium text-white bg-primary hover:bg-primary-700 rounded-lg transition-colors duration-100"
              >
                <Plus className="w-4 h-4" />
                <span>Register Material Inward</span>
              </Link>
            </div>
          </div>

          {/* Unified 4-Column Hairline KPI Strip (Matches Stitch) */}
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 bg-white border border-line rounded-xl divide-y sm:divide-y-0 sm:divide-x divide-line overflow-hidden">
            <div className="p-4 flex flex-col justify-between gap-2">
              <div className="flex items-center justify-between">
                <span className="text-xs font-medium text-ink-muted">Access Status</span>
                <ShieldCheck className="w-4 h-4 text-status-success" />
              </div>
              <div className="text-[22px] font-bold tracking-[-0.02em] text-ink tabular-nums">
                Authorized
              </div>
              <span className="text-xs text-ink-muted">Tenant row-level security enforced</span>
            </div>

            <div className="p-4 flex flex-col justify-between gap-2">
              <div className="flex items-center justify-between">
                <span className="text-xs font-medium text-ink-muted">Active Subscription</span>
                <CalendarCheck2 className="w-4 h-4 text-primary" />
              </div>
              <div className="text-[22px] font-bold tracking-[-0.02em] text-primary tabular-nums">
                {subscription?.status || "ACTIVE"}
              </div>
              <span className="text-xs text-ink-muted">Valid through {formattedExpiry}</span>
            </div>

            <div className="p-4 flex flex-col justify-between gap-2">
              <div className="flex items-center justify-between">
                <span className="text-xs font-medium text-ink-muted inline-flex items-center gap-1.5">
                  Facility Unit
                  <span className="w-1.5 h-1.5 rounded-full bg-signal-yellow" />
                </span>
                <FlaskConical className="w-4 h-4 text-ink-subtle" />
              </div>
              <div className="text-[22px] font-bold tracking-[-0.02em] text-ink">Main Facility</div>
              <span className="text-xs text-ink-muted">Registered laboratory unit</span>
            </div>

            <div className="p-4 flex flex-col justify-between gap-2">
              <div className="flex items-center justify-between">
                <span className="text-xs font-medium text-ink-muted">Assigned Role</span>
                <Users className="w-4 h-4 text-ink-subtle" />
              </div>
              <div className="text-[22px] font-bold tracking-[-0.02em] text-ink truncate">
                {user?.role || "LAB_ADMIN"}
              </div>
              <span className="text-xs text-ink-muted truncate">
                {user?.fullName || "Administrator"}
              </span>
            </div>
          </div>

          {/* 2-Column Main Grid: Left Table + Right Quick Modules */}
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-5 items-start">
            {/* Left (2/3): Operational Modules Table */}
            <div className="lg:col-span-2 bg-white border border-line rounded-xl overflow-hidden">
              <div className="px-5 py-3.5 border-b border-line flex items-center justify-between">
                <h2 className="text-sm font-semibold text-ink">Operational Modules</h2>
                <Link
                  href="/lab/inward"
                  className="text-xs font-medium text-primary hover:text-primary-700 transition-colors"
                >
                  View All Inwards
                </Link>
              </div>
              <div className="overflow-x-auto">
                <table className="min-w-full text-left border-collapse">
                  <thead>
                    <tr className="bg-surface-muted text-ink-muted text-[11px] font-semibold uppercase tracking-[0.03em]">
                      <th className="py-2.5 px-4">Code</th>
                      <th className="py-2.5 px-4">Module</th>
                      <th className="py-2.5 px-4">Compliance Scope</th>
                      <th className="py-2.5 px-4 text-right">Action</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-line text-[13px]">
                    {operationalRows.map((row) => (
                      <tr key={row.code} className="hover:bg-canvas transition-colors duration-100">
                        <td className="py-3 px-4 font-mono text-xs font-medium text-primary whitespace-nowrap">
                          {row.code}
                        </td>
                        <td className="py-3 px-4">
                          <div className="flex items-start gap-2.5">
                            <span className="mt-0.5 shrink-0">{row.icon}</span>
                            <div>
                              <div className="font-semibold text-ink">{row.title}</div>
                              <div className="text-xs text-ink-muted">{row.detail}</div>
                            </div>
                          </div>
                        </td>
                        <td className="py-3 px-4 whitespace-nowrap">
                          <span className="inline-flex items-center px-2 py-0.5 rounded-md text-[11px] font-medium bg-surface-muted text-ink-muted">
                            {row.scope}
                          </span>
                        </td>
                        <td className="py-3 px-4 text-right whitespace-nowrap">
                          <Link
                            href={row.href}
                            className="inline-flex items-center gap-1 px-2.5 py-1 text-xs font-medium text-ink bg-white border border-line-strong rounded-lg hover:border-primary hover:text-primary transition-colors duration-100"
                          >
                            Open
                            <ArrowRight className="w-3 h-3" />
                          </Link>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>

            {/* Right (1/3): Quick Modules + Lab Identity */}
            <div className="space-y-4">
              <div className="bg-white border border-line rounded-xl overflow-hidden">
                <div className="px-4 py-3.5 border-b border-line flex items-center justify-between">
                  <h2 className="text-sm font-semibold text-ink">Quick Modules</h2>
                  <span className="text-[11px] font-semibold uppercase tracking-[0.03em] text-ink-subtle">
                    Workflow
                  </span>
                </div>
                <div className="divide-y divide-line">
                  {quickModules.map((item) => (
                    <Link
                      key={item.href}
                      href={item.href}
                      className="flex items-center justify-between gap-3 px-4 py-3.5 hover:bg-canvas transition-colors duration-100 group"
                    >
                      <div className="flex items-center gap-3 min-w-0">
                        <div className="w-8 h-8 rounded-lg bg-surface-muted/80 border border-line flex items-center justify-center shrink-0">
                          {item.icon}
                        </div>
                        <div className="min-w-0">
                          <div className="text-[13px] font-semibold text-ink group-hover:text-primary transition-colors truncate">
                            {item.title}
                          </div>
                          <div className="text-xs text-ink-muted truncate">{item.description}</div>
                        </div>
                      </div>
                      <span className="px-2 py-0.5 rounded-md text-[11px] font-medium bg-surface-muted text-ink-muted shrink-0">
                        {item.tag}
                      </span>
                    </Link>
                  ))}
                </div>
              </div>

              {/* Compact Identity Summary */}
              <div className="bg-white border border-line rounded-xl overflow-hidden">
                <div className="px-4 py-3 border-b border-line">
                  <h2 className="text-sm font-semibold text-ink">Facility Identity</h2>
                </div>
                <div className="divide-y divide-line text-xs px-4">
                  <div className="py-2.5 flex items-center justify-between gap-2">
                    <span className="text-ink-muted">Contact Email</span>
                    <span className="font-medium text-ink flex items-center gap-1 truncate">
                      <Mail className="w-3 h-3 text-ink-subtle shrink-0" />
                      <span className="truncate">
                        {laboratory?.official_email || user?.email || "—"}
                      </span>
                    </span>
                  </div>
                  <div className="py-2.5 flex items-center justify-between gap-2">
                    <span className="text-ink-muted">Administrator</span>
                    <span className="font-medium text-ink truncate">{user?.fullName || "—"}</span>
                  </div>
                  <div className="py-2.5 flex items-center justify-between gap-2">
                    <span className="text-ink-muted">Tenant ID</span>
                    <span className="font-mono text-[11px] text-ink truncate max-w-[180px]">
                      {user?.tenantId || "Provisioned"}
                    </span>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </div>
      </DashboardShell>
    </LabGuard>
  );
}
