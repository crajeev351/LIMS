"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowRightLeft, Plus, Trash2 } from "lucide-react";
import { api } from "@/services/api";
import { useToast } from "@/components/ui/Toast";
import { DataTable, type Column } from "@/components/ui/DataTable";
import {
  formatCurrency,
  formatDate,
  useBillingMetadata,
  usePermissions,
} from "@/hooks/useBillingMetadata";
import { BillingShell } from "@/components/billing/BillingShell";
import { BillingStatusPill } from "@/components/billing/BillingStatusPill";
import { CustomerSelector } from "@/components/billing/CustomerSelector";
import { HtmlPdfPreviewFrame } from "@/components/billing/HtmlPdfPreviewFrame";

interface ProformaRow {
  id: string;
  proforma_number: string;
  proforma_date: string;
  validity_date: string;
  currency_code: string;
  total_amount: string;
  mandatory_marking_text: string;
  status: string;
  pdf_hash_sha256?: string | null;
}

export default function ProformaInvoicesPage() {
  const router = useRouter();
  const { getLabelText, settings } = useBillingMetadata();
  const { hasPermission } = usePermissions();
  const { success: toastSuccess, error: toastError } = useToast();
  const qc = useQueryClient();

  const [customerId, setCustomerId] = useState("");
  const [description, setDescription] = useState("");
  const [unitRate, setUnitRate] = useState("");
  const [selectedProforma, setSelectedProforma] = useState<ProformaRow | null>(null);

  const proformasQ = useQuery<ProformaRow[]>({
    queryKey: ["billing-proformas"],
    queryFn: () => api.get<ProformaRow[]>("/api/v1/lab/billing/proformas"),
  });

  const createMut = useMutation({
    mutationFn: () =>
      api.post<ProformaRow>("/api/v1/lab/billing/proformas", {
        customer_id: customerId,
        lines: [{ description: description.trim(), quantity: "1.000", unit_rate: unitRate }],
      }),
    onSuccess: (pi) => {
      toastSuccess(`Proforma ${pi.proforma_number} created.`);
      setDescription("");
      setUnitRate("");
      void qc.invalidateQueries({ queryKey: ["billing-proformas"] });
    },
    onError: (err) => toastError(err instanceof Error ? err.message : "Create proforma failed"),
  });

  const issueMut = useMutation({
    mutationFn: (id: string) =>
      api.post(`/api/v1/lab/billing/proformas/${id}/transition`, { target_state: "ISSUED" }),
    onSuccess: () => {
      toastSuccess("Proforma issued.");
      void qc.invalidateQueries({ queryKey: ["billing-proformas"] });
    },
    onError: (err) => toastError(err instanceof Error ? err.message : "Issue proforma failed"),
  });

  const convertMut = useMutation({
    mutationFn: (id: string) =>
      api.post<{ target_id: string }>(`/api/v1/lab/billing/proformas/${id}/convert-to-invoice`, {}),
    onSuccess: (res) => {
      toastSuccess("Converted Proforma to Tax Invoice Draft.");
      router.push(`/lab/billing/invoices/${res.target_id}`);
    },
    onError: (err) => toastError(err instanceof Error ? err.message : "Conversion failed"),
  });

  const deleteMut = useMutation({
    mutationFn: (id: string) => api.delete(`/api/v1/lab/billing/proformas/${id}`),
    onSuccess: () => {
      toastSuccess("Draft proforma deleted.");
      setSelectedProforma(null);
      void qc.invalidateQueries({ queryKey: ["billing-proformas"] });
    },
    onError: (err) => toastError(err instanceof Error ? err.message : "Delete failed"),
  });

  const mandatoryBanner = getLabelText("PROFORMA_NOT_TAX_INVOICE");

  const columns: Column<ProformaRow>[] = [
    {
      key: "proforma_number",
      header: "Proforma #",
      render: (r) => <span className="font-mono font-bold">{r.proforma_number}</span>,
    },
    { key: "proforma_date", header: "Date", render: (r) => formatDate(r.proforma_date, settings) },
    {
      key: "validity_date",
      header: "Valid Until",
      render: (r) => formatDate(r.validity_date, settings),
    },
    {
      key: "total_amount",
      header: "Total",
      align: "right",
      render: (r) => (
        <span className="font-mono font-semibold">
          {formatCurrency(r.total_amount, settings, r.currency_code)}
        </span>
      ),
    },
    {
      key: "status",
      header: "Status",
      render: (r) => <BillingStatusPill workflowCode="PROFORMA_INVOICE" stateCode={r.status} />,
    },
    {
      key: "actions",
      header: "Actions",
      render: (r) => (
        <div className="flex flex-wrap gap-1.5">
          {r.status === "DRAFT" && hasPermission("Billing:edit:all") && (
            <>
              <button
                type="button"
                onClick={() => issueMut.mutate(r.id)}
                className="rounded-lg bg-blue-600 px-2.5 py-1 text-[11px] font-semibold text-white"
              >
                Issue Proforma
              </button>
              <button
                type="button"
                onClick={() => deleteMut.mutate(r.id)}
                disabled={deleteMut.isPending}
                className="inline-flex items-center gap-1 rounded-lg border border-rose-200 bg-rose-50 px-2 py-1 text-[11px] font-semibold text-rose-700"
              >
                <Trash2 className="h-3 w-3" />
                <span>Delete</span>
              </button>
            </>
          )}
          {r.status === "ISSUED" && hasPermission("Billing:create:all") && (
            <button
              type="button"
              onClick={() => convertMut.mutate(r.id)}
              className="inline-flex items-center gap-1 rounded-lg bg-slate-900 px-2.5 py-1 text-[11px] font-semibold text-white"
            >
              <ArrowRightLeft className="h-3 w-3" />
              <span>To Tax Invoice</span>
            </button>
          )}
          <button
            type="button"
            onClick={() => setSelectedProforma(r)}
            className="rounded-lg border border-slate-300 bg-white px-2.5 py-1 text-[11px] font-semibold text-slate-700"
          >
            Preview PDF
          </button>
        </div>
      ),
    },
  ];

  return (
    <BillingShell
      title="Proforma Invoice Management"
      subtitle={mandatoryBanner || "Non-posting pre-payment proforma documents."}
      backHref="/lab/billing"
      backLabel="Accounts Dashboard"
    >
      {mandatoryBanner && (
        <div className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-2.5 text-xs font-bold text-amber-900">
          {mandatoryBanner}
        </div>
      )}

      {hasPermission("Billing:create:all") && (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            createMut.mutate();
          }}
          className="grid grid-cols-1 gap-3 rounded-2xl border border-slate-200 bg-white p-4 shadow-sm md:grid-cols-5"
        >
          <div className="md:col-span-2">
            <CustomerSelector value={customerId} onChange={setCustomerId} required />
          </div>
          <input
            type="text"
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            required
            placeholder="Testing service description"
            className="rounded-xl border border-slate-300 px-3 py-2 text-xs"
          />
          <input
            type="number"
            step="0.01"
            value={unitRate}
            onChange={(e) => setUnitRate(e.target.value)}
            required
            placeholder="Unit Rate"
            className="rounded-xl border border-slate-300 px-3 py-2 text-xs"
          />
          <button
            type="submit"
            disabled={createMut.isPending}
            className="inline-flex items-center justify-center gap-1 rounded-xl bg-slate-900 px-3 py-2 text-xs font-semibold text-white"
          >
            <Plus className="h-3.5 w-3.5" />
            <span>Create Proforma</span>
          </button>
        </form>
      )}

      <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
        <DataTable
          columns={columns}
          data={proformasQ.data || []}
          isLoading={proformasQ.isLoading}
        />
      </div>

      {selectedProforma && (
        <HtmlPdfPreviewFrame
          title={`Proforma PDF (${selectedProforma.proforma_number})`}
          pdfPath={`/api/v1/lab/billing/proformas/${selectedProforma.id}/pdf`}
          sha256={selectedProforma.pdf_hash_sha256}
        />
      )}
    </BillingShell>
  );
}
