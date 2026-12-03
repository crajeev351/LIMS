"use client";

import { useParams } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/services/api";
import { BillingShell } from "@/components/billing/BillingShell";
import { CustomerBillingTabs } from "@/components/billing/CustomerBillingTabs";

interface CustomerDetail {
  id: string;
  customer_code: string;
  name: string;
  billing_name?: string | null;
  state_code?: string | null;
}

export default function CustomerBillingProfilePage() {
  const params = useParams<{ id: string }>();
  const customerId = String(params?.id || "");

  const customerQ = useQuery<CustomerDetail>({
    queryKey: ["customer-detail-header", customerId],
    queryFn: () => api.get<CustomerDetail>(`/api/v1/lab/customers/${customerId}`),
    enabled: Boolean(customerId),
  });

  const c = customerQ.data;
  return (
    <BillingShell
      title={c ? `${c.customer_code} — ${c.billing_name || c.name}` : "Customer Billing Profile"}
      subtitle="Commercial billing profile, invoices, verified payments, running ledger statement, and credit limits."
      backHref="/lab/customers"
      backLabel="Customer Directory"
    >
      <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
        {customerId ? <CustomerBillingTabs customerId={customerId} /> : null}
      </div>
    </BillingShell>
  );
}
