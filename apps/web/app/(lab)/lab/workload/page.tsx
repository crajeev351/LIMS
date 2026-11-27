"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import {
  Activity,
  ArrowLeft,
  ArrowRight,
  BarChart3,
  CheckCircle2,
  Clock,
  RefreshCw,
  Shuffle,
  Users,
} from "lucide-react";
import { useLabAuth } from "@/modules/auth/LabAuthProvider";
import { LabGuard } from "@/modules/auth/LabGuard";
import { DashboardShell } from "@/components/layout/DashboardShell";
import { labNavItems } from "@/modules/lab/navigation";
import { useToast } from "@/components/ui/Toast";
import { useSchedulingMetadata } from "@/hooks/useSchedulingMetadata";
import { api } from "@/services/api";

interface TechnicianWorkloadItem {
  technician_id: string;
  technician_name: string;
  active_assignments_count: number;
  total_scheduled_minutes: number;
  available_capacity_minutes: number;
  capacity_utilization_percentage: number;
  workload_band: string;
  is_available: boolean;
}

interface SectionDashboardData {
  section_id: string;
  section_name: string;
  scheduled_today_count: number;
  pending_tests_count: number;
  in_progress_tests_count: number;
  completed_tests_count: number;
  delayed_tests_count: number;
  on_hold_tests_count: number;
  available_technicians_count: number;
  total_technicians_count: number;
  equipment_total_count: number;
  equipment_available_count: number;
  upcoming_schedules_count: number;
}

interface RebalanceSuggestionItem {
  source_technician_id: string;
  source_technician_name: string;
  source_workload_band: string;
  target_technician_id: string;
  target_technician_name: string;
  target_workload_band: string;
  test_schedule_id: string;
  test_record_id: string;
  test_id_number: string;
  test_name: string;
  estimated_duration_minutes: number;
  scheduled_date: string;
  start_time: string;
  end_time: string;
  recommendation_reason: string;
}

