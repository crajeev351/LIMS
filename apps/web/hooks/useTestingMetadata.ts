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
  states: TestingWorkflowState[];
  transitions: TestingWorkflowTransition[];
  reasons: TestingReasonItem[];
  settings: TestingExecutionSettings;
  allowed_attachment_mimes: string[];
  max_attachment_size_mb: number;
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

  const states = query.data?.states ?? [];
  const transitions = query.data?.transitions ?? [];
  const reasons = query.data?.reasons ?? [];
  const settings = query.data?.settings;

  const getStateMeta = (stateCode: string, workflowCode?: string) => {
    const code = stateCode?.toUpperCase();
    const match = states.find(
      (s) =>
        s.state_code.toUpperCase() === code &&
        (!workflowCode || s.workflow_code.toUpperCase() === workflowCode.toUpperCase())
    );
    return {
      displayName: match?.display_name || stateCode || "Unknown",
      colorCode: match?.color_code || "#64748b",
      locksEditing: Boolean(match?.locks_editing),
      isTerminal: Boolean(match?.is_terminal),
    };
  };

  const getReasonsByCategory = (category: string) => {
    const cat = category?.toUpperCase();
    return reasons.filter((r) => r.category.toUpperCase() === cat);
  };

  return {
    ...query,
    states,
    transitions,
    reasons,
    settings,
    allowed_attachment_mimes: query.data?.allowed_attachment_mimes ?? [],
    max_attachment_size_mb: query.data?.max_attachment_size_mb ?? 25,
    getStateMeta,
    getReasonsByCategory,
  };
}
