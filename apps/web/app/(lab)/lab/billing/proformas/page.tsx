"use client";

import { useEffect, useState } from "react";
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

interface LabTestOption {
  id: string;
  master_test_code?: string;
  master_test_name?: string;
  standard_price?: string;
}

interface TaxConfigOption {
  id: string;
  code: string;
  name: string;
  is_active: boolean;
}

export default function ProformaInvoicesPage() {
  const router = useRouter();
  const { getLabelText, settings } = useBillingMetadata();
  const { hasPermission } = usePermissions();
  const { success: toastSuccess, error: toastError } = useToast();
  const qc = useQueryClient();

  const [customerId, setCustomerId] = useState("");
  const [selectedTestId, setSelectedTestId] = useState("");
  const [description, setDescription] = useState("");
  const [quantity, setQuantity] = useState("1");
  const [unitRate, setUnitRate] = useState("");
  const [discountPct, setDiscountPct] = useState("0");
  const [gstApplicable, setGstApplicable] = useState(true);
  const [taxConfigId, setTaxConfigId] = useState("");
  const [supplyCategory, setSupplyCategory] = useState("");
  const [pricingHint, setPricingHint] = useState("");
  const [selectedProforma, setSelectedProforma] = useState<ProformaRow | null>(null);

  const proformasQ = useQuery<ProformaRow[]>({
    queryKey: ["billing-proformas"],
    queryFn: () => api.get<ProformaRow[]>("/api/v1/lab/billing/proformas"),
  });

  const testsQ = useQuery<LabTestOption[]>({
    queryKey: ["lab-tests-catalogue-lookup"],
    queryFn: async () => {
      const res = await api.get<{ items?: LabTestOption[] } | LabTestOption[]>(
        "/api/v1/lab/billing/pricing/tests"
      );
      return Array.isArray(res) ? res : res?.items || [];
    },
  });

  const taxConfigsQ = useQuery<TaxConfigOption[]>({
    queryKey: ["billing-tax-configs"],
    queryFn: () => api.get<TaxConfigOption[]>("/api/v1/lab/billing/tax/configurations"),
  });

  useEffect(() => {
    if (!selectedTestId) {
      setPricingHint("");
      return;
    }
    const test = (testsQ.data || []).find((t) => t.id === selectedTestId);
    if (test) {
      setDescription(
        `${test.master_test_name || "Lab Test"}${
          test.master_test_code ? ` (${test.master_test_code})` : ""
        }`
      );
    }
    let cancelled = false;
    void api
      .post<{
        tax_amount: string;
        grand_total: string;
        lines: Array<{
          pricing_source: string;
          applied_unit_rate: string;
          discount_percent: string;
        }>;
      }>("/api/v1/lab/billing/pricing/preview", {
        customer_id: customerId || undefined,
        allow_legacy_rate_fallback: true,
        gst_applicable: gstApplicable,
        override_supply_category: supplyCategory || undefined,
        lines: [
          {
            lab_test_id: selectedTestId,
            quantity: quantity || "1",
            override_tax_configuration_id: taxConfigId || undefined,
          },
        ],
      })
      .then((res) => {
        if (cancelled) return;
        const first = res.lines?.[0];
        if (first) {
          setUnitRate(first.applied_unit_rate);
          setDiscountPct(first.discount_percent || "0");
          setPricingHint(
            `Rate source: ${first.pricing_source}${
              Number(first.discount_percent) > 0 ? ` (${first.discount_percent}% discount)` : ""
            } • Est. Total: ${formatCurrency(res.grand_total, settings)} (Tax: ${formatCurrency(
              res.tax_amount,
              settings
            )})`
          );
        }
      })
      .catch(() => {
        if (!cancelled && test?.standard_price) {
          setUnitRate(test.standard_price);
          setPricingHint("Standard catalogue price");
        }
      });
    return () => {
      cancelled = true;
    };
  }, [
    selectedTestId,
    customerId,
    quantity,
    gstApplicable,
    taxConfigId,
    supplyCategory,
    testsQ.data,
    settings,
  ]);

  const createMut = useMutation({
    mutationFn: () =>
      api.post<ProformaRow>("/api/v1/lab/billing/proformas", {
        customer_id: customerId,
        gst_applicable: gstApplicable,
        tax_configuration_id: taxConfigId || undefined,
        override_supply_category: supplyCategory || undefined,
        lines: [
          {
            lab_test_id: selectedTestId || undefined,
            description: description.trim(),
            quantity: quantity || "1.000",
            unit_rate: unitRate,
            discount_percent: discountPct || "0",
          },
        ],
      }),
    onSuccess: (pi) => {
      toastSuccess(`Proforma ${pi.proforma_number} created.`);
      setSelectedTestId("");
      setDescription("");
      setUnitRate("");
      setDiscountPct("0");
      setPricingHint("");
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
                className="rounded-lg bg-primary px-2.5 py-1 text-[11px] font-semibold text-white"
              >
                Issue Proforma
              </button>
              <button
                type="button"
                onClick={() => deleteMut.mutate(r.id)}
                disabled={deleteMut.isPending}
                className="inline-flex items-center gap-1 rounded-lg border border-status-error/25 bg-status-error-tint px-2 py-1 text-[11px] font-semibold text-status-error-ink"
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
              className="inline-flex items-center gap-1 rounded-lg bg-ink px-2.5 py-1 text-[11px] font-semibold text-white"
            >
              <ArrowRightLeft className="h-3 w-3" />
              <span>To Tax Invoice</span>
            </button>
          )}
          <button
            type="button"
            onClick={() => setSelectedProforma(r)}
            className="rounded-lg border border-line-strong bg-white px-2.5 py-1 text-[11px] font-semibold text-ink-muted"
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
        <div className="rounded-xl border border-signal-yellow/40 bg-status-warning-tint px-4 py-2.5 text-xs font-bold text-status-warning-ink">
          {mandatoryBanner}
        </div>
      )}

      {hasPermission("Billing:create:all") && (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            createMut.mutate();
          }}
          className="space-y-3 rounded-2xl border border-line bg-white p-4"
        >
          <div className="grid grid-cols-1 gap-3 md:grid-cols-6">
            <div className="md:col-span-2">
              <CustomerSelector value={customerId} onChange={setCustomerId} required />
            </div>
            <div className="md:col-span-2">
              <select
                value={selectedTestId}
                onChange={(e) => setSelectedTestId(e.target.value)}
                className="w-full rounded-xl border border-line-strong bg-white px-3 py-2 text-xs"
              >
                <option value="">Select catalogue test (auto-fetch customer rate)...</option>
                {(testsQ.data || []).map((t) => (
                  <option key={t.id} value={t.id}>
                    {t.master_test_code ? `${t.master_test_code} — ` : ""}
                    {t.master_test_name || "Lab Test"}
                  </option>
                ))}
              </select>
            </div>
            <div className="md:col-span-2">
              <input
                type="text"
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                required
                placeholder="Testing service description"
                className="w-full rounded-xl border border-line-strong px-3 py-2 text-xs"
              />
            </div>
          </div>

          <div className="grid grid-cols-1 gap-3 md:grid-cols-6">
            <div className="flex gap-1.5">
              <input
                type="number"
                step="0.001"
                value={quantity}
                onChange={(e) => setQuantity(e.target.value)}
                required
                placeholder="Qty"
                className="w-1/3 rounded-xl border border-line-strong px-2 py-2 text-xs"
              />
              <input
                type="number"
                step="0.01"
                value={unitRate}
                onChange={(e) => setUnitRate(e.target.value)}
                required
                placeholder="Unit Rate"
                className="w-2/3 rounded-xl border border-line-strong px-2.5 py-2 text-xs"
              />
            </div>
            <input
              type="number"
              step="0.01"
              value={discountPct}
              onChange={(e) => setDiscountPct(e.target.value)}
              placeholder="Discount %"
              className="rounded-xl border border-line-strong px-3 py-2 text-xs"
            />
            <div className="flex overflow-hidden rounded-xl border border-line-strong bg-canvas text-xs font-semibold">
              <button
                type="button"
                onClick={() => setGstApplicable(true)}
                className={`flex-1 px-2.5 py-2 ${
                  gstApplicable ? "bg-ink text-white" : "text-ink-muted"
                }`}
              >
                With GST
              </button>
              <button
                type="button"
                onClick={() => setGstApplicable(false)}
                className={`flex-1 px-2.5 py-2 ${
                  !gstApplicable ? "bg-ink text-white" : "text-ink-muted"
                }`}
              >
                Without GST
              </button>
            </div>
            <select
              value={taxConfigId}
              disabled={!gstApplicable}
              onChange={(e) => setTaxConfigId(e.target.value)}
              className="rounded-xl border border-line-strong bg-white px-2.5 py-2 text-xs disabled:opacity-50"
            >
              <option value="">Auto Active GST</option>
              {(taxConfigsQ.data || [])
                .filter((c) => c.is_active)
                .map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.code} — {c.name}
                  </option>
                ))}
            </select>
            <select
              value={supplyCategory}
              disabled={!gstApplicable}
              onChange={(e) => setSupplyCategory(e.target.value)}
              className="rounded-xl border border-line-strong bg-white px-2.5 py-2 text-xs disabled:opacity-50"
            >
              <option value="">Auto Supply Type</option>
              <option value="INTRA_STATE">Intra-State (CGST+SGST)</option>
              <option value="INTER_STATE">Inter-State (IGST)</option>
              <option value="EXEMPT">Exempt (0%)</option>
              <option value="NIL_RATED">Nil-Rated (0%)</option>
              <option value="EXPORT">Export / LUT (0%)</option>
            </select>
            <button
              type="submit"
              disabled={createMut.isPending}
              className="inline-flex items-center justify-center gap-1 rounded-xl bg-ink px-3 py-2 text-xs font-semibold text-white"
            >
              <Plus className="h-3.5 w-3.5" />
              <span>Create Proforma</span>
            </button>
          </div>
          {pricingHint && (
            <div className="rounded-xl bg-canvas px-3 py-1.5 text-xs font-medium text-primary">
              {pricingHint}
            </div>
          )}
        </form>
      )}

      <div className="rounded-2xl border border-line bg-white p-4">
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
