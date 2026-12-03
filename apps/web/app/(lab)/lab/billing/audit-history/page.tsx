"use client";

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/services/api";
import { DataTable, type Column } from "@/components/ui/DataTable";
import { formatDate, useBillingMetadata } from "@/hooks/useBillingMetadata";
import { BillingShell } from "@/components/billing/BillingShell";

interface AuditRow {
  id: string;
  entity_type: string;
  entity_id?: string | null;
  action: string;
  change_reason?: string | null;
  created_at?: string | null;
}

export default function FinancialAuditHistoryPage() {
  const { settings } = useBillingMetadata();
  const [entityType, setEntityType] = useState("");

  const auditQ = useQuery<AuditRow[]>({
    queryKey: ["billing-audit-history", entityType],
    queryFn: () =>
      api.get<AuditRow[]>("/api/v1/lab/billing/periods/audit-history", {
        params: { entity_type: entityType.trim() || undefined },
      }),
  });

  const columns: Column<AuditRow>[] = [
    {
      key: "created_at",
      header: "Timestamp",
      render: (r) => formatDate(r.created_at, settings, true),
    },
    {
      key: "entity_type",
      header: "Entity Type",
      render: (r) => <span className="font-mono font-semibold">{r.entity_type}</span>,
    },
    {
      key: "action",
      header: "Action",
      render: (r) => <span className="font-semibold text-blue-700">{r.action}</span>,
    },
    {
      key: "entity_id",
      header: "Entity ID",
      render: (r) => (
        <span className="font-mono text-[11px]">{r.entity_id ? r.entity_id.slice(0, 8) : "—"}</span>
      ),
    },
    { key: "change_reason", header: "Audit Justification", render: (r) => r.change_reason || "—" },
  ];

  return (
    <BillingShell
      title="Financial Audit History"
      subtitle="Read-only immutable trail of invoice issuances, payment verifications, adjustments, period locks, and tax changes."
      backHref="/lab/billing"
      backLabel="Accounts Dashboard"
      actions={
        <input
          type="text"
          value={entityType}
          onChange={(e) => setEntityType(e.target.value)}
          placeholder="Filter entity type (e.g. INVOICE)"
          className="rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs"
        />
      }
    >
      <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
        <DataTable columns={columns} data={auditQ.data || []} isLoading={auditQ.isLoading} />
      </div>
    </BillingShell>
  );
}
