"use client";

import { useQuery } from "@tanstack/react-query";
import { api } from "@/services/api";

export interface CustomerDirectoryOption {
  id: string;
  customer_code: string;
  name: string;
  billing_name?: string | null;
  state_code?: string | null;
  masked_gstin?: string | null;
}

export function useCustomerDirectoryOptions(limit = 200) {
  return useQuery<CustomerDirectoryOption[]>({
    queryKey: ["billing-customers-lookup", limit],
    queryFn: async () => {
      const res = await api.get<{ items?: CustomerDirectoryOption[] }>("/api/v1/lab/customers", {
        params: { limit },
      });
      return res?.items || [];
    },
    staleTime: 60 * 1000,
  });
}

interface CustomerSelectorProps {
  value: string;
  onChange: (customerId: string) => void;
  includeAllOption?: boolean;
  allLabel?: string;
  required?: boolean;
  className?: string;
}

export function CustomerSelector({
  value,
  onChange,
  includeAllOption = false,
  allLabel = "All Customers",
  required = false,
  className = "",
}: CustomerSelectorProps) {
  const { data: customers = [], isLoading } = useCustomerDirectoryOptions();

  return (
    <select
      value={value}
      onChange={(e) => onChange(e.target.value)}
      required={required}
      disabled={isLoading}
      className={`w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs font-medium text-slate-800 ${className}`}
    >
      <option value="">{includeAllOption ? allLabel : "Select customer..."}</option>
      {customers.map((c) => (
        <option key={c.id} value={c.id}>
          {c.customer_code} — {c.billing_name || c.name}
          {c.state_code ? ` (${c.state_code})` : ""}
        </option>
      ))}
    </select>
  );
}
