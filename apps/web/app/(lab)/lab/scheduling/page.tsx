"use client";

import { useEffect, useRef, useState } from "react";
import {
  AlertTriangle,
  Calendar as CalendarIcon,
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  Clock,
  Cpu,
  Plus,
  RefreshCw,
  Search,
  User,
  X,
  XCircle,
} from "lucide-react";
import { useLabAuth } from "@/modules/auth/LabAuthProvider";
import { LabGuard } from "@/modules/auth/LabGuard";
import { DashboardShell } from "@/components/layout/DashboardShell";
import { labNavItems } from "@/modules/lab/navigation";
import { useToast } from "@/components/ui/Toast";
import { useSchedulingMetadata } from "@/hooks/useSchedulingMetadata";
import { api } from "@/services/api";

interface CalendarEventItem {
  id: string;
  title: string;
  start: string;
  end: string;
  test_record_id: string;
  section_id: string;
  technician_id?: string | null;
  equipment_id?: string | null;
  priority: string;
  status: string;
}

interface ConflictCheckResult {
  has_conflicts: boolean;
  conflicts: Array<{
    conflict_type: string;
    description: string;
    severity: string;
  }>;
}

interface SearchableTestRecordPickerProps {
  records: any[];
  selectedRecordId: string;
  onSelect: (record: any) => void;
  disabled?: boolean;
}

