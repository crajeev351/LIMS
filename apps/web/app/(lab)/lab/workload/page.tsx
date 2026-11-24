"use client";

import { useEffect, useState } from "react";
import {
  Activity,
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
  active_schedules_count: number;
  scheduled_minutes: number;
  utilization_percentage: number;
}

interface SectionDashboardData {
  section_id: string;
  section_name: string;
  total_schedules_count: number;
  total_scheduled_minutes: number;
  total_technicians_count: number;
  available_capacity_minutes: number;
  capacity_utilization_percentage: number;
  workload_band: string;
  technicians_breakdown: TechnicianWorkloadItem[];
}

interface RebalanceSuggestionItem {
  schedule_id: string;
  test_record_id: string;
  test_id_number: string;
  current_technician_id: string;
  current_technician_name: string;
  suggested_technician_id: string;
  suggested_technician_name: string;
  scheduled_date: string;
  duration_minutes: number;
  reason: string;
}

export default function WorkloadConsolePage() {
  const { user, logout } = useLabAuth();
  const { success: toastSuccess, error: toastError } = useToast();
  const { settings } = useSchedulingMetadata();

  const [sections, setSections] = useState<any[]>([]);
  const [selectedSectionId, setSelectedSectionId] = useState("");
  const [dashboardData, setDashboardData] = useState<SectionDashboardData | null>(null);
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
      const [dashRes, rebRes] = await Promise.all([
        api.get(`/api/v1/lab/workload/section/${secId}/dashboard`) as Promise<SectionDashboardData>,
        api.get(`/api/v1/lab/workload/section/${secId}/rebalance-suggestions`) as Promise<any>,
      ]);
      setDashboardData(dashRes);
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
        schedule_id: s.schedule_id,
        new_technician_id: s.suggested_technician_id,
      }));

      await api.post(`/api/v1/lab/workload/section/${selectedSectionId}/rebalance-apply`, {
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

  const getBandBadge = (band: string) => {
    const b = band?.toUpperCase() || "NORMAL";
    if (b === "HIGH" || b === "OVERLOAD") {
      return (
        <span className="inline-flex items-center px-3 py-1 rounded-full text-xs font-bold bg-red-100 text-red-800 dark:bg-red-950/40 dark:text-red-300 border border-red-300 dark:border-red-800">
          HIGH LOAD ({dashboardData?.capacity_utilization_percentage || 0}%)
        </span>
      );
    }
    if (b === "LOW") {
      return (
        <span className="inline-flex items-center px-3 py-1 rounded-full text-xs font-bold bg-amber-100 text-amber-800 dark:bg-amber-950/40 dark:text-amber-300 border border-amber-300 dark:border-amber-800">
          LOW CAPACITY ({dashboardData?.capacity_utilization_percentage || 0}%)
        </span>
      );
    }
    return (
      <span className="inline-flex items-center px-3 py-1 rounded-full text-xs font-bold bg-emerald-100 text-emerald-800 dark:bg-emerald-950/40 dark:text-emerald-300 border border-emerald-300 dark:border-emerald-800">
        BALANCED ({dashboardData?.capacity_utilization_percentage || 0}%)
      </span>
    );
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
            <div>
              <h1 className="text-2xl font-bold tracking-tight text-slate-900 dark:text-white">
                Section Workload & Capacity Management
              </h1>
              <p className="text-sm text-slate-500 dark:text-slate-400 mt-1">
                Technician capacity monitoring, load-band classification, and automated workload
                rebalancing.
              </p>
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
                  <span>ACTIVE SCHEDULES</span>
                  <Activity className="w-4 h-4 text-blue-500" />
                </div>
                <div className="text-2xl font-bold text-slate-900 dark:text-white">
                  {dashboardData.total_schedules_count}
                </div>
                <div className="text-xs text-slate-500">Total test slots pending or underway</div>
              </div>

              <div className="bg-white dark:bg-slate-900 p-5 rounded-xl border border-slate-200 dark:border-slate-800 shadow-sm space-y-2">
                <div className="text-xs font-semibold text-slate-500 dark:text-slate-400 flex items-center justify-between">
                  <span>SCHEDULED TIME</span>
                  <Clock className="w-4 h-4 text-indigo-500" />
                </div>
                <div className="text-2xl font-bold text-slate-900 dark:text-white">
                  {Math.round(dashboardData.total_scheduled_minutes / 60)} hrs
                </div>
                <div className="text-xs text-slate-500">
                  {dashboardData.total_scheduled_minutes} total allocated minutes
                </div>
              </div>

              <div className="bg-white dark:bg-slate-900 p-5 rounded-xl border border-slate-200 dark:border-slate-800 shadow-sm space-y-2">
                <div className="text-xs font-semibold text-slate-500 dark:text-slate-400 flex items-center justify-between">
                  <span>ACTIVE ANALYSTS</span>
                  <Users className="w-4 h-4 text-emerald-500" />
                </div>
                <div className="text-2xl font-bold text-slate-900 dark:text-white">
                  {dashboardData.total_technicians_count}
                </div>
                <div className="text-xs text-slate-500">
                  {Math.round(dashboardData.available_capacity_minutes / 60)} available capacity hrs
                </div>
              </div>

              <div className="bg-white dark:bg-slate-900 p-5 rounded-xl border border-slate-200 dark:border-slate-800 shadow-sm space-y-2">
                <div className="text-xs font-semibold text-slate-500 dark:text-slate-400 flex items-center justify-between">
                  <span>WORKLOAD STATUS</span>
                  <BarChart3 className="w-4 h-4 text-amber-500" />
                </div>
                <div className="pt-1">{getBandBadge(dashboardData.workload_band)}</div>
                <div className="text-xs text-slate-500">
                  Target threshold: {settings?.workload_band_high_threshold || 80}% max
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
                  {dashboardData?.technicians_breakdown?.map((tech) => {
                    const isHigh =
                      tech.utilization_percentage > (settings?.workload_band_high_threshold || 80);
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
                            {tech.active_schedules_count} tests
                          </span>
                        </td>
                        <td className="py-3 px-4 text-slate-600 dark:text-slate-300">
                          {(tech.scheduled_minutes / 60).toFixed(1)} hrs ({tech.scheduled_minutes}m)
                        </td>
                        <td className="py-3 px-4">
                          <div className="w-full bg-slate-200 dark:bg-slate-700 h-2 rounded-full overflow-hidden max-w-[120px]">
                            <div
                              className={`h-full rounded-full ${
                                isHigh ? "bg-red-500" : "bg-blue-600"
                              }`}
                              style={{ width: `${Math.min(tech.utilization_percentage, 100)}%` }}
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
                            {tech.utilization_percentage}%
                          </span>
                        </td>
                      </tr>
                    );
                  })}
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
                        {sug.test_id_number} ({sug.duration_minutes} mins)
                      </div>
                      <div className="text-slate-500">{sug.reason}</div>
                    </div>

                    <div className="flex items-center gap-3 font-medium">
                      <span className="px-2 py-1 rounded bg-red-100 text-red-800 dark:bg-red-950 dark:text-red-300">
                        {sug.current_technician_name}
                      </span>
                      <ArrowRight className="w-4 h-4 text-slate-400" />
                      <span className="px-2 py-1 rounded bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300">
                        {sug.suggested_technician_name}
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
