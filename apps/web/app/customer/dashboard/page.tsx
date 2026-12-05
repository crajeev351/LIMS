"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  Activity,
  Building2,
  CheckCircle2,
  ClipboardList,
  FileText,
  FlaskConical,
  LogOut,
  PackageCheck,
  Receipt,
  RefreshCw,
  ShieldCheck,
} from "lucide-react";
import { api } from "@/services/api";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { useToast } from "@/components/ui/Toast";

interface ConsignmentTestItem {
  test_record_id?: string | null;
  test_id_number?: string | null;
  test_name: string;
  sample_number: string;
  status: string;
}

interface ConsignmentSummary {
  inward_id: string;
  inward_number: string;
  received_date: string;
  status: string;
  delivery_mode: string;
  customer_ref_number?: string | null;
  total_items_count: number;
  total_samples_count: number;
  materials_summary: string;
  tests: ConsignmentTestItem[];
}

interface CustomerOverviewResponse {
  user: {
    id: string;
    email: string;
    contact_name: string;
    role: string;
    customer_id: string;
    customer_code: string;
    customer_name: string;
    organization_name?: string | null;
    laboratory_name: string;
  };
  metrics: {
    total_consignments: number;
    total_samples: number;
    tests_in_progress: number;
    tests_completed: number;
  };
  consignments: ConsignmentSummary[];
}

