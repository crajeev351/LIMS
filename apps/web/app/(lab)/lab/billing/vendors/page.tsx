"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Pencil, Plus, Power, X } from "lucide-react";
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

  const [editingId, setEditingId] = useState<string | null>(null);
  const [name, setName] = useState("");
  const [gstin, setGstin] = useState("");
  const [email, setEmail] = useState("");
  const [phone, setPhone] = useState("");

  const vendorsQ = useQuery<VendorRow[]>({
    queryKey: ["billing-vendors"],
    queryFn: () => api.get<VendorRow[]>("/api/v1/lab/billing/expenses/vendors"),
  });

  const resetForm = () => {
    setEditingId(null);
    setName("");
    setGstin("");
    setEmail("");
    setPhone("");
  };

  const saveMut = useMutation({
    mutationFn: () => {
      const payload = {
        name: name.trim(),
        gstin: gstin.trim() || undefined,
        contact_email: email.trim() || undefined,
        contact_phone: phone.trim() || undefined,
      };
      return editingId
        ? api.patch(`/api/v1/lab/billing/expenses/vendors/${editingId}`, payload)
        : api.post("/api/v1/lab/billing/expenses/vendors", payload);
    },
    onSuccess: () => {
      toastSuccess(editingId ? "Vendor updated." : "Supplier registered.");
      resetForm();
      void qc.invalidateQueries({ queryKey: ["billing-vendors"] });
    },
    onError: (err) => toastError(err instanceof Error ? err.message : "Failed to save vendor"),
  });

  const toggleActiveMut = useMutation({
    mutationFn: (v: VendorRow) =>
      api.patch(`/api/v1/lab/billing/expenses/vendors/${v.id}`, {
        is_active: !v.is_active,
      }),
    onSuccess: () => {
      toastSuccess("Vendor status updated.");
      void qc.invalidateQueries({ queryKey: ["billing-vendors"] });
    },
    onError: (err) => toastError(err instanceof Error ? err.message : "Failed to update vendor"),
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
    {
      key: "actions",
      header: "Actions",
      render: (r) =>
        hasPermission("Billing:edit:all") ? (
          <div className="flex flex-wrap gap-1.5">
            <button
              type="button"
              onClick={() => {
                setEditingId(r.id);
                setName(r.name);
                setGstin(r.gstin || "");
                setEmail(r.contact_email || "");
                setPhone(r.contact_phone || "");
              }}
              className="inline-flex items-center gap-1 rounded-lg border border-line-strong bg-white px-2.5 py-1 text-[11px] font-semibold text-ink-muted"
            >
              <Pencil className="h-3 w-3" />
              <span>Edit</span>
            </button>
            <button
              type="button"
              onClick={() => toggleActiveMut.mutate(r)}
              disabled={toggleActiveMut.isPending}
              className={`inline-flex items-center gap-1 rounded-lg px-2.5 py-1 text-[11px] font-semibold ${
                r.is_active
                  ? "border border-status-error/25 bg-status-error-tint text-status-error-ink"
                  : "border border-status-success/25 bg-status-success-tint text-status-success-ink"
              }`}
            >
              <Power className="h-3 w-3" />
              <span>{r.is_active ? "Deactivate" : "Activate"}</span>
            </button>
          </div>
        ) : (
          "—"
        ),
    },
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
            saveMut.mutate();
          }}
          className="grid grid-cols-1 gap-3 rounded-2xl border border-line bg-white p-4 md:grid-cols-6"
        >
          <input
            type="text"
            value={name}
            onChange={(e) => setName(e.target.value)}
            required
            placeholder="Vendor legal name"
            className="rounded-xl border border-line-strong px-3 py-2 text-xs"
          />
          <input
            type="text"
            value={gstin}
            onChange={(e) => setGstin(e.target.value)}
            placeholder="Optional GSTIN (15-char)"
            className="rounded-xl border border-line-strong px-3 py-2 text-xs font-mono"
          />
          <input
            type="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            placeholder="Contact email"
            className="rounded-xl border border-line-strong px-3 py-2 text-xs"
          />
          <input
            type="text"
            value={phone}
            onChange={(e) => setPhone(e.target.value)}
            placeholder="Contact phone"
            className="rounded-xl border border-line-strong px-3 py-2 text-xs"
          />
          <button
            type="submit"
            disabled={saveMut.isPending}
            className="inline-flex items-center justify-center gap-1 rounded-xl bg-ink px-3 py-2 text-xs font-semibold text-white"
          >
            <Plus className="h-3.5 w-3.5" />
            <span>{editingId ? "Update Vendor" : "Add Vendor"}</span>
          </button>
          {editingId && (
            <button
              type="button"
              onClick={resetForm}
              className="inline-flex items-center justify-center gap-1 rounded-xl border border-line-strong bg-white px-3 py-2 text-xs font-semibold text-ink-muted"
            >
              <X className="h-3.5 w-3.5" />
              <span>Cancel</span>
            </button>
          )}
        </form>
      )}

      <div className="rounded-2xl border border-line bg-white p-4">
        <DataTable columns={columns} data={vendorsQ.data || []} isLoading={vendorsQ.isLoading} />
      </div>
    </BillingShell>
  );
}
