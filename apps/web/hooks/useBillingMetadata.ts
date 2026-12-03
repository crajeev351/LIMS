"use client";

import { useMemo } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/services/api";
import { useLabAuth } from "@/modules/auth/LabAuthProvider";

export interface BillingWorkflowState {
  workflow_code: string;
  state_code: string;
  display_name: string;
  display_order: number;
  color_code: string;
  is_terminal: boolean;
  locks_editing: boolean;
  posts_to_ledger: boolean;
  counts_as_outstanding: boolean;
  is_immutable: boolean;
  is_financial_terminal: boolean;
  allows_billing: boolean;
  custom_metadata?: Record<string, unknown> | null;
}

export interface BillingWorkflowTransition {
  workflow_code: string;
  from_state_code: string;
  to_state_code: string;
  transition_name: string;
  requires_reason: boolean;
  required_permission?: string | null;
}

export interface BillingReasonOption {
  id: string;
  category: string;
  code: string;
  title: string;
  description?: string | null;
  requires_explanation: boolean;
}

export interface PaymentMethodOption {
  code: string;
  display_name: string;
  requires_reference: boolean;
  requires_bank_details: boolean;
  requires_cheque_details: boolean;
  is_online_gateway: boolean;
  sort_order: number;
}

export interface AgeingBucketOption {
  code: string;
  label: string;
  min_days_overdue: number;
  max_days_overdue?: number | null;
  color_code: string;
  sort_order: number;
}

export interface ExpenseCategoryOption {
  id: string;
  code: string;
  name: string;
  description?: string | null;
  requires_attachment: boolean;
  sort_order: number;
}

export interface CollectionStatusOption {
  code: string;
  display_name: string;
  color_code: string;
  is_terminal: boolean;
  sort_order: number;
}

export interface DocumentLabelOption {
  code: string;
  document_type: string;
  label_key: string;
  label_text: string;
  locale: string;
  is_protected_mandatory: boolean;
}

export interface RoundingRuleOption {
  code: string;
  rounding_scope: string;
  rounding_mode: string;
  decimal_places: number;
  emit_round_off_line: boolean;
  is_default: boolean;
}

export interface GstinRuleOption {
  country_code: string;
  regex_pattern: string;
  checksum_algorithm: string;
  state_code_map_json: Record<string, string>;
}

export interface FinancialReportOption {
  report_code: string;
  name: string;
  description: string;
  category: string;
  supported_exports_json: string[];
  required_permission_code: string;
  sort_order: number;
}

export interface LedgerTransactionTypeOption {
  code: string;
  display_name: string;
  normal_side: string;
}

export interface PricingOptionItem {
  code: string;
  display_name: string;
}

export interface BillingLabSettingsSummary {
  currency_code?: string | null;
  timezone?: string | null;
  date_format?: string | null;
  financial_year_start_month?: number | null;
}

export interface BillingMetadataOptionsResponse {
  workflow_states: Record<string, BillingWorkflowState[]>;
  workflow_transitions: Record<string, BillingWorkflowTransition[]>;
  reasons: Record<string, BillingReasonOption[]>;
  payment_methods: PaymentMethodOption[];
  ageing_buckets: AgeingBucketOption[];
  expense_categories: ExpenseCategoryOption[];
  collection_statuses: CollectionStatusOption[];
  document_labels: DocumentLabelOption[];
  rounding_rules: RoundingRuleOption[];
  gstin_rules: GstinRuleOption[];
  financial_reports: FinancialReportOption[];
  ledger_transaction_types: LedgerTransactionTypeOption[];
  pricing_dimensions: PricingOptionItem[];
  charge_types: PricingOptionItem[];
  calculation_modes: PricingOptionItem[];
  trigger_modes: PricingOptionItem[];
  laboratory_settings: BillingLabSettingsSummary;
}

