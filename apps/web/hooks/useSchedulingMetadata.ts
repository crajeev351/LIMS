"use client";

import { useQuery } from "@tanstack/react-query";
import { api } from "@/services/api";

export interface WorkflowState {
  id: string;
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
  custom_metadata?: Record<string, unknown> | null;
}

export interface WorkflowTransition {
  id: string;
  workflow_code: string;
  from_state_code: string;
  to_state_code: string;
  transition_name: string;
  required_permission?: string | null;
  requires_reason: boolean;
}

export interface PriorityDefinition {
  id: string;
  code: string;
  name: string;
  weight: number;
  color_code: string;
  is_default: boolean;
  is_active: boolean;
}

export interface ReasonCatalogueItem {
  id: string;
  category: string;
  code: string;
  title: string;
  description?: string | null;
  requires_explanation: boolean;
  is_active: boolean;
}

export interface SpecimenMappingRule {
  id: string;
  rule_code: string;
  name: string;
  description: string;
}

export interface SchedulingSettings {
  id: string;
  tenant_id: string;
  working_days: number[];
  working_hours_start: string;
  working_hours_end: string;
  calendar_slot_granularity_minutes: number;
  default_schedule_buffer_minutes: number;
  daily_job_card_run_time: string;
  daily_job_card_grouping_mode: string;
  workload_band_low_threshold: number;
  workload_band_high_threshold: number;
  overdue_grace_hours: number;
  reminder_offset_hours: number;
  enforce_technician_competencies: boolean;
  allow_conflict_overrides: boolean;
  default_job_card_paper_size: string;
  suggestion_weights: Record<string, unknown>;
}

export interface SchedulingMetadataOverview {
  states: WorkflowState[];
  transitions: WorkflowTransition[];
  priorities: PriorityDefinition[];
  reasons: ReasonCatalogueItem[];
  specimen_mapping_rules: SpecimenMappingRule[];
  settings?: SchedulingSettings | null;
}

export function useSchedulingMetadata() {
  const query = useQuery<SchedulingMetadataOverview>({
    queryKey: ["scheduling-metadata-overview"],
    queryFn: async () => {
      const res = (await api.get(
        "/api/v1/lab/scheduling/metadata/overview"
      )) as SchedulingMetadataOverview;
      return res;
    },
    staleTime: 5 * 60 * 1000,
    gcTime: 30 * 60 * 1000,
  });

  const getStateMeta = (
    workflowCode?: string | null,
    stateCode?: string | null
  ): WorkflowState | undefined => {
    if (!workflowCode || !stateCode) return undefined;
    const wCode = workflowCode.toUpperCase();
    const sCode = stateCode.toUpperCase();
    return (query.data?.states || []).find(
      (s) => s.workflow_code?.toUpperCase() === wCode && s.state_code?.toUpperCase() === sCode
    );
  };

  const getPriorityMeta = (priorityCode?: string | null): PriorityDefinition | undefined => {
    if (!priorityCode) return undefined;
    const pCode = priorityCode.toUpperCase();
    return (query.data?.priorities || []).find((p) => p.code?.toUpperCase() === pCode);
  };

  const getReasonsByCategory = (category?: string | null): ReasonCatalogueItem[] => {
    if (!category) return [];
    const cat = category.toUpperCase();
    return (query.data?.reasons || []).filter((r) => {
      if (!r.is_active) return false;
      const rCat = r.category?.toUpperCase() || "";
      if (cat === "CANCELLATION" || cat === "CANCEL") {
        return rCat.includes("CANCEL") || rCat === "TEST_CANCELLATION";
      }
      if (cat === "RESCHEDULE" || cat === "RESCHEDULING") {
        return rCat.includes("RESCHED");
      }
      if (cat === "REASSIGNMENT" || cat === "REASSIGN") {
        return rCat.includes("REASSIGN");
      }
      if (cat === "DISCREPANCY") {
        return rCat.includes("DISCREP") || rCat === "SAMPLE_DISCREPANCY";
      }
      return rCat === cat;
    });
  };

  return {
    ...query,
    metadata: query.data,
    states: query.data?.states || [],
    transitions: query.data?.transitions || [],
    priorities: query.data?.priorities || [],
    reasons: query.data?.reasons || [],
    rules: query.data?.specimen_mapping_rules || [],
    settings: query.data?.settings,
    getStateMeta,
    getPriorityMeta,
    getReasonsByCategory,
  };
}