function SearchableTestRecordPicker({
  records,
  selectedRecordId,
  onSelect,
  disabled = false,
}: SearchableTestRecordPickerProps) {
  const [isOpen, setIsOpen] = useState(false);
  const [search, setSearch] = useState("");
  const dropdownRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    function handleClickOutside(event: MouseEvent) {
      if (dropdownRef.current && !dropdownRef.current.contains(event.target as Node)) {
        setIsOpen(false);
      }
    }
    document.addEventListener("mousedown", handleClickOutside);
    return () => document.removeEventListener("mousedown", handleClickOutside);
  }, []);

  const selectedRecord = records.find((r) => r.id === selectedRecordId);

  const filtered = records.filter((r) => {
    if (!search.trim()) return true;
    const q = search.toLowerCase();
    const testNum = (r.test_id_number || "").toLowerCase();
    const reqNum = (r.request_number || "").toLowerCase();
    const inwNum = (r.inward_number || "").toLowerCase();
    const name = (r.test_name || "").toLowerCase();
    const code = (r.test_code || "").toLowerCase();
    const section = (r.section_name || "").toLowerCase();
    const samples = (r.samples || [])
      .map((s: any) => (s.sample_number || "").toLowerCase())
      .join(" ");
    return (
      testNum.includes(q) ||
      reqNum.includes(q) ||
      inwNum.includes(q) ||
      name.includes(q) ||
      code.includes(q) ||
      section.includes(q) ||
      samples.includes(q)
    );
  });

  return (
    <div className="relative" ref={dropdownRef}>
      <button
        type="button"
        disabled={disabled}
        onClick={() => setIsOpen(!isOpen)}
        className="w-full text-left bg-white dark:bg-slate-800 border border-slate-300 dark:border-slate-700 rounded-lg px-3 py-2 text-xs flex items-center justify-between gap-2 focus:outline-none focus:ring-1 focus:ring-blue-500 disabled:opacity-60 disabled:cursor-not-allowed"
      >
        <div className="truncate flex-1">
          {selectedRecord ? (
            <div className="flex items-center gap-1.5 flex-wrap">
              <span className="font-mono font-bold bg-blue-50 dark:bg-blue-950/60 text-blue-700 dark:text-blue-300 px-1.5 py-0.5 rounded border border-blue-200 dark:border-blue-800">
                {selectedRecord.test_id_number}
              </span>
              <span className="font-medium text-slate-900 dark:text-white">
                {selectedRecord.test_name || selectedRecord.test_code || "Test"}
              </span>
              {selectedRecord.section_name && (
                <span className="text-[10px] bg-slate-100 dark:bg-slate-700 text-slate-600 dark:text-slate-300 px-1.5 py-0.5 rounded">
                  {selectedRecord.section_name}
                </span>
              )}
            </div>
          ) : (
            <span className="text-slate-400">-- Select or Search Test Record --</span>
          )}
        </div>
        <ChevronDown className="w-4 h-4 text-slate-400 shrink-0" />
      </button>

      {isOpen && !disabled && (
        <div className="absolute z-50 left-0 right-0 mt-1 bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded-xl shadow-xl overflow-hidden animate-in fade-in zoom-in-95 duration-100">
          <div className="p-2 border-b border-slate-100 dark:border-slate-800 bg-slate-50 dark:bg-slate-800/50">
            <div className="relative">
              <Search className="w-3.5 h-3.5 absolute left-2.5 top-2.5 text-slate-400" />
              <input
                type="text"
                autoFocus
                placeholder="Search by Request #, Inward #, Test ID, or Name..."
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                className="w-full pl-8 pr-7 py-1.5 text-xs rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-blue-500"
              />
              {search && (
                <button
                  type="button"
                  onClick={() => setSearch("")}
                  className="absolute right-2 top-2 text-slate-400 hover:text-slate-600"
                >
                  <X className="w-3.5 h-3.5" />
                </button>
              )}
            </div>
            <div className="flex items-center justify-between mt-1 px-1 text-[10px] text-slate-400">
              <span>{filtered.length} eligible test records</span>
              <span className="text-blue-600 font-medium">Ready for Scheduling</span>
            </div>
          </div>

          <div className="max-h-60 overflow-y-auto p-1 divide-y divide-slate-100 dark:divide-slate-800">
            {filtered.length === 0 ? (
              <div className="p-3 text-center text-xs text-slate-400">
                No matching verified test records found.
              </div>
            ) : (
              filtered.map((r) => {
                const isCurrent = r.id === selectedRecordId;
                return (
                  <button
                    key={r.id}
                    type="button"
                    onClick={() => {
                      onSelect(r);
                      setIsOpen(false);
                      setSearch("");
                    }}
                    className={`w-full text-left p-2.5 rounded-lg text-xs flex items-start justify-between gap-2 transition-colors ${
                      isCurrent
                        ? "bg-blue-50 dark:bg-blue-950/40 text-blue-900 dark:text-blue-100 font-medium"
                        : "hover:bg-slate-50 dark:hover:bg-slate-800 text-slate-800 dark:text-slate-200"
                    }`}
                  >
                    <div className="space-y-1 min-w-0 flex-1">
                      <div className="flex items-center gap-1.5 flex-wrap">
                        <span className="font-mono font-bold text-[11px] bg-blue-100 dark:bg-blue-900/60 text-blue-800 dark:text-blue-200 px-1.5 py-0.5 rounded border border-blue-200 dark:border-blue-800">
                          {r.test_id_number}
                        </span>
                        <span className="font-semibold text-slate-900 dark:text-white">
                          {r.test_name || r.test_code || "Test"}
                        </span>
                        {r.section_name && (
                          <span className="text-[10px] bg-emerald-50 dark:bg-emerald-950/40 text-emerald-700 dark:text-emerald-300 px-1.5 py-0.5 rounded border border-emerald-200 dark:border-emerald-800">
                            {r.section_name}
                          </span>
                        )}
                      </div>
                      <div className="flex items-center gap-2 text-[10px] text-slate-500 dark:text-slate-400 flex-wrap">
                        {r.request_number && (
                          <span>
                            Req:{" "}
                            <strong className="font-mono text-slate-700 dark:text-slate-300">
                              {r.request_number}
                            </strong>
                          </span>
                        )}
                        {r.inward_number && (
                          <span>
                            Inward:{" "}
                            <strong className="font-mono text-slate-700 dark:text-slate-300">
                              {r.inward_number}
                            </strong>
                          </span>
                        )}
                        {r.samples && r.samples.length > 0 && r.samples[0].sample_number && (
                          <span>
                            Sample: <span className="font-mono">{r.samples[0].sample_number}</span>
                          </span>
                        )}
                      </div>
                    </div>
                    {isCurrent && <Check className="w-4 h-4 text-blue-600 shrink-0 mt-1" />}
                  </button>
                );
              })
            )}
          </div>
        </div>
      )}
    </div>
  );
}