export function formatCurrency(
  amount: string | number | null | undefined,
  settings?: BillingLabSettingsSummary | null,
  currencyOverride?: string | null
): string {
  const num = Number(amount ?? 0);
  const safeNum = Number.isFinite(num) ? num : 0;
  const currencyCode = (currencyOverride || settings?.currency_code || "").trim().toUpperCase();
  if (!currencyCode) {
    return safeNum.toFixed(2);
  }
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

export function formatDate(
  value: string | Date | null | undefined,
  settings?: BillingLabSettingsSummary | null,
  includeTime = false
): string {
  if (!value) return "—";
  const dt = value instanceof Date ? value : new Date(value);
  if (Number.isNaN(dt.getTime())) return String(value);
  const tz = settings?.timezone || undefined;
  try {
    if (includeTime) {
      return new Intl.DateTimeFormat(undefined, {
        timeZone: tz,
        year: "numeric",
        month: "short",
        day: "2-digit",
        hour: "2-digit",
        minute: "2-digit",
      }).format(dt);
    }
    const fmt = (settings?.date_format || "").toUpperCase();
    const parts = new Intl.DateTimeFormat("en-CA", {
      timeZone: tz,
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
    }).formatToParts(dt);
    const y = parts.find((p) => p.type === "year")?.value || "";
    const m = parts.find((p) => p.type === "month")?.value || "";
    const d = parts.find((p) => p.type === "day")?.value || "";
    if (fmt.startsWith("DD/MM")) return `${d}/${m}/${y}`;
    if (fmt.startsWith("MM/DD")) return `${m}/${d}/${y}`;
    return `${y}-${m}-${d}`;
  } catch {
    return String(value);
  }
}

const DEFAULT_SLATE_COLORS = {
  bg: "bg-slate-100",
  text: "text-slate-700",
  border: "border-slate-200",
  dot: "bg-slate-500",
};

const COLOR_TOKEN_CLASSES: Record<
  string,
  { bg: string; text: string; border: string; dot: string }
> = {
  emerald: {
    bg: "bg-emerald-50",
    text: "text-emerald-700",
    border: "border-emerald-200",
    dot: "bg-emerald-500",
  },
  amber: {
    bg: "bg-amber-50",
    text: "text-amber-800",
    border: "border-amber-200",
    dot: "bg-amber-500",
  },
  rose: {
    bg: "bg-rose-50",
    text: "text-rose-700",
    border: "border-rose-200",
    dot: "bg-rose-500",
  },
  blue: {
    bg: "bg-blue-50",
    text: "text-blue-700",
    border: "border-blue-200",
    dot: "bg-blue-500",
  },
  indigo: {
    bg: "bg-indigo-50",
    text: "text-indigo-700",
    border: "border-indigo-200",
    dot: "bg-indigo-500",
  },
  orange: {
    bg: "bg-orange-50",
    text: "text-orange-700",
    border: "border-orange-200",
    dot: "bg-orange-500",
  },
  slate: DEFAULT_SLATE_COLORS,
};

export function resolveColorClasses(colorCode?: string | null): {
  bg: string;
  text: string;
  border: string;
  dot: string;
} {
  const key = (colorCode || "slate").toLowerCase();
  return COLOR_TOKEN_CLASSES[key] ?? DEFAULT_SLATE_COLORS;
}

export function usePermissions() {
  const { user } = useLabAuth();

  return useMemo(() => {
    const perms = new Set((user?.permissions || []).map((p) => String(p).toLowerCase()));
    const roleUp = String(user?.role || "").toUpperCase();
    const isAdmin =
      roleUp === "LAB_ADMIN" ||
      roleUp === "LAB_DIRECTOR" ||
      roleUp === "SUPER_ADMIN" ||
      perms.has("*:*:*");

    const hasPermission = (permissionCode: string): boolean => {
      if (isAdmin) return true;
      const target = permissionCode.toLowerCase();
      if (perms.has(target)) return true;
      const [mod, act] = target.split(":");
      if (mod && act && perms.has(`${mod}:${act}:all`)) return true;
      return false;
    };

    return {
      permissions: user?.permissions || [],
      isAdmin,
      hasPermission,
    };
  }, [user]);
}

export function useBillingMetadata() {
  const query = useQuery<BillingMetadataOptionsResponse>({
    queryKey: ["billing-metadata-options"],
    queryFn: () => api.get<BillingMetadataOptionsResponse>("/api/v1/lab/billing/metadata/options"),
    staleTime: 5 * 60 * 1000,
    gcTime: 30 * 60 * 1000,
  });

  const getWorkflowStates = (workflowCode: string): BillingWorkflowState[] => {
    return query.data?.workflow_states?.[workflowCode] || [];
  };

  const getStateMeta = (workflowCode: string, stateCode?: string | null) => {
    const list = getWorkflowStates(workflowCode);
    const upper = String(stateCode || "").toUpperCase();
    const found = list.find((s) => s.state_code.toUpperCase() === upper);
    return {
      state: found || null,
      displayName: found?.display_name || upper.replace(/_/g, " ") || "—",
      colors: resolveColorClasses(found?.color_code),
    };
  };

  const getTransitionsFrom = (workflowCode: string, fromState?: string | null) => {
    const list = query.data?.workflow_transitions?.[workflowCode] || [];
    const upper = String(fromState || "").toUpperCase();
    return list.filter((t) => t.from_state_code.toUpperCase() === upper);
  };

  const getLabelText = (code: string, fallback = ""): string => {
    const found = (query.data?.document_labels || []).find(
      (l) => l.code.toUpperCase() === code.toUpperCase()
    );
    return found?.label_text || fallback;
  };

  return {
    ...query,
    metadata: query.data,
    settings: query.data?.laboratory_settings,
    getWorkflowStates,
    getStateMeta,
    getTransitionsFrom,
    getLabelText,
  };
}
