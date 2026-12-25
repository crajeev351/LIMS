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
                className="mt-0.5 inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold rounded-lg border border-line-strong bg-white hover:bg-surface-subtle text-ink-muted transition-colors shrink-0"
                title="Back to Test Requests & Dispatch Console"
              >
                <ArrowLeft className="w-4 h-4" />
                <span>Back</span>
              </Link>
              <div>
                <h1 className="text-2xl font-bold tracking-tight text-ink">
                  Section Workload & Capacity Management
                </h1>
                <p className="text-sm text-ink-muted mt-1">
                  Technician capacity monitoring, load-band classification, and automated workload
                  rebalancing.
                </p>
              </div>
            </div>
            <div className="flex items-center gap-3">
              <select
                value={selectedSectionId}
                onChange={(e) => setSelectedSectionId(e.target.value)}
                className="text-sm px-4 py-2 rounded-lg border border-line-strong bg-white font-semibold text-ink"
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
                className="p-2 text-ink-muted hover:bg-surface-muted/80 rounded-lg border border-line-strong"
              >
                <RefreshCw className={`w-4 h-4 ${isLoading ? "animate-spin" : ""}`} />
              </button>
            </div>
          </div>

          {/* KPI Cards Grid */}
          {dashboardData && (
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
              <div className="bg-white p-5 rounded-xl border border-line space-y-2">
                <div className="text-xs font-semibold text-ink-muted flex items-center justify-between">
                  <span>SCHEDULED TODAY</span>
                  <Activity className="w-4 h-4 text-primary" />
                </div>
                <div className="text-2xl font-bold text-ink">
                  {dashboardData.scheduled_today_count}
                </div>
                <div className="text-xs text-ink-muted">
                  {dashboardData.upcoming_schedules_count} scheduled in next 7 days
                </div>
              </div>

              <div className="bg-white p-5 rounded-xl border border-line space-y-2">
                <div className="text-xs font-semibold text-ink-muted flex items-center justify-between">
                  <span>IN-PROGRESS / PENDING</span>
                  <Clock className="w-4 h-4 text-primary" />
                </div>
                <div className="text-2xl font-bold text-ink">
                  {dashboardData.in_progress_tests_count}{" "}
                  <span className="text-xs font-normal text-ink-subtle">active</span> /{""}
                  {dashboardData.pending_tests_count}{" "}
                  <span className="text-xs font-normal text-ink-subtle">pending</span>
                </div>
                <div className="text-xs text-ink-muted">
                  {dashboardData.completed_tests_count} completed •{" "}
                  {dashboardData.delayed_tests_count} delayed
                </div>
              </div>

              <div className="bg-white p-5 rounded-xl border border-line space-y-2">
                <div className="text-xs font-semibold text-ink-muted flex items-center justify-between">
                  <span>SECTION ANALYSTS</span>
                  <Users className="w-4 h-4 text-status-success" />
                </div>
                <div className="text-2xl font-bold text-ink">
                  {dashboardData.available_technicians_count}{" "}
                  <span className="text-xs font-normal text-ink-subtle">available</span> /{""}
                  {dashboardData.total_technicians_count}
                </div>
                <div className="text-xs text-ink-muted">Section active staff count</div>
              </div>

              <div className="bg-white p-5 rounded-xl border border-line space-y-2">
                <div className="text-xs font-semibold text-ink-muted flex items-center justify-between">
                  <span>EQUIPMENT HEALTH</span>
                  <BarChart3 className="w-4 h-4 text-status-warning-ink" />
                </div>
                <div className="text-2xl font-bold text-ink">
                  {dashboardData.equipment_available_count}{" "}
                  <span className="text-xs font-normal text-ink-subtle">calibrated</span> /{""}
                  {dashboardData.equipment_total_count}
                </div>
                <div className="text-xs text-ink-muted">
                  {dashboardData.on_hold_tests_count} on-hold tests in section
                </div>
              </div>
            </div>
          )}

          {/* Technician Breakdown Table */}
          <div className="bg-white rounded-xl border border-line p-6 space-y-4">
            <h2 className="text-base font-semibold text-ink flex items-center gap-2">
              <Users className="w-5 h-5 text-primary" />
              <span>Analyst / Technician Capacity Breakdown</span>
            </h2>

            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="bg-canvas text-ink-muted text-xs font-semibold uppercase tracking-wider">
                  <tr>
                    <th className="py-3 px-4">Technician Name</th>
                    <th className="py-3 px-4">Active Tests</th>
                    <th className="py-3 px-4">Scheduled Hours</th>
                    <th className="py-3 px-4">Capacity Utilization</th>
                    <th className="py-3 px-4">Load Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line">
                  {techniciansBreakdown.length === 0 ? (
                    <tr>
                      <td colSpan={5} className="py-6 text-center text-xs text-ink-subtle">
                        No analysts assigned to this section yet.
                      </td>
                    </tr>
                  ) : (
                    techniciansBreakdown.map((tech) => {
                      const util = Number(tech.capacity_utilization_percentage) || 0;
                      const isHigh = tech.workload_band === "HIGH" || util > 80;
                      return (
                        <tr key={tech.technician_id} className="hover:bg-canvas/50">
                          <td className="py-3 px-4 font-medium text-ink">{tech.technician_name}</td>
                          <td className="py-3 px-4">
                            <span className="px-2 py-0.5 rounded text-xs bg-surface-muted font-medium">
                              {tech.active_assignments_count || 0} tests
                            </span>
                          </td>
                          <td className="py-3 px-4 text-ink-muted">
                            {((tech.total_scheduled_minutes || 0) / 60).toFixed(1)} hrs (
                            {tech.total_scheduled_minutes || 0}m)
                          </td>
                          <td className="py-3 px-4">
                            <div className="w-full bg-surface-muted h-2 rounded-full overflow-hidden max-w-[120px]">
                              <div
                                className={`h-full rounded-full ${
                                  isHigh ? "bg-status-error" : "bg-primary"
                                }`}
                                style={{ width: `${Math.min(util, 100)}%` }}
                              />
                            </div>
                          </td>
                          <td className="py-3 px-4">
                            <span
                              className={`text-xs font-semibold px-2 py-0.5 rounded-full ${
                                isHigh
                                  ? "bg-status-error-tint text-status-error-ink"
                                  : "bg-status-success-tint text-status-success-ink"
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
          <div className="bg-white rounded-xl border border-line p-6 space-y-4">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
              <div>
                <h2 className="text-base font-semibold text-ink flex items-center gap-2">
                  <Shuffle className="w-5 h-5 text-primary" />
                  <span>Automated Load Rebalance Recommendations</span>
                </h2>
                <p className="text-xs text-ink-muted mt-0.5">
                  Algorithmic redistribution to alleviate bottlenecked analysts and prevent test
                  turnaround delays.
                </p>
              </div>

              {suggestions.length > 0 && (
                <button
                  onClick={handleApplyRebalance}
                  disabled={isApplyingRebalance}
                  className="inline-flex items-center gap-2 px-4 py-2 text-sm font-medium text-white bg-primary hover:bg-primary-700 rounded-lg transition-colors disabled:opacity-50"
                >
                  <Shuffle className="w-4 h-4" />
                  <span>{isApplyingRebalance ? "Rebalancing..." : "Apply Rebalance"}</span>
                </button>
              )}
            </div>

            {suggestions.length === 0 ? (
              <div className="flex items-center gap-3 p-4 rounded-xl bg-status-success-tint border border-status-success/25 text-status-success-ink text-xs">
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
                    className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 p-4 rounded-xl border border-line bg-canvas text-xs"
                  >
                    <div className="space-y-1">
                      <div className="font-semibold text-ink">
                        {sug.test_id_number} • {sug.test_name} ({sug.estimated_duration_minutes}{" "}
                        mins)
                      </div>
                      <div className="text-ink-muted">{sug.recommendation_reason}</div>
                    </div>

                    <div className="flex items-center gap-3 font-medium">
                      <span className="px-2 py-1 rounded bg-status-error-tint text-status-error-ink">
                        {sug.source_technician_name} ({sug.source_workload_band})
                      </span>
                      <ArrowRight className="w-4 h-4 text-ink-subtle" />
                      <span className="px-2 py-1 rounded bg-status-success-tint text-status-success-ink">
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
