/**
 * React Native Hook for dynamic testing workflow states, transitions,
 * reasons, and execution settings (Rule Block: Zero Hardcoding).
 */

import { useState, useEffect, useCallback } from "react";
import { mobileApi } from "../services/api";
import { logger } from "../utils/logger";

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
  transitions: any[];
  reasons: TestingReasonItem[];
  settings: TestingExecutionSettings;
}

export function useMobileTestingMetadata() {
  const [data, setData] = useState<TestingMetadataOverview | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const fetchMetadata = useCallback(async () => {
    try {
      setIsLoading(true);
      setError(null);
      const res = await mobileApi.get<TestingMetadataOverview>(
        "/api/v1/lab/testing/metadata/overview"
      );
      setData(res);
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : "Failed to load metadata";
      setError(msg);
      logger.error("Failed to fetch mobile testing metadata:", msg);
    } finally {
      setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchMetadata();
  }, [fetchMetadata]);

  const getStateMeta = (stateCode: string, workflowCode?: string) => {
    const code = stateCode?.toUpperCase();
    const match = data?.states.find(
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
    return (data?.reasons || []).filter((r) => r.category.toUpperCase() === cat);
  };

  return {
    metadata: data,
    isLoading,
    error,
    refresh: fetchMetadata,
    getStateMeta,
    getReasonsByCategory,
    settings: data?.settings,
  };
}
