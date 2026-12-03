import { useCallback, useEffect, useState } from "react";
import { mobileApi } from "../services/api";
import { logger } from "../utils/logger";

export interface MobileBillingSettings {
  currency_code?: string | null;
  timezone?: string | null;
  date_format?: string | null;
  financial_year_start_month?: number | null;
}

export interface MobileWorkflowState {
  workflow_code: string;
  state_code: string;
  display_name: string;
  color_code: string;
  is_terminal: boolean;
  locks_editing: boolean;
}

export interface MobilePaymentMethod {
  code: string;
  display_name: string;
  requires_reference: boolean;
  requires_bank_details: boolean;
  requires_cheque_details: boolean;
  is_online_gateway: boolean;
}

export interface MobileBillingMetadata {
  workflow_states: Record<string, MobileWorkflowState[]>;
  payment_methods: MobilePaymentMethod[];
  ageing_buckets: Array<{
    code: string;
    label: string;
    min_days_overdue: number;
    max_days_overdue?: number | null;
    color_code: string;
  }>;
  laboratory_settings: MobileBillingSettings;
}

export interface MobileBillingPolicy {
  allow_mobile_payment_entry: boolean;
  allow_mobile_invoice_view: boolean;
  allow_mobile_receipt_download: boolean;
  receipt_link_ttl_seconds: number;
  web_only_restricted_actions: string[];
  web_only_handoff_message: string;
}

export function formatMobileCurrency(
  amount: string | number | null | undefined,
  settings?: MobileBillingSettings | null,
  currencyOverride?: string | null
): string {
  const num = Number(amount ?? 0);
  const safeNum = Number.isFinite(num) ? num : 0;
  const currencyCode = (currencyOverride || settings?.currency_code || "").trim().toUpperCase();
  if (!currencyCode) return safeNum.toFixed(2);
  try {
    return new Intl.NumberFormat(undefined, {
      style: "currency",
      currency: currencyCode,
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    }).format(safeNum);
  } catch {
    return `${currencyCode} ${safeNum.toFixed(2)}`;
  }
}

export function generateIdempotencyKey(prefix = "mob"): string {
  const rand = Math.random().toString(36).slice(2, 10);
  return `${prefix}-${Date.now()}-${rand}`;
}

export function useMobileBillingMetadata() {
  const [metadata, setMetadata] = useState<MobileBillingMetadata | null>(null);
  const [mobilePolicy, setMobilePolicy] = useState<MobileBillingPolicy | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setIsLoading(true);
      setError(null);
      const [metaRes, polRes] = await Promise.all([
        mobileApi.get<MobileBillingMetadata>("/api/v1/lab/billing/metadata/options"),
        mobileApi.get<MobileBillingPolicy>("/api/v1/lab/billing/metadata/mobile-policy"),
      ]);
      setMetadata(metaRes);
      setMobilePolicy(polRes);
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : "Failed to load mobile billing config";
      setError(msg);
      logger.error("useMobileBillingMetadata error:", msg);
    } finally {
      setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const getStateLabel = (workflowCode: string, stateCode?: string | null): string => {
    const list = metadata?.workflow_states?.[workflowCode] || [];
    const upper = String(stateCode || "").toUpperCase();
    return list.find((s) => s.state_code.toUpperCase() === upper)?.display_name || upper || "-";
  };

  const isWebOnlyAction = (actionCode: string): boolean => {
    const restricted = mobilePolicy?.web_only_restricted_actions || [];
    return restricted.includes(actionCode);
  };

  return {
    metadata,
    mobilePolicy,
    settings: metadata?.laboratory_settings,
    isLoading,
    error,
    refresh: load,
    getStateLabel,
    isWebOnlyAction,
  };
}