export default function SchedulingCalendarPage() {
  const { user, logout } = useLabAuth();
  const { success: toastSuccess, error: toastError } = useToast();
  const { priorities, getPriorityMeta, getStateMeta, getReasonsByCategory } =
    useSchedulingMetadata();

  const [currentDate, setCurrentDate] = useState<Date>(new Date());
  const [events, setEvents] = useState<CalendarEventItem[]>([]);
  const [sections, setSections] = useState<any[]>([]);
  const [technicians, setTechnicians] = useState<any[]>([]);
  const [equipmentList, setEquipmentList] = useState<any[]>([]);
  const [selectedSection, setSelectedSection] = useState("");
  const [selectedTechnician, setSelectedTechnician] = useState("");
  const [isLoading, setIsLoading] = useState(true);

  // New Schedule Modal
  const [isScheduleModalOpen, setIsScheduleModalOpen] = useState(false);
  const [unscheduledRecords, setUnscheduledRecords] = useState<any[]>([]);
  const [formRecordId, setFormRecordId] = useState("");
  const [formSectionId, setFormSectionId] = useState("");
  const [formTechId, setFormTechId] = useState("");
  const [formEquipId, setFormEquipId] = useState("");
  const [formDate, setFormDate] = useState(new Date().toISOString().slice(0, 10));
  const [formStartTime, setFormStartTime] = useState("09:00");
  const [formEndTime, setFormEndTime] = useState("11:00");
  const [formPriority, setFormPriority] = useState("NORMAL");
  const [formDuration] = useState(120);
  const [conflictResult, setConflictResult] = useState<ConflictCheckResult | null>(null);
  const [isCheckingConflicts, setIsCheckingConflicts] = useState(false);
  const [isSavingSchedule, setIsSavingSchedule] = useState(false);

  // Cancel Modal
  const [activeEvent, setActiveEvent] = useState<CalendarEventItem | null>(null);
  const [isCancelModalOpen, setIsCancelModalOpen] = useState(false);
  const [cancelReasonId, setCancelReasonId] = useState("");
  const [cancelRemarks, setCancelRemarks] = useState("");

  const cancelReasons = getReasonsByCategory("CANCELLATION");

  const loadCalendar = async () => {
    try {
      setIsLoading(true);
      const dFrom = new Date(currentDate);
      dFrom.setDate(dFrom.getDate() - 7);
      const dTo = new Date(currentDate);
      dTo.setDate(dTo.getDate() + 14);

      const params = new URLSearchParams();
      params.set("date_from", dFrom.toISOString().slice(0, 10));
      params.set("date_to", dTo.toISOString().slice(0, 10));
      if (selectedSection) params.set("section_id", selectedSection);
      if (selectedTechnician) params.set("technician_id", selectedTechnician);

      const [calRes, secRes, techRes, eqRes] = await Promise.all([
        api.get(`/api/v1/lab/schedules/calendar?${params.toString()}`) as Promise<any>,
        api.get("/api/v1/lab/sections") as Promise<any>,
        api.get("/api/v1/lab/users?role=TECHNICIAN") as Promise<any>,
        api.get("/api/v1/lab/equipment") as Promise<any>,
      ]);

      if (calRes?.events) setEvents(calRes.events);
      else if (Array.isArray(calRes)) setEvents(calRes);

      if (secRes?.items) setSections(secRes.items);
      else if (Array.isArray(secRes)) setSections(secRes);

      if (techRes?.items) setTechnicians(techRes.items);
      else if (Array.isArray(techRes)) setTechnicians(techRes);

      if (eqRes?.items) setEquipmentList(eqRes.items);
      else if (Array.isArray(eqRes)) setEquipmentList(eqRes);
    } catch (err: any) {
      toastError(err.message || "Failed to load scheduling calendar.");
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    loadCalendar();
  }, [currentDate, selectedSection, selectedTechnician]);

  const openNewScheduleModal = async () => {
    try {
      const recordsRes = (await api.get("/api/v1/lab/test-records?status=CREATED&size=50")) as any;
      setUnscheduledRecords(recordsRes?.items || (Array.isArray(recordsRes) ? recordsRes : []));
      setIsScheduleModalOpen(true);
      setConflictResult(null);
    } catch (err: any) {
      toastError(err.message || "Failed to fetch unscheduled test records.");
    }
  };

  const handleCheckConflicts = async () => {
    if (!formDate || !formStartTime || !formEndTime) {
      toastError("Please set the date, start time, and end time first.");
      return;
    }
    try {
      setIsCheckingConflicts(true);
      const res = (await api.post("/api/v1/lab/schedules/conflicts", {
        test_record_id: formRecordId || null,
        scheduled_date: formDate,
        start_time: formStartTime,
        end_time: formEndTime,
        technician_id: formTechId || null,
        equipment_id: formEquipId || null,
        section_id: formSectionId || null,
      })) as ConflictCheckResult;
      setConflictResult(res);
      if (!res.has_conflicts) {
        toastSuccess("Slot clear: no technician, equipment, or calibration conflicts!");
      }
    } catch (err: any) {
      toastError(err.message || "Failed to run conflict check.");
    } finally {
      setIsCheckingConflicts(false);
    }
  };

  const handleCreateSchedule = async () => {
    if (!formRecordId || !formSectionId || !formDate || !formStartTime || !formEndTime) {
      toastError(
        "Please complete all required schedule fields (Test Record, Section, Date, Time)."
      );
      return;
    }
    try {
      setIsSavingSchedule(true);
      await api.post("/api/v1/lab/schedules", {
        test_record_id: formRecordId,
        section_id: formSectionId,
        technician_id: formTechId || null,
        equipment_id: formEquipId || null,
        scheduled_date: formDate,
        start_time: formStartTime,
        end_time: formEndTime,
        expected_duration_minutes: Number(formDuration) || 120,
        requested_completion_date: formDate,
        planned_completion_date: formDate,
        priority: formPriority,
        schedule_remarks: "Booked via console",
      });
      toastSuccess("Test scheduled successfully.");
      setIsScheduleModalOpen(false);
      setFormRecordId("");
      await loadCalendar();
    } catch (err: any) {
      toastError(err.message || "Failed to save schedule.");
    } finally {
      setIsSavingSchedule(false);
    }
  };

  const handleCancelSchedule = async () => {
    if (!activeEvent || !cancelReasonId) {
      toastError("Please select a cancellation reason.");
      return;
    }
    try {
      await api.post(`/api/v1/lab/schedules/${activeEvent.id}/cancel`, {
        cancellation_reason_id: cancelReasonId,
        remarks: cancelRemarks,
      });
      toastSuccess("Schedule cancelled.");
      setIsCancelModalOpen(false);
      setActiveEvent(null);
      await loadCalendar();
    } catch (err: any) {
      toastError(err.message || "Failed to cancel schedule.");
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
            <div>
              <h1 className="text-2xl font-bold tracking-tight text-slate-900 dark:text-white">
                Test Scheduling & Calendar
              </h1>
              <p className="text-sm text-slate-500 dark:text-slate-400 mt-1">
                Visual slot bookings, technician workload timelines, and automated conflict
                detection.
              </p>
            </div>
            <div className="flex items-center gap-2">
              <button
                onClick={loadCalendar}
                disabled={isLoading}
                className="inline-flex items-center gap-2 px-3 py-2 text-sm font-medium rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 hover:bg-slate-50 dark:hover:bg-slate-800 text-slate-700 dark:text-slate-200 transition-colors"
              >
                <RefreshCw className={`w-4 h-4 ${isLoading ? "animate-spin" : ""}`} />
                <span>Refresh</span>
              </button>
              <button
                onClick={openNewScheduleModal}
                className="inline-flex items-center gap-2 px-4 py-2 text-sm font-medium text-white bg-blue-600 hover:bg-blue-700 rounded-lg shadow-sm transition-colors"
              >
                <Plus className="w-4 h-4" />
                <span>Schedule Test</span>
              </button>
            </div>
          </div>

          {/* Filter Bar */}
          <div className="flex flex-col sm:flex-row items-center justify-between gap-4 bg-white dark:bg-slate-900 p-4 rounded-xl border border-slate-200 dark:border-slate-800 shadow-sm">
            <div className="flex items-center gap-2">
              <button
                onClick={() => {
                  const d = new Date(currentDate);
                  d.setDate(d.getDate() - 7);
                  setCurrentDate(d);
                }}
                className="p-2 rounded-lg border border-slate-300 dark:border-slate-700 hover:bg-slate-50 dark:hover:bg-slate-800"
              >
                <ChevronLeft className="w-4 h-4" />
              </button>
              <span className="text-sm font-semibold text-slate-800 dark:text-slate-200 px-3">
                {currentDate.toLocaleDateString(undefined, {
                  month: "short",
                  day: "numeric",
                  year: "numeric",
                })}
              </span>
              <button
                onClick={() => {
                  const d = new Date(currentDate);
                  d.setDate(d.getDate() + 7);
                  setCurrentDate(d);
                }}
                className="p-2 rounded-lg border border-slate-300 dark:border-slate-700 hover:bg-slate-50 dark:hover:bg-slate-800"
              >
                <ChevronRight className="w-4 h-4" />
              </button>
              <button
                onClick={() => setCurrentDate(new Date())}
                className="text-xs px-2.5 py-1.5 rounded border border-slate-200 dark:border-slate-700 text-slate-600 dark:text-slate-300 hover:bg-slate-50 dark:hover:bg-slate-800"
              >
                Today
              </button>
            </div>

            <div className="flex items-center gap-3">
              <select
                value={selectedSection}
                onChange={(e) => setSelectedSection(e.target.value)}
                className="text-xs px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-800 text-slate-900 dark:text-white"
              >
                <option value="">All Sections</option>
                {sections.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.name}
                  </option>
                ))}
              </select>

              <select
                value={selectedTechnician}
                onChange={(e) => setSelectedTechnician(e.target.value)}
                className="text-xs px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-800 text-slate-900 dark:text-white"
              >
                <option value="">All Technicians</option>
                {technicians.map((t) => (
                  <option key={t.id} value={t.id}>
                    {t.full_name || t.email}
                  </option>
                ))}
              </select>
            </div>
          </div>

          {/* Schedule Feed Grid */}
          <div className="bg-white dark:bg-slate-900 rounded-xl border border-slate-200 dark:border-slate-800 p-6 shadow-sm space-y-4">
            <h2 className="text-base font-semibold text-slate-900 dark:text-white flex items-center gap-2">
              <CalendarIcon className="w-5 h-5 text-blue-500" />
              <span>Active Scheduled Slots ({events.length})</span>
            </h2>

            {events.length === 0 ? (
              <div className="text-center py-12 text-slate-500 text-sm">
                No tests scheduled for the selected time window and filter criteria.
              </div>
            ) : (
              <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
                {events.map((ev) => {
                  const pMeta = getPriorityMeta(ev.priority);
                  const pColor = pMeta?.color_code || "#64748b";
                  const sMeta = getStateMeta("SCHEDULE", ev.status);
                  const sColor = sMeta?.color_code || "#64748b";

                  return (
                    <div
                      key={ev.id}
                      className="p-4 rounded-xl border border-slate-200 dark:border-slate-800 hover:border-blue-400 dark:hover:border-blue-600 transition-all bg-slate-50/50 dark:bg-slate-800/40 space-y-3"
                    >
                      <div className="flex items-start justify-between gap-2">
                        <div className="font-semibold text-sm text-slate-900 dark:text-white truncate">
                          {ev.title}
                        </div>
                        <span
                          className="px-2 py-0.5 rounded text-[10px] font-bold uppercase tracking-wider shrink-0"
                          style={{
                            backgroundColor: `${pColor}20`,
                            color: pColor,
                            border: `1px solid ${pColor}40`,
                          }}
                        >
                          {pMeta?.name || ev.priority}
                        </span>
                      </div>

                      <div className="space-y-1.5 text-xs text-slate-600 dark:text-slate-300">
                        <div className="flex items-center gap-1.5">
                          <Clock className="w-3.5 h-3.5 text-slate-400" />
                          <span>
                            {new Date(ev.start).toLocaleDateString()} •{" "}
                            {new Date(ev.start).toLocaleTimeString([], {
                              hour: "2-digit",
                              minute: "2-digit",
                            })}{" "}
                            -{" "}
                            {new Date(ev.end).toLocaleTimeString([], {
                              hour: "2-digit",
                              minute: "2-digit",
                            })}
                          </span>
                        </div>
                        {ev.technician_id && (
                          <div className="flex items-center gap-1.5">
                            <User className="w-3.5 h-3.5 text-slate-400" />
                            <span>
                              Tech:{" "}
                              {technicians.find((t) => t.id === ev.technician_id)?.full_name ||
                                ev.technician_id.slice(0, 8)}
                            </span>
                          </div>
                        )}
                        {ev.equipment_id && (
                          <div className="flex items-center gap-1.5">
                            <Cpu className="w-3.5 h-3.5 text-slate-400" />
                            <span>
                              Equip:{" "}
                              {equipmentList.find((e) => e.id === ev.equipment_id)?.name ||
                                ev.equipment_id.slice(0, 8)}
                            </span>
                          </div>
                        )}
                      </div>

                      <div className="pt-2 border-t border-slate-200 dark:border-slate-700/60 flex items-center justify-between">
                        <span
                          className="px-2 py-0.5 rounded-full text-[11px] font-medium"
                          style={{
                            backgroundColor: `${sColor}1A`,
                            color: sColor,
                          }}
                        >
                          {sMeta?.display_name || ev.status}
                        </span>

                        <button
                          onClick={() => {
                            setActiveEvent(ev);
                            setIsCancelModalOpen(true);
                          }}
                          className="text-xs text-red-600 hover:text-red-700 font-medium"
                        >
                          Cancel
                        </button>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </div>

          {/* New Schedule Modal */}
          {isScheduleModalOpen && (
            <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
              <div className="bg-white dark:bg-slate-900 rounded-xl max-w-lg w-full p-6 shadow-xl border border-slate-200 dark:border-slate-800 space-y-4 max-h-[90vh] overflow-y-auto">
                <div className="flex items-center justify-between">
                  <h3 className="text-lg font-bold text-slate-900 dark:text-white">
                    Schedule Test Record Slot
                  </h3>
                  <button
                    onClick={() => setIsScheduleModalOpen(false)}
                    className="text-slate-400 hover:text-slate-600"
                  >
                    <XCircle className="w-5 h-5" />
                  </button>
                </div>

                <div className="space-y-3 text-xs">
                  <div>
                    <label className="block font-medium text-slate-700 dark:text-slate-300 mb-1">
                      Unscheduled Test Record *
                    </label>
                    <SearchableTestRecordPicker
                      records={unscheduledRecords}
                      selectedRecordId={formRecordId}
                      onSelect={(rec) => {
                        setFormRecordId(rec.id);
                        if (rec?.section_id) setFormSectionId(rec.section_id);
                        if (rec?.priority) setFormPriority(rec.priority);
                      }}
                    />
                  </div>

                  <div className="grid grid-cols-2 gap-3">
                    <div>
                      <label className="block font-medium text-slate-700 dark:text-slate-300 mb-1">
                        Technical Section *
                      </label>
                      <select
                        value={formSectionId}
                        onChange={(e) => setFormSectionId(e.target.value)}
                        className="w-full px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 text-slate-900 dark:text-white"
                      >
                        <option value="">-- Select Section --</option>
                        {sections.map((s) => (
                          <option key={s.id} value={s.id}>
                            {s.name}
                          </option>
                        ))}
                      </select>
                    </div>

                    <div>
                      <label className="block font-medium text-slate-700 dark:text-slate-300 mb-1">
                        Priority Level
                      </label>
                      <select
                        value={formPriority}
                        onChange={(e) => setFormPriority(e.target.value)}
                        className="w-full px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 text-slate-900 dark:text-white"
                      >
                        {priorities.map((p) => (
                          <option key={p.code} value={p.code}>
                            {p.name}
                          </option>
                        ))}
                      </select>
                    </div>
                  </div>

                  <div className="grid grid-cols-2 gap-3">
                    <div>
                      <label className="block font-medium text-slate-700 dark:text-slate-300 mb-1">
                        Assigned Analyst / Technician
                      </label>
                      <select
                        value={formTechId}
                        onChange={(e) => setFormTechId(e.target.value)}
                        className="w-full px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 text-slate-900 dark:text-white"
                      >
                        <option value="">-- No Technician Assigned --</option>
                        {technicians.map((t) => (
                          <option key={t.id} value={t.id}>
                            {t.full_name || t.email}
                          </option>
                        ))}
                      </select>
                    </div>

                    <div>
                      <label className="block font-medium text-slate-700 dark:text-slate-300 mb-1">
                        Assigned Instrument / Equipment
                      </label>
                      <select
                        value={formEquipId}
                        onChange={(e) => setFormEquipId(e.target.value)}
                        className="w-full px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 text-slate-900 dark:text-white"
                      >
                        <option value="">-- No Equipment Assigned --</option>
                        {equipmentList.map((eq) => (
                          <option key={eq.id} value={eq.id}>
                            {eq.name} ({eq.instrument_id || eq.code || "Eq"})
                          </option>
                        ))}
                      </select>
                    </div>
                  </div>

                  <div className="grid grid-cols-3 gap-3">
                    <div>
                      <label className="block font-medium text-slate-700 dark:text-slate-300 mb-1">
                        Date *
                      </label>
                      <input
                        type="date"
                        value={formDate}
                        onChange={(e) => setFormDate(e.target.value)}
                        className="w-full px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 text-slate-900 dark:text-white"
                      />
                    </div>
                    <div>
                      <label className="block font-medium text-slate-700 dark:text-slate-300 mb-1">
                        Start Time *
                      </label>
                      <input
                        type="time"
                        value={formStartTime}
                        onChange={(e) => setFormStartTime(e.target.value)}
                        className="w-full px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 text-slate-900 dark:text-white"
                      />
                    </div>
                    <div>
                      <label className="block font-medium text-slate-700 dark:text-slate-300 mb-1">
                        End Time *
                      </label>
                      <input
                        type="time"
                        value={formEndTime}
                        onChange={(e) => setFormEndTime(e.target.value)}
                        className="w-full px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 text-slate-900 dark:text-white"
                      />
                    </div>
                  </div>

                  {/* Conflict Check Feedback */}
                  <div className="pt-2">
                    <button
                      type="button"
                      onClick={handleCheckConflicts}
                      disabled={isCheckingConflicts}
                      className="w-full py-2 px-3 text-xs font-semibold rounded-lg border border-blue-300 text-blue-700 dark:text-blue-300 bg-blue-50 dark:bg-blue-950/40 hover:bg-blue-100 transition-colors"
                    >
                      {isCheckingConflicts
                        ? "Inspecting Equipment & Analyst Availability..."
                        : "Run Real-time Conflict Check"}
                    </button>

                    {conflictResult && (
                      <div className="mt-2 p-3 rounded-lg text-xs space-y-1 bg-slate-100 dark:bg-slate-800">
                        {conflictResult.has_conflicts ? (
                          <div className="space-y-1">
                            <div className="flex items-center gap-1.5 font-bold text-amber-600">
                              <AlertTriangle className="w-4 h-4" />
                              <span>Potential Scheduling Conflicts Detected:</span>
                            </div>
                            {conflictResult.conflicts.map((c, i) => (
                              <p key={i} className="text-slate-700 dark:text-slate-300 pl-5">
                                • {c.description} ({c.severity})
                              </p>
                            ))}
                          </div>
                        ) : (
                          <div className="flex items-center gap-1.5 text-emerald-600 font-semibold">
                            <CheckCircle2 className="w-4 h-4" />
                            <span>
                              Slot verified: technician and calibrated equipment are fully
                              available!
                            </span>
                          </div>
                        )}
                      </div>
                    )}
                  </div>
                </div>

                <div className="flex items-center justify-end gap-2 pt-3 border-t border-slate-200 dark:border-slate-800">
                  <button
                    onClick={() => setIsScheduleModalOpen(false)}
                    className="px-4 py-2 text-xs font-medium text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800 rounded-lg"
                  >
                    Cancel
                  </button>
                  <button
                    onClick={handleCreateSchedule}
                    disabled={isSavingSchedule}
                    className="px-4 py-2 text-xs font-medium text-white bg-blue-600 hover:bg-blue-700 rounded-lg transition-colors disabled:opacity-50"
                  >
                    {isSavingSchedule ? "Saving..." : "Confirm Booking"}
                  </button>
                </div>
              </div>
            </div>
          )}

          {/* Cancellation Modal */}
          {isCancelModalOpen && activeEvent && (
            <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
              <div className="bg-white dark:bg-slate-900 rounded-xl max-w-md w-full p-6 shadow-xl border border-slate-200 dark:border-slate-800 space-y-4">
                <h3 className="text-lg font-bold text-slate-900 dark:text-white">
                  Cancel Test Schedule
                </h3>
                <p className="text-xs text-slate-500">
                  Cancelling schedule:{" "}
                  <span className="font-semibold text-slate-700 dark:text-slate-300">
                    {activeEvent.title}
                  </span>
                  . Choose a mandatory cancellation reason from the catalogue.
                </p>

                <div className="space-y-3 text-xs">
                  <div>
                    <label className="block font-medium text-slate-700 dark:text-slate-300 mb-1">
                      Cancellation Reason *
                    </label>
                    <select
                      value={cancelReasonId}
                      onChange={(e) => setCancelReasonId(e.target.value)}
                      className="w-full px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 text-slate-900 dark:text-white"
                    >
                      <option value="">-- Select Reason --</option>
                      {cancelReasons.map((r) => (
                        <option key={r.id} value={r.id}>
                          {r.title} ({r.code})
                        </option>
                      ))}
                    </select>
                  </div>

                  <div>
                    <label className="block font-medium text-slate-700 dark:text-slate-300 mb-1">
                      Remarks
                    </label>
                    <textarea
                      rows={2}
                      value={cancelRemarks}
                      onChange={(e) => setCancelRemarks(e.target.value)}
                      placeholder="Enter explanation for schedule cancellation..."
                      className="w-full px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 text-slate-900 dark:text-white"
                    />
                  </div>
                </div>

                <div className="flex items-center justify-end gap-2 pt-2">
                  <button
                    onClick={() => setIsCancelModalOpen(false)}
                    className="px-4 py-2 text-xs font-medium text-slate-600 hover:bg-slate-100 rounded-lg"
                  >
                    Back
                  </button>
                  <button
                    onClick={handleCancelSchedule}
                    disabled={!cancelReasonId}
                    className="px-4 py-2 text-xs font-medium text-white bg-red-600 hover:bg-red-700 rounded-lg disabled:opacity-50"
                  >
                    Confirm Cancellation
                  </button>
                </div>
              </div>
            </div>
          )}
        </div>
      </DashboardShell>
    </LabGuard>
  );
}