export default function WorkloadConsolePage() {
  const { user, logout } = useLabAuth();
  const { success: toastSuccess, error: toastError } = useToast();
  useSchedulingMetadata();

  const [sections, setSections] = useState<any[]>([]);
  const [selectedSectionId, setSelectedSectionId] = useState("");
  const [dashboardData, setDashboardData] = useState<SectionDashboardData | null>(null);
  const [techniciansBreakdown, setTechniciansBreakdown] = useState<TechnicianWorkloadItem[]>([]);
  const [suggestions, setSuggestions] = useState<RebalanceSuggestionItem[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [isApplyingRebalance, setIsApplyingRebalance] = useState(false);

  const loadSections = async () => {
    try {
      const res = (await api.get("/api/v1/lab/sections")) as any;
      const secList = res?.items || res || [];
      setSections(secList);
      if (secList.length > 0 && !selectedSectionId) {
        setSelectedSectionId(secList[0].id);
      }
    } catch (err: any) {
      toastError(err.message || "Failed to load sections.");
    }
  };

  const loadSectionMetrics = async (secId: string) => {
    if (!secId) return;
    try {
      setIsLoading(true);
      const [dashRes, techRes, rebRes] = await Promise.all([
        api.get(
          `/api/v1/lab/workload/sections/${secId}/dashboard`
        ) as Promise<SectionDashboardData>,
        api.get(`/api/v1/lab/workload/technicians?section_id=${secId}`) as Promise<any>,
        api.get(`/api/v1/lab/workload/sections/${secId}/rebalance`) as Promise<any>,
      ]);
      setDashboardData(dashRes);
      setTechniciansBreakdown(techRes?.items || techRes || []);
      setSuggestions(rebRes?.suggestions || rebRes || []);
    } catch (err: any) {
      toastError(err.message || "Failed to load section workload metrics.");
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    loadSections();
  }, []);

  useEffect(() => {
    if (selectedSectionId) {
      loadSectionMetrics(selectedSectionId);
    }
  }, [selectedSectionId]);

  const handleApplyRebalance = async () => {
    if (!selectedSectionId || suggestions.length === 0) return;
    try {
      setIsApplyingRebalance(true);
      const assignments = suggestions.map((s) => ({
        test_schedule_id: s.test_schedule_id,
        new_technician_id: s.target_technician_id,
      }));

      await api.post(`/api/v1/lab/workload/sections/${selectedSectionId}/rebalance-apply`, {
        assignments,
      });

      toastSuccess("Section workload rebalanced successfully!");
      await loadSectionMetrics(selectedSectionId);
    } catch (err: any) {
      toastError(err.message || "Failed to apply rebalance.");
    } finally {
      setIsApplyingRebalance(false);
    }
  };

  return (
    <LabGuard>
      <DashboardShell
        portalType="lab"
        portalTitle="Laboratory Portal"
        navItems={labNavItems}
        userFullName={user?.fullName || "Lab Staff"}
        userEmail={user?.email || ""}
        userRole="Staff"
        onLogout={logout}
      >
        <div className="space-y-6">
          {/* Header */}
          <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
            <div className="flex items-start gap-3">
              <Link
                href="/lab/test-requests"
                className="mt-0.5 inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 hover:bg-slate-50 dark:hover:bg-slate-800 text-slate-700 dark:text-slate-200 transition-colors shrink-0"
                title="Back to Test Requests & Dispatch Console"
              >
                <ArrowLeft className="w-4 h-4" />
                <span>Back</span>
              </Link>
              <div>
                <h1 className="text-2xl font-bold tracking-tight text-slate-900 dark:text-white">
                  Section Workload & Capacity Management
                </h1>
                <p className="text-sm text-slate-500 dark:text-slate-400 mt-1">
                  Technician capacity monitoring, load-band classification, and automated workload
                  rebalancing.
                </p>
              </div>
            </div>
            <div className="flex items-center gap-3">
              <select
                value={selectedSectionId}
                onChange={(e) => setSelectedSectionId(e.target.value)}
                className="text-sm px-4 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 font-semibold text-slate-900 dark:text-white"
              >
                {sections.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.name} ({s.code})
                  </option>
                ))}
              </select>

              <button
                onClick={() => loadSectionMetrics(selectedSectionId)}
                disabled={isLoading}
                className="p-2 text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800 rounded-lg border border-slate-300 dark:border-slate-700"
              >
                <RefreshCw className={`w-4 h-4 ${isLoading ? "animate-spin" : ""}`} />
              </button>
            </div>
          </div>

          {/* KPI Cards Grid */}
          {dashboardData && (
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
              <div className="bg-white dark:bg-slate-900 p-5 rounded-xl border border-slate-200 dark:border-slate-800 shadow-sm space-y-2">
                <div className="text-xs font-semibold text-slate-500 dark:text-slate-400 flex items-center justify-between">
                  <span>SCHEDULED TODAY</span>
                  <Activity className="w-4 h-4 text-blue-500" />
                </div>
                <div className="text-2xl font-bold text-slate-900 dark:text-white">
                  {dashboardData.scheduled_today_count}
                </div>
                <div className="text-xs text-slate-500">
                  {dashboardData.upcoming_schedules_count} scheduled in next 7 days
                </div>
              </div>

              <div className="bg-white dark:bg-slate-900 p-5 rounded-xl border border-slate-200 dark:border-slate-800 shadow-sm space-y-2">
                <div className="text-xs font-semibold text-slate-500 dark:text-slate-400 flex items-center justify-between">
                  <span>IN-PROGRESS / PENDING</span>
                  <Clock className="w-4 h-4 text-indigo-500" />
                </div>
                <div className="text-2xl font-bold text-slate-900 dark:text-white">
                  {dashboardData.in_progress_tests_count}{" "}
                  <span className="text-xs font-normal text-slate-400">active</span> /{" "}
                  {dashboardData.pending_tests_count}{" "}
                  <span className="text-xs font-normal text-slate-400">pending</span>
                </div>
                <div className="text-xs text-slate-500">
                  {dashboardData.completed_tests_count} completed •{" "}
                  {dashboardData.delayed_tests_count} delayed
                </div>
              </div>

              <div className="bg-white dark:bg-slate-900 p-5 rounded-xl border border-slate-200 dark:border-slate-800 shadow-sm space-y-2">
                <div className="text-xs font-semibold text-slate-500 dark:text-slate-400 flex items-center justify-between">
                  <span>SECTION ANALYSTS</span>
                  <Users className="w-4 h-4 text-emerald-500" />
                </div>
                <div className="text-2xl font-bold text-slate-900 dark:text-white">
                  {dashboardData.available_technicians_count}{" "}
                  <span className="text-xs font-normal text-slate-400">available</span> /{" "}
                  {dashboardData.total_technicians_count}
                </div>
                <div className="text-xs text-slate-500">Section active staff count</div>
              </div>

              <div className="bg-white dark:bg-slate-900 p-5 rounded-xl border border-slate-200 dark:border-slate-800 shadow-sm space-y-2">
                <div className="text-xs font-semibold text-slate-500 dark:text-slate-400 flex items-center justify-between">
                  <span>EQUIPMENT HEALTH</span>
                  <BarChart3 className="w-4 h-4 text-amber-500" />
                </div>
                <div className="text-2xl font-bold text-slate-900 dark:text-white">
                  {dashboardData.equipment_available_count}{" "}
                  <span className="text-xs font-normal text-slate-400">calibrated</span> /{" "}
                  {dashboardData.equipment_total_count}
                </div>
                <div className="text-xs text-slate-500">
                  {dashboardData.on_hold_tests_count} on-hold tests in section
                </div>
              </div>
            </div>
          )}

          {/* Technician Breakdown Table */}
          <div className="bg-white dark:bg-slate-900 rounded-xl border border-slate-200 dark:border-slate-800 p-6 shadow-sm space-y-4">
            <h2 className="text-base font-semibold text-slate-900 dark:text-white flex items-center gap-2">
              <Users className="w-5 h-5 text-blue-500" />
              <span>Analyst / Technician Capacity Breakdown</span>
            </h2>

            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="bg-slate-50 dark:bg-slate-800 text-slate-600 dark:text-slate-300 text-xs font-semibold uppercase tracking-wider">
                  <tr>
                    <th className="py-3 px-4">Technician Name</th>
                    <th className="py-3 px-4">Active Tests</th>
                    <th className="py-3 px-4">Scheduled Hours</th>
                    <th className="py-3 px-4">Capacity Utilization</th>
                    <th className="py-3 px-4">Load Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-200 dark:divide-slate-800">
                  {techniciansBreakdown.length === 0 ? (
                    <tr>
                      <td colSpan={5} className="py-6 text-center text-xs text-slate-400">
                        No analysts assigned to this section yet.
                      </td>
                    </tr>
                  ) : (
                    techniciansBreakdown.map((tech) => {
                      const util = Number(tech.capacity_utilization_percentage) || 0;
                      const isHigh = tech.workload_band === "HIGH" || util > 80;
                      return (
                        <tr
                          key={tech.technician_id}
                          className="hover:bg-slate-50/50 dark:hover:bg-slate-800/50"
                        >
                          <td className="py-3 px-4 font-medium text-slate-900 dark:text-white">
                            {tech.technician_name}
                          </td>
                          <td className="py-3 px-4">
                            <span className="px-2 py-0.5 rounded text-xs bg-slate-100 dark:bg-slate-800 font-medium">
                              {tech.active_assignments_count || 0} tests
                            </span>
                          </td>
                          <td className="py-3 px-4 text-slate-600 dark:text-slate-300">
                            {((tech.total_scheduled_minutes || 0) / 60).toFixed(1)} hrs (
                            {tech.total_scheduled_minutes || 0}m)
                          </td>
                          <td className="py-3 px-4">
                            <div className="w-full bg-slate-200 dark:bg-slate-700 h-2 rounded-full overflow-hidden max-w-[120px]">
                              <div
                                className={`h-full rounded-full ${
                                  isHigh ? "bg-red-500" : "bg-blue-600"
                                }`}
                                style={{ width: `${Math.min(util, 100)}%` }}
                              />
                            </div>
                          </td>
                          <td className="py-3 px-4">
                            <span
                              className={`text-xs font-semibold px-2 py-0.5 rounded-full ${
                                isHigh
                                  ? "bg-red-100 text-red-700 dark:bg-red-950 dark:text-red-300"
                                  : "bg-emerald-100 text-emerald-700 dark:bg-emerald-950 dark:text-emerald-300"
                              }`}
                            >
                              {tech.workload_band || "NORMAL"} ({util}%)
                            </span>
                          </td>
                        </tr>
                      );
                    })
                  )}
                </tbody>
              </table>
            </div>
          </div>

          {/* Rebalance Suggestions Console */}
          <div className="bg-white dark:bg-slate-900 rounded-xl border border-slate-200 dark:border-slate-800 p-6 shadow-sm space-y-4">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
              <div>
                <h2 className="text-base font-semibold text-slate-900 dark:text-white flex items-center gap-2">
                  <Shuffle className="w-5 h-5 text-indigo-500" />
                  <span>Automated Load Rebalance Recommendations</span>
                </h2>
                <p className="text-xs text-slate-500 mt-0.5">
                  Algorithmic redistribution to alleviate bottlenecked analysts and prevent test
                  turnaround delays.
                </p>
              </div>

              {suggestions.length > 0 && (
                <button
                  onClick={handleApplyRebalance}
                  disabled={isApplyingRebalance}
                  className="inline-flex items-center gap-2 px-4 py-2 text-sm font-medium text-white bg-indigo-600 hover:bg-indigo-700 rounded-lg shadow-sm transition-colors disabled:opacity-50"
                >
                  <Shuffle className="w-4 h-4" />
                  <span>{isApplyingRebalance ? "Rebalancing..." : "Apply Rebalance"}</span>
                </button>
              )}
            </div>

            {suggestions.length === 0 ? (
              <div className="flex items-center gap-3 p-4 rounded-xl bg-emerald-50 dark:bg-emerald-950/20 border border-emerald-200 dark:border-emerald-800/50 text-emerald-800 dark:text-emerald-300 text-xs">
                <CheckCircle2 className="w-5 h-5 shrink-0" />
                <span>
                  Technician allocations are balanced within acceptable variance limits. No
                  schedules require rebalancing.
                </span>
              </div>
            ) : (
              <div className="space-y-3">
                {suggestions.map((sug, i) => (
                  <div
                    key={i}
                    className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 p-4 rounded-xl border border-slate-200 dark:border-slate-800 bg-slate-50/50 dark:bg-slate-800/40 text-xs"
                  >
                    <div className="space-y-1">
                      <div className="font-semibold text-slate-900 dark:text-white">
                        {sug.test_id_number} • {sug.test_name} ({sug.estimated_duration_minutes}{" "}
                        mins)
                      </div>
                      <div className="text-slate-500">{sug.recommendation_reason}</div>
                    </div>

                    <div className="flex items-center gap-3 font-medium">
                      <span className="px-2 py-1 rounded bg-red-100 text-red-800 dark:bg-red-950 dark:text-red-300">
                        {sug.source_technician_name} ({sug.source_workload_band})
                      </span>
                      <ArrowRight className="w-4 h-4 text-slate-400" />
                      <span className="px-2 py-1 rounded bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300">
                        {sug.target_technician_name} ({sug.target_workload_band})
                      </span>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      </DashboardShell>
    </LabGuard>
  );
}