export default function CustomerPortalDashboardPage() {
  const router = useRouter();
  const { error: toastError } = useToast();

  const [overview, setOverview] = useState<CustomerOverviewResponse | null>(null);
  const [isLoading, setIsLoading] = useState(true);

  const loadOverview = useCallback(async () => {
    try {
      setIsLoading(true);
      const token =
        typeof window !== "undefined"
          ? sessionStorage.getItem("lims_customer_access_token") ||
            localStorage.getItem("lims_customer_access_token")
          : null;

      if (!token) {
        router.replace("/customer/login");
        return;
      }
      api.setAccessToken(token);

      try {
        const res = (await api.get("/api/v1/customer-portal/overview")) as CustomerOverviewResponse;
        setOverview(res);
      } catch (err: any) {
        // Attempt refresh token rotation if access token expired
        const refreshToken =
          typeof window !== "undefined"
            ? sessionStorage.getItem("lims_customer_refresh_token") ||
              localStorage.getItem("lims_customer_refresh_token")
            : null;
        if (err?.status === 401 && refreshToken) {
          const refRes = (await api.post("/api/v1/customer-portal/auth/refresh", {
            refresh_token: refreshToken,
          })) as any;
          if (refRes?.access_token) {
            api.setAccessToken(refRes.access_token);
            sessionStorage.setItem("lims_customer_access_token", refRes.access_token);
            localStorage.setItem("lims_customer_access_token", refRes.access_token);
            if (refRes.refresh_token) {
              sessionStorage.setItem("lims_customer_refresh_token", refRes.refresh_token);
              localStorage.setItem("lims_customer_refresh_token", refRes.refresh_token);
            }
            const retryRes = (await api.get(
              "/api/v1/customer-portal/overview"
            )) as CustomerOverviewResponse;
            setOverview(retryRes);
            return;
          }
        }
        throw err;
      }
    } catch (err: any) {
      if (err?.status === 401 || err?.status === 403) {
        if (typeof window !== "undefined") {
          sessionStorage.removeItem("lims_customer_access_token");
          localStorage.removeItem("lims_customer_access_token");
          sessionStorage.removeItem("lims_customer_refresh_token");
          localStorage.removeItem("lims_customer_refresh_token");
        }
        router.replace("/customer/login");
        return;
      }
      toastError(err?.message || "Failed to load Customer Portal dashboard.");
    } finally {
      setIsLoading(false);
    }
  }, [router, toastError]);

  useEffect(() => {
    loadOverview();
  }, [loadOverview]);

  const handleLogout = async () => {
    const refreshToken =
      typeof window !== "undefined"
        ? sessionStorage.getItem("lims_customer_refresh_token") ||
          localStorage.getItem("lims_customer_refresh_token")
        : null;
    try {
      await api.post("/api/v1/customer-portal/auth/logout", { refresh_token: refreshToken });
    } catch {
      // Ignore network errors on logout
    } finally {
      api.setAccessToken(null);
      if (typeof window !== "undefined") {
        sessionStorage.removeItem("lims_customer_access_token");
        localStorage.removeItem("lims_customer_access_token");
        sessionStorage.removeItem("lims_customer_refresh_token");
        localStorage.removeItem("lims_customer_refresh_token");
      }
      router.replace("/customer/login");
    }
  };

  if (isLoading && !overview) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-[#EDF0F3]/40">
        <div className="text-center space-y-2">
          <div className="w-8 h-8 border-4 border-[#003EED] border-t-transparent rounded-full animate-spin mx-auto" />
          <p className="text-xs font-semibold text-[#8794A2]">Loading Customer Workspace...</p>
        </div>
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-[#EDF0F3]/40 text-[#0E0E0F]">
      {/* Top Navbar */}
      <header className="bg-white border-b border-[#EDF0F3] sticky top-0 z-20">
        <div className="max-w-7xl mx-auto px-4 sm:px-8 h-16 flex items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <div className="w-9 h-9 rounded-xl bg-[#003EED] text-white flex items-center justify-center">
              <Activity className="w-5 h-5" />
            </div>
            <div>
              <h1 className="text-sm font-bold text-[#0E0E0F]">
                {overview?.user.laboratory_name || "Imperium LIMS"}
              </h1>
              <span className="text-[10px] font-bold uppercase tracking-wider text-[#003EED]">
                Client Tracking Portal
              </span>
            </div>
          </div>

          <div className="flex items-center gap-3">
            <div className="hidden sm:flex items-center gap-1.5 text-2xs font-medium bg-emerald-50 text-emerald-700 border border-emerald-200 px-2.5 py-1 rounded-full">
              <ShieldCheck className="w-3.5 h-3.5" />
              <span>Isolated Client Session</span>
            </div>

            <div className="text-right hidden sm:block">
              <p className="text-xs font-bold text-[#0E0E0F]">{overview?.user.contact_name}</p>
              <p className="text-[11px] text-[#8794A2]">{overview?.user.email}</p>
            </div>

            <Link
              href="/customer/reports"
              className="inline-flex items-center gap-1.5 px-3 py-2 text-xs font-semibold text-[#003EED] bg-blue-50 hover:bg-blue-100 border border-blue-200 rounded-xl transition-colors"
            >
              <FileText className="w-3.5 h-3.5" />
              <span>Released Reports</span>
            </Link>

            <Link
              href="/customer/billing"
              className="inline-flex items-center gap-1.5 px-3 py-2 text-xs font-semibold text-emerald-700 bg-emerald-50 hover:bg-emerald-100 border border-emerald-200 rounded-xl transition-colors"
            >
              <Receipt className="w-3.5 h-3.5" />
              <span>Invoices &amp; Receipts</span>
            </Link>

            <Link
              href="/customer/verify"
              className="hidden md:inline-flex items-center gap-1.5 px-3 py-2 text-xs font-semibold text-slate-700 bg-slate-100 hover:bg-slate-200 border border-slate-200 rounded-xl transition-colors"
            >
              <ShieldCheck className="w-3.5 h-3.5" />
              <span>Verify ULR</span>
            </Link>

            <button
              type="button"
              onClick={handleLogout}
              className="inline-flex items-center gap-1.5 px-3 py-2 text-xs font-semibold text-rose-600 bg-rose-50 hover:bg-rose-100 border border-rose-200 rounded-xl transition-colors"
            >
              <LogOut className="w-3.5 h-3.5" />
              <span>Sign Out</span>
            </button>
          </div>
        </div>
      </header>

      {/* Main Content */}
      <main className="max-w-7xl mx-auto p-4 sm:p-8 space-y-6">
        {/* Customer Organization Banner */}
        <div className="bg-white rounded-2xl border border-[#EDF0F3] p-6 shadow-xs flex flex-col sm:flex-row sm:items-center justify-between gap-4">
          <div className="flex items-start gap-4">
            <div className="w-12 h-12 rounded-2xl bg-blue-50 text-[#003EED] border border-blue-200 flex items-center justify-center shrink-0">
              <Building2 className="w-6 h-6" />
            </div>
            <div className="space-y-1">
              <div className="flex items-center gap-2 flex-wrap">
                <span className="font-mono text-xs font-bold px-2 py-0.5 rounded bg-slate-100 text-slate-700">
                  {overview?.user.customer_code}
                </span>
                <span className="text-[11px] font-semibold text-emerald-700 bg-emerald-50 px-2 py-0.5 rounded-full border border-emerald-200">
                  Verified Client Account
                </span>
              </div>
              <h2 className="text-xl font-bold text-[#0E0E0F]">
                {overview?.user.customer_name}
                {overview?.user.organization_name ? ` — ${overview.user.organization_name}` : ""}
              </h2>
              <p className="text-xs text-[#8794A2]">
                Real-time visibility into your submitted consignments, sample custody, and
                laboratory test progression.
              </p>
            </div>
          </div>

          <button
            type="button"
            onClick={loadOverview}
            disabled={isLoading}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 text-xs font-semibold text-slate-700 bg-white border border-slate-300 rounded-xl hover:bg-slate-50 shrink-0"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${isLoading ? "animate-spin text-blue-600" : ""}`} />
            <span>Refresh Status</span>
          </button>
        </div>

        {/* KPI Cards */}
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
          <div className="bg-white p-5 rounded-2xl border border-[#EDF0F3] shadow-xs">
            <span className="text-xs font-medium text-[#8794A2]">Total Consignments</span>
            <div className="flex items-baseline justify-between mt-2">
              <span className="text-2xl font-bold text-[#0E0E0F]">
                {overview?.metrics.total_consignments ?? 0}
              </span>
              <span className="p-2 bg-blue-50 text-blue-600 rounded-lg">
                <ClipboardList className="w-4 h-4" />
              </span>
            </div>
          </div>

          <div className="bg-white p-5 rounded-2xl border border-[#EDF0F3] shadow-xs">
            <span className="text-xs font-medium text-[#8794A2]">Samples Logged</span>
            <div className="flex items-baseline justify-between mt-2">
              <span className="text-2xl font-bold text-indigo-600">
                {overview?.metrics.total_samples ?? 0}
              </span>
              <span className="p-2 bg-indigo-50 text-indigo-600 rounded-lg">
                <PackageCheck className="w-4 h-4" />
              </span>
            </div>
          </div>

          <div className="bg-white p-5 rounded-2xl border border-[#EDF0F3] shadow-xs">
            <span className="text-xs font-medium text-[#8794A2]">Tests In Progress</span>
            <div className="flex items-baseline justify-between mt-2">
              <span className="text-2xl font-bold text-amber-600">
                {overview?.metrics.tests_in_progress ?? 0}
              </span>
              <span className="p-2 bg-amber-50 text-amber-600 rounded-lg">
                <FlaskConical className="w-4 h-4" />
              </span>
            </div>
          </div>

          <div className="bg-white p-5 rounded-2xl border border-[#EDF0F3] shadow-xs">
            <span className="text-xs font-medium text-[#8794A2]">Completed Tests</span>
            <div className="flex items-baseline justify-between mt-2">
              <span className="text-2xl font-bold text-emerald-600">
                {overview?.metrics.tests_completed ?? 0}
              </span>
              <span className="p-2 bg-emerald-50 text-emerald-600 rounded-lg">
                <CheckCircle2 className="w-4 h-4" />
              </span>
            </div>
          </div>
        </div>

        {/* Consignment & Test Tracker */}
        <div className="bg-white rounded-2xl border border-[#EDF0F3] shadow-xs overflow-hidden">
          <div className="px-6 py-4 border-b border-[#EDF0F3] flex items-center justify-between">
            <h3 className="text-sm font-bold text-[#0E0E0F] flex items-center gap-2">
              <FlaskConical className="w-4 h-4 text-[#003EED]" />
              <span>Submitted Consignments & Sample Testing Tracker</span>
            </h3>
            <span className="text-xs text-[#8794A2]">
              Showing {overview?.consignments.length ?? 0} consignments
            </span>
          </div>

          {(overview?.consignments ?? []).length === 0 ? (
            <div className="p-10 text-center text-xs text-[#8794A2]">
              No sample consignments have been logged for your organization yet.
            </div>
          ) : (
            <div className="divide-y divide-slate-100">
              {overview?.consignments.map((c) => (
                <div key={c.inward_id} className="p-6 space-y-3 hover:bg-slate-50/60 transition">
                  <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                    <div className="space-y-0.5">
                      <div className="flex items-center gap-2.5 flex-wrap">
                        <span className="font-mono text-sm font-bold text-[#003EED]">
                          {c.inward_number}
                        </span>
                        <StatusBadge status={c.status} />
                        {c.customer_ref_number && (
                          <span className="text-[11px] text-slate-500 font-mono">
                            Ref: {c.customer_ref_number}
                          </span>
                        )}
                      </div>
                      <p className="text-xs font-medium text-slate-700">{c.materials_summary}</p>
                    </div>
                    <div className="text-xs text-slate-500 sm:text-right">
                      <div>Received: {new Date(c.received_date).toLocaleDateString()}</div>
                      <div>
                        {c.total_samples_count} specimen(s) • {c.delivery_mode.replace(/_/g, " ")}
                      </div>
                    </div>
                  </div>

                  {c.tests.length > 0 && (
                    <div className="bg-slate-50 border border-slate-200/80 rounded-xl p-3 space-y-2">
                      <div className="text-[10px] font-bold uppercase tracking-wider text-slate-500">
                        Test Progression
                      </div>
                      <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
                        {c.tests.map((t, idx) => (
                          <div
                            key={`${t.sample_number}-${idx}`}
                            className="bg-white border border-slate-200 rounded-lg px-3 py-2 flex items-center justify-between gap-2"
                          >
                            <div className="min-w-0">
                              <div className="text-xs font-semibold text-slate-800 truncate">
                                {t.test_name}
                              </div>
                              <div className="text-[11px] font-mono text-slate-500">
                                Specimen: {t.sample_number}
                                {t.test_id_number ? ` • ${t.test_id_number}` : ""}
                              </div>
                            </div>
                            <StatusBadge status={t.status} />
                          </div>
                        ))}
                      </div>
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>
      </main>
    </div>
  );
}
