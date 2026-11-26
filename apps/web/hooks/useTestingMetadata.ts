"use client";

import { useQuery } from "@tanstack/react-query";
import { api } from "@/services/api";

export interface TestingWorkflowState {
  workflow_code: string;
  state_code: string;
  display_name: string;
  display_order: number;
  color_code: string;
  is_terminal: boolean;
  locks_editing: boolean;
  counts_as_overdue: boolean;
  counts_as_completed: boolean;
  allows_handover: boolean;
  allows_scheduling: boolean;
}

export interface TestingWorkflowTransition {
  workflow_code: string;
  from_state_code: string;
  to_state_code: string;
  transition_name: string;
  required_permission?: string | null;
  requires_reason: boolean;
}

export interface TestingReasonItem {
  id: string;
  category: string;
  code: string;
  title: string;
  description?: string | null;
  requires_explanation: boolean;
}

export interface TestingExecutionSettings {
  required_sample_verification_checks: string[];
  allow_technician_pause: boolean;
  max_pause_duration_hours: number;
  equipment_calibration_enforcement: string;
  max_attachment_size_mb: number;
  allowed_attachment_mimes: string[];
  offline_sync_max_batch_size: number;
  offline_cache_ttl_hours: number;
}

export interface TestingMetadataOverview {
  states?: TestingWorkflowState[];
  execution_states?: TestingWorkflowState[];
  datasheet_states?: TestingWorkflowState[];
  transitions?: TestingWorkflowTransition[];
  execution_transitions?: TestingWorkflowTransition[];
  datasheet_transitions?: TestingWorkflowTransition[];
  reasons?: TestingReasonItem[] | Record<string, TestingReasonItem[]>;
  settings?: TestingExecutionSettings | null;
  execution_settings?: TestingExecutionSettings | null;
  allowed_attachment_mimes?: string[];
  max_attachment_size_mb?: number;
}

export function useTestingMetadata() {
  const query = useQuery<TestingMetadataOverview>({
    queryKey: ["testing-metadata-overview"],
    queryFn: async () => {
      const res = (await api.get(
        "/api/v1/lab/testing/metadata/overview"
      )) as TestingMetadataOverview;
      return res;
    },
    staleTime: 5 * 60 * 1000,
    gcTime: 30 * 60 * 1000,
  });

  // Consolidate states whether backend returns states array or split execution_states/datasheet_states
  const states: TestingWorkflowState[] = [
    ...(query.data?.states ?? []),
    ...(query.data?.execution_states ?? []),
    ...(query.data?.datasheet_states ?? []),
  ].filter(
    (s, idx, arr) =>
      arr.findIndex((x) => x.state_code === s.state_code && x.workflow_code === s.workflow_code) ===
      idx
  );

  // Consolidate transitions
  const transitions: TestingWorkflowTransition[] = [
    ...(query.data?.transitions ?? []),
    ...(query.data?.execution_transitions ?? []),
    ...(query.data?.datasheet_transitions ?? []),
  ];

  // Flatten reasons if grouped by category object or array
  const rawReasons = query.data?.reasons;
  const reasons: TestingReasonItem[] = Array.isArray(rawReasons)
    ? rawReasons
    : rawReasons && typeof rawReasons === "object"
      ? Object.values(rawReasons).flat()
      : [];

  const settings = query.data?.execution_settings ?? query.data?.settings;
  const allowed_attachment_mimes = settings?.allowed_attachment_mimes ??
    query.data?.allowed_attachment_mimes ?? [
      "application/pdf",
      "image/jpeg",
      "image/png",
      "application/vnd.ms-excel",
      "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ];
  const max_attachment_size_mb =
    settings?.max_attachment_size_mb ?? query.data?.max_attachment_size_mb ?? 25;

  const getStateMeta = (stateCode?: string | null, workflowCode?: string | null) => {
    if (!stateCode) {
      return {
        displayName: "Unknown",
        colorCode: "#64748b",
        locksEditing: false,
        isTerminal: false,
      };
    }
    const code = stateCode.toUpperCase();
    const match = states.find(
      (s) =>
        s.state_code?.toUpperCase() === code &&
        (!workflowCode || s.workflow_code?.toUpperCase() === workflowCode.toUpperCase())
    );
    return {
      displayName: match?.display_name || stateCode,
      colorCode: match?.color_code || "#64748b",
      locksEditing: Boolean(match?.locks_editing),
      isTerminal: Boolean(match?.is_terminal),
    };
  };

  const getReasonsByCategory = (category: string): TestingReasonItem[] => {
    if (!category) return [];
    const cat = category.toUpperCase();

    // Check if directly keyed in grouped reasons dictionary
    if (rawReasons && !Array.isArray(rawReasons) && typeof rawReasons === "object") {
      const dict = rawReasons as Record<string, TestingReasonItem[]>;
      if (dict[cat]) return dict[cat] ?? [];
      if ((cat === "RETURN" || cat === "CORRECTION") && dict["RETURN_FOR_CORRECTION"]) {
        return dict["RETURN_FOR_CORRECTION"] ?? [];
      }
      if (cat === "REOPEN" && dict["REOPEN"]) return dict["REOPEN"] ?? [];
      if (cat === "CANCEL" && dict["TEST_CANCELLATION"]) return dict["TEST_CANCELLATION"] ?? [];
      if (cat === "RESCHEDULE" && dict["RESCHEDULING"]) return dict["RESCHEDULING"] ?? [];
      if (cat === "PAUSE" && dict["TEST_PAUSE"]) return dict["TEST_PAUSE"] ?? [];
      if (cat === "DEVIATION" && dict["TEST_DEVIATION"]) return dict["TEST_DEVIATION"] ?? [];
      if (cat === "RETEST" && dict["RETEST"]) return dict["RETEST"] ?? [];
      if (cat === "HOLD" && (dict["HOLD"] || dict["EXECUTION_HOLD"])) {
        return (dict["HOLD"] || dict["EXECUTION_HOLD"]) ?? [];
      }
      if (cat === "CALIBRATION" && dict["CALIBRATION_OVERRIDE"]) {
        return dict["CALIBRATION_OVERRIDE"] ?? [];
      }
    }

    return reasons.filter((r) => {
      const rCat = r.category?.toUpperCase() || "";
      if (cat === "RETURN" || cat === "CORRECTION") {
        return rCat.includes("RETURN") || rCat.includes("CORRECTION");
      }
      if (cat === "REOPEN") {
        return rCat.includes("REOPEN");
      }
      if (cat === "CANCEL" || cat === "CANCELLATION") {
        return rCat.includes("CANCEL");
      }
      if (cat === "RESCHEDULE" || cat === "RESCHEDULING") {
        return rCat.includes("RESCHED");
      }
      if (cat === "PAUSE") {
        return rCat.includes("PAUSE");
      }
      if (cat === "HOLD") {
        return rCat.includes("HOLD");
      }
      if (cat === "DEVIATION") {
        return rCat.includes("DEVIAT");
      }
      if (cat === "RETEST") {
        return rCat.includes("RETEST") || rCat.includes("REPEAT");
      }
      if (cat === "CALIBRATION") {
        return rCat.includes("CALIB") || rCat.includes("OVERRIDE");
      }
      return rCat === cat;
    });
  };

  return {
    ...query,
    states,
    execution_states: query.data?.execution_states ?? [],
    datasheet_states: query.data?.datasheet_states ?? [],
    transitions,
    reasons,
    settings,
    allowed_attachment_mimes,
    max_attachment_size_mb,
    getStateMeta,
    getReasonsByCategory,
  };
}
