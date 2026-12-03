"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import { api } from "@/services/api";
import { useToast } from "@/components/ui/Toast";
import { DataTable, type Column } from "@/components/ui/DataTable";
import { usePermissions } from "@/hooks/useBillingMetadata";
import { BillingShell } from "@/components/billing/BillingShell";

interface VendorRow {
  id: string;
  name: string;
  gstin?: string | null;
  contact_email?: string | null;
  contact_phone?: string | null;
  is_active: boolean;
}

export default function VendorManagementPage() {
  const { hasPermission } = usePermissions();
  const { success: toastSuccess, error: toastError } = useToast();
  const qc = useQueryClient();

  const [name, setName] = useState("");
  const [gstin, setGstin] = useState("");
  const [email, setEmail] = useState("");
  const [phone, setPhone] = useState("");

  const vendorsQ = useQuery<VendorRow[]>({
    queryKey: ["billing-vendors"],
    queryFn: () => api.get<VendorRow[]>("/api/v1/lab/billing/expenses/vendors"),
  });

  const createMut = useMutation({
    mutationFn: () =>
      api.post("/api/v1/lab/billing/expenses/vendors", {
        name: name.trim(),
        gstin: gstin.trim() || undefined,
        contact_email: email.trim() || undefined,
        contact_phone: phone.trim() || undefined,
      }),
    onSuccess: () => {
      toastSuccess("Supplier registered.");
      setName("");
      setGstin("");
      setEmail("");
      setPhone("");
      void qc.invalidateQueries({ queryKey: ["billing-vendors"] });
    },
    onError: (err) => toastError(err instanceof Error ? err.message : "Failed to save vendor"),
  });

  const columns: Column<VendorRow>[] = [
    {
      key: "name",
      header: "Vendor Name",
      render: (r) => <span className="font-semibold">{r.name}</span>,
    },
    {
      key: "gstin",
      header: "GSTIN",
      render: (r) => <span className="font-mono">{r.gstin || "—"}</span>,
    },
    { key: "contact_email", header: "Email", render: (r) => r.contact_email || "—" },
    { key: "contact_phone", header: "Phone", render: (r) => r.contact_phone || "—" },
    { key: "is_active", header: "Status", render: (r) => (r.is_active ? "Active" : "Inactive") },
  ];

  return (
    <BillingShell
      title="Vendor Management"
      subtitle="Laboratory supplier master for calibration, consumables, and operational expenses."
      backHref="/lab/billing/expenses"
      backLabel="Expenses"
    >
      {hasPermission("Billing:create:all") && (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            createMut.mutate();
          }}
          className="grid grid-cols-1 gap-3 rounded-2xl border border-slate-200 bg-white p-4 shadow-sm md:grid-cols-5"
        >
          <input
            type="text"
            value={name}
            onChange={(e) => setName(e.target.value)}
            required
            placeholder="Vendor legal name"
            className="rounded-xl border border-slate-300 px-3 py-2 text-xs"
          />
          <input
            type="text"
            value={gstin}
            onChange={(e) => setGstin(e.target.value)}
            placeholder="Optional GSTIN (15-char)"
            className="rounded-xl border border-slate-300 px-3 py-2 text-xs font-mono"
          />
          <input
            type="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            placeholder="Contact email"
            className="rounded-xl border border-slate-300 px-3 py-2 text-xs"
          />
          <input
            type="text"
            value={phone}
            onChange={(e) => setPhone(e.target.value)}
            placeholder="Contact phone"
            className="rounded-xl border border-slate-300 px-3 py-2 text-xs"
          />
          <button
            type="submit"
            disabled={createMut.isPending}
            className="inline-flex items-center justify-center gap-1 rounded-xl bg-slate-900 px-3 py-2 text-xs font-semibold text-white"
          >
            <Plus className="h-3.5 w-3.5" />
            <span>Add Vendor</span>
          </button>
        </form>
      )}

      <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
        <DataTable columns={columns} data={vendorsQ.data || []} isLoading={vendorsQ.isLoading} />
      </div>
    </BillingShell>
  );
}
