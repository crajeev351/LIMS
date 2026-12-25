"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import {
  AlertCircle,
  ArrowLeft,
  Camera,
  Check,
  CheckCircle2,
  Plus,
  RefreshCw,
  Search,
  Trash2,
  X,
} from "lucide-react";
import { useToast } from "@/components/ui/Toast";
import { api } from "@/services/api";

interface ItemRow {
  item_index: number;
  sample_name: string;
  grade_or_specification: string;
  batch_number: string;
  lot_number: string;
  heat_number: string;
  sampling_location: string;
  sampling_date: string;
  quantity: number;
  samples: Array<{
    sample_sub_index: number;
    tests: Array<{ lab_test_id: string; test_name?: string }>;
  }>;
}

export interface MasterTestOption {
  id: string;
  test_name: string;
  test_code?: string;
  section_name?: string;
  standard_code?: string;
  formula_code?: string;
  standard_price?: string | number;
}

const LOCAL_STORAGE_DRAFT_KEY = "lims_inward_counter_draft";

export function CounterIntakeConsole() {
  const { success: toastSuccess, error: toastError, info: toastInfo } = useToast();

  const [customers, setCustomers] = useState<
    Array<{ id: string; name: string; customer_code: string; gstin?: string }>
  >([]);
  const [deliveryModes, setDeliveryModes] = useState<
    Array<{ code: string; display_name: string; requires_courier_details: boolean }>
  >([]);
  const [enabledTests, setEnabledTests] = useState<MasterTestOption[]>([]);
  const [isLoadingTests, setIsLoadingTests] = useState(false);
  const [testSearchQuery, setTestSearchQuery] = useState("");
  const [activeItemIdx, setActiveItemIdx] = useState(0);

  const [customerId, setCustomerId] = useState("");
  const [deliveryMode, setDeliveryMode] = useState("HAND_DELIVERY");
  const [courierName, setCourierName] = useState("");
  const [trackingNumber, setTrackingNumber] = useState("");
  const [carrierVehicleNo, setCarrierVehicleNo] = useState("");
  const [customerRefNumber, setCustomerRefNumber] = useState("");
  const [customerRefDate, setCustomerRefDate] = useState("");
  const [sampleCondition, setSampleCondition] = useState("Good");
  const [temperatureCelsius, setTemperatureCelsius] = useState("");
  const [sealIntact, setSealIntact] = useState(true);
  const [specialInstructions, setSpecialInstructions] = useState("");

  const [items, setItems] = useState<ItemRow[]>([
    {
      item_index: 1,
      sample_name: "",
      grade_or_specification: "",
      batch_number: "",
      lot_number: "",
      heat_number: "",
      sampling_location: "",
      sampling_date: "",
      quantity: 1,
      samples: [{ sample_sub_index: 1, tests: [] }],
    },
  ]);

  const [capturedPhotos, setCapturedPhotos] = useState<
    Array<{ name: string; previewUrl: string; file: File }>
  >([]);
  const [lastSavedTime, setLastSavedTime] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [isDraftRestored, setIsDraftRestored] = useState(false);
  const cameraInputRef = useRef<HTMLInputElement>(null);

  const syncMasterTests = async (showToast = false) => {
    try {
      setIsLoadingTests(true);
      let rawList: any[] = [];
      try {
        const res: any = await api.get("/api/v1/lab/catalogue/tests?page_size=500&is_enabled=true");
        rawList = res?.items || (Array.isArray(res) ? res : []);
      } catch {
        try {
          const res: any = await api.get("/api/v1/lab/master-tests?page_size=300&is_active=true");
          rawList = res?.items || res?.tests || (Array.isArray(res) ? res : []);
        } catch {
          const res: any = await api
            .get("/api/v1/super-admin/master-tests?page_size=300&is_active=true")
            .catch(() => []);
          rawList = res?.items || (Array.isArray(res) ? res : []);
        }
      }

      if (Array.isArray(rawList) && rawList.length > 0) {
        setEnabledTests(
          rawList.map((t: any) => ({
            id: t.id,
            test_name: t.master_test_name || t.name || t.test_name || "Unnamed Test",
            test_code: t.master_test_code || t.code || t.test_code || "",
            section_name: t.discipline || t.department || t.section_name || "",
            standard_code: t.default_standard_code || t.standard_code || "",
            formula_code: t.formula_code || "",
            standard_price: t.standard_price ?? undefined,
          }))
        );
        if (showToast) {
          toastSuccess(
            "Catalogue Synced",
            `Loaded ${rawList.length} enabled tests from laboratory catalogue.`
          );
        }
      } else if (showToast) {
        toastInfo("Sync Complete", "Catalogue refreshed (0 tests found).");
      }
    } catch (err: any) {
      console.error("Master tests sync error", err);
      if (showToast) {
        toastError("Sync Failed", "Could not sync master tests catalogue.");
      }
    } finally {
      setIsLoadingTests(false);
    }
  };

  useEffect(() => {
    async function loadMetadata() {
      try {
        const [delModes, _, custRes]: any[] = await Promise.all([
          api.get("/api/v1/lab/inward/metadata/delivery-modes").catch(() => []),
          syncMasterTests(false),
          api.get("/api/v1/lab/customers?limit=100").catch(() => ({ items: [] })),
        ]);
        if (Array.isArray(delModes) && delModes.length > 0) {
          setDeliveryModes(delModes);
        } else {
          setDeliveryModes([
            {
              code: "HAND_DELIVERY",
              display_name: "Hand Delivery",
              requires_courier_details: false,
            },
            {
              code: "COURIER",
              display_name: "Courier / Speed Post",
              requires_courier_details: true,
            },
            {
              code: "TRANSPORT",
              display_name: "Logistics Transport",
              requires_courier_details: true,
            },
          ]);
        }
        if (custRes?.items) {
          setCustomers(custRes.items);
        }
      } catch (err: any) {
        console.error("Metadata load error", err);
      }
    }
    loadMetadata();

    const saved = localStorage.getItem(LOCAL_STORAGE_DRAFT_KEY);
    if (saved) {
      try {
        const parsed = JSON.parse(saved);
        if (parsed.items && parsed.items.length > 0) {
          setIsDraftRestored(true);
        }
      } catch {}
    }

    const handleWindowFocus = () => {
      syncMasterTests(false);
    };
    const handleVisibilityChange = () => {
      if (document.visibilityState === "visible") {
        syncMasterTests(false);
      }
    };
    window.addEventListener("focus", handleWindowFocus);
    document.addEventListener("visibilitychange", handleVisibilityChange);
    return () => {
      window.removeEventListener("focus", handleWindowFocus);
      document.removeEventListener("visibilitychange", handleVisibilityChange);
    };
  }, []);

  useEffect(() => {
    const timer = setInterval(() => {
      if (customerId || items[0]?.sample_name || customerRefNumber) {
        const draft = {
          customerId,
          deliveryMode,
          courierName,
          trackingNumber,
          carrierVehicleNo,
          customerRefNumber,
          customerRefDate,
          sampleCondition,
          temperatureCelsius,
          sealIntact,
          specialInstructions,
          items,
          timestamp: new Date().toLocaleTimeString(),
        };
        localStorage.setItem(LOCAL_STORAGE_DRAFT_KEY, JSON.stringify(draft));
        setLastSavedTime(draft.timestamp);
      }
    }, 10000);
    return () => clearInterval(timer);
  }, [
    customerId,
    deliveryMode,
    courierName,
    trackingNumber,
    carrierVehicleNo,
    customerRefNumber,
    customerRefDate,
    sampleCondition,
    temperatureCelsius,
    sealIntact,
    specialInstructions,
    items,
  ]);

  const saveDraftNow = () => {
    const draft = {
      customerId,
      deliveryMode,
      courierName,
      trackingNumber,
      carrierVehicleNo,
      customerRefNumber,
      customerRefDate,
      sampleCondition,
      temperatureCelsius,
      sealIntact,
      specialInstructions,
      items,
      timestamp: new Date().toLocaleTimeString(),
    };
    localStorage.setItem(LOCAL_STORAGE_DRAFT_KEY, JSON.stringify(draft));
    setLastSavedTime(draft.timestamp);
    toastSuccess("Counter draft saved.");
  };

  const restoreDraft = () => {
    try {
      const saved = localStorage.getItem(LOCAL_STORAGE_DRAFT_KEY);
      if (!saved) return;
      const parsed = JSON.parse(saved);
      if (parsed.customerId) setCustomerId(parsed.customerId);
      if (parsed.deliveryMode) setDeliveryMode(parsed.deliveryMode);
      if (parsed.courierName) setCourierName(parsed.courierName);
      if (parsed.trackingNumber) setTrackingNumber(parsed.trackingNumber);
      if (parsed.carrierVehicleNo) setCarrierVehicleNo(parsed.carrierVehicleNo);
      if (parsed.customerRefNumber) setCustomerRefNumber(parsed.customerRefNumber);
      if (parsed.customerRefDate) setCustomerRefDate(parsed.customerRefDate);
      if (parsed.sampleCondition) setSampleCondition(parsed.sampleCondition);
      if (parsed.temperatureCelsius) setTemperatureCelsius(parsed.temperatureCelsius);
      if (parsed.sealIntact !== undefined) setSealIntact(parsed.sealIntact);
      if (parsed.specialInstructions) setSpecialInstructions(parsed.specialInstructions);
      if (parsed.items) setItems(parsed.items);
      setIsDraftRestored(false);
      toastSuccess("Counter draft restored successfully.");
    } catch {
      toastError("Failed to parse saved draft.");
    }
  };

  const clearDraft = () => {
    localStorage.removeItem(LOCAL_STORAGE_DRAFT_KEY);
    setIsDraftRestored(false);
    setLastSavedTime(null);
    toastInfo("Draft cleared.");
  };

  const handlePhotoCapture = (e: React.ChangeEvent<HTMLInputElement>) => {
    const files = e.target.files;
    if (!files || files.length === 0) return;
    const newPhotos = Array.from(files).map((f) => ({
      name: f.name,
      previewUrl: URL.createObjectURL(f),
      file: f,
    }));
    setCapturedPhotos((prev) => [...prev, ...newPhotos]);
    toastSuccess(`${newPhotos.length} photo(s) attached.`);
  };

  const addItemRow = () => {
    setItems((prev) => {
      const next = [
        ...prev,
        {
          item_index: prev.length + 1,
          sample_name: "",
          grade_or_specification: "",
          batch_number: "",
          lot_number: "",
          heat_number: "",
          sampling_location: "",
          sampling_date: "",
          quantity: 1,
          samples: [{ sample_sub_index: 1, tests: [] }],
        },
      ];
      setActiveItemIdx(next.length - 1);
      return next;
    });
  };

  const removeItemRow = (idx: number) => {
    if (items.length <= 1) return;
    setItems((prev) =>
      prev.filter((_, i) => i !== idx).map((it, i) => ({ ...it, item_index: i + 1 }))
    );
    setActiveItemIdx((cur) => Math.max(0, Math.min(cur, items.length - 2)));
  };

  const addSubSample = (itemIdx: number) => {
    setItems((prev) =>
      prev.map((it, i) => {
        if (i !== itemIdx) return it;
        return {
          ...it,
          quantity: it.quantity + 1,
          samples: [...it.samples, { sample_sub_index: it.samples.length + 1, tests: [] }],
        };
      })
    );
  };

  const toggleTestOnActiveItem = (test: MasterTestOption) => {
    setItems((prev) =>
      prev.map((it, i) => {
        if (i !== activeItemIdx) return it;
        const alreadySelected = it.samples.some((s) =>
          s.tests.some((t) => t.lab_test_id === test.id)
        );
        return {
          ...it,
          samples: it.samples.map((s) => {
            if (alreadySelected) {
              return { ...s, tests: s.tests.filter((t) => t.lab_test_id !== test.id) };
            }
            if (
              s.tests.some(
                (t) =>
                  t.lab_test_id === test.id || (test.test_name && t.test_name === test.test_name)
              )
            ) {
              return s;
            }
            return {
              ...s,
              tests: [...s.tests, { lab_test_id: test.id, test_name: test.test_name }],
            };
          }),
        };
      })
    );
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!customerId) {
      toastError("Please select a commercial customer account.");
      return;
    }
    const invalidItems = items.some((it) => !it.sample_name.trim());
    if (invalidItems) {
      toastError("Every material item requires a descriptive sample name.");
      return;
    }

    try {
      setIsSubmitting(true);
      const payload = {
        customer_id: customerId,
        delivery_mode: deliveryMode,
        courier_name: courierName || null,
        tracking_number: trackingNumber || null,
        carrier_vehicle_no: carrierVehicleNo || null,
        customer_ref_number: customerRefNumber || null,
        customer_ref_date: customerRefDate || null,
        sample_condition_on_receipt: sampleCondition || null,
        temperature_celsius: temperatureCelsius ? parseFloat(temperatureCelsius) : null,
        seal_intact: sealIntact,
        special_instructions: specialInstructions || null,
        items: items.map((it) => ({
          item_index: it.item_index,
          sample_name: it.sample_name.trim(),
          grade_or_specification: it.grade_or_specification || null,
          batch_number: it.batch_number || null,
          lot_number: it.lot_number || null,
          heat_number: it.heat_number || null,
          sampling_location: it.sampling_location || null,
          sampling_date: it.sampling_date || null,
          quantity: it.quantity,
          samples: it.samples.map((s) => ({
            sample_sub_index: s.sample_sub_index,
            requested_tests: s.tests.map((t) => ({ lab_test_id: t.lab_test_id })),
          })),
        })),
      };

      const res = (await api.post("/api/v1/lab/inward", payload)) as any;
      const hasRequestedTests = payload.items.some((it) =>
        it.samples.some((s) => s.requested_tests.length > 0)
      );

      if (capturedPhotos.length > 0 && res.id) {
        for (const p of capturedPhotos) {
          const formData = new FormData();
          formData.append("file", p.file);
          formData.append("document_type", "SAMPLE_PHOTO");
          await api.post(`/api/v1/lab/inward/${res.id}/attachments`, formData).catch(() => {});
        }
      }

      if (hasRequestedTests && res.id && res.status === "RECEIVED") {
        try {
          await api.post(`/api/v1/lab/inward/${res.id}/acceptance`, {
            decision: "ACCEPTED",
            remarks: "Auto-accepted during counter intake with assigned tests",
          });
          localStorage.removeItem(LOCAL_STORAGE_DRAFT_KEY);
          toastSuccess(
            `Inward ${res.inward_number} registered & sent to Test Requests`,
            "Now assign technician and generate Job Card in one click."
          );
          window.location.href = "/lab/test-requests";
          return;
        } catch {
          // Fall back to inward detail if approval permission differs
        }
      }

      toastSuccess(
        `Inward registered: ${res.inward_number} (${res.total_samples_count} specimens logged)`
      );
      localStorage.removeItem(LOCAL_STORAGE_DRAFT_KEY);
      window.location.href = `/lab/inward/${res.id}`;
    } catch (err: any) {
      toastError(err.message || "Failed to register material inward consignment.");
    } finally {
      setIsSubmitting(false);
    }
  };

  const selectedDeliveryObj = deliveryModes.find((dm) => dm.code === deliveryMode);
  const currentItem: ItemRow = items[activeItemIdx] ??
    items[0] ?? {
      item_index: 1,
      sample_name: "",
      grade_or_specification: "",
      batch_number: "",
      lot_number: "",
      heat_number: "",
      sampling_location: "",
      sampling_date: "",
      quantity: 1,
      samples: [{ sample_sub_index: 1, tests: [] }],
    };
  const selectedIdsOnCurrent = new Set(
    currentItem.samples.flatMap((s) => s.tests.map((t) => t.lab_test_id))
  );
  const selectedTotalPrice = enabledTests
    .filter((t) => selectedIdsOnCurrent.has(t.id))
    .reduce((sum, t) => sum + (Number(t.standard_price) || 0), 0);

  const filteredTests = enabledTests.filter((t) => {
    const q = testSearchQuery.toLowerCase().trim();
    if (!q) return true;
    return (
      (t.test_name && t.test_name.toLowerCase().includes(q)) ||
      (t.test_code && t.test_code.toLowerCase().includes(q)) ||
      (t.formula_code && t.formula_code.toLowerCase().includes(q)) ||
      (t.standard_code && t.standard_code.toLowerCase().includes(q)) ||
      (t.section_name && t.section_name.toLowerCase().includes(q))
    );
  });

  const inputCls =
    "w-full h-9 px-3 rounded-lg border border-line-strong bg-surface text-[13px] text-ink placeholder:text-ink-subtle focus:outline-none focus:border-primary focus:ring-1 focus:ring-primary transition-colors";
  const labelCls = "block text-xs font-medium text-ink";

  return (
    <form onSubmit={handleSubmit} className="max-w-6xl mx-auto space-y-5">
      {/* Draft Banner */}
      {isDraftRestored && (
        <div className="bg-status-warning-tint border border-signal-yellow/50 rounded-xl px-4 py-3 flex items-center justify-between gap-3">
          <div className="flex items-center gap-2.5 text-xs text-status-warning-ink">
            <AlertCircle className="w-4 h-4 shrink-0" />
            <span>An unsubmitted counter intake draft was found in local storage.</span>
          </div>
          <div className="flex items-center gap-2 shrink-0">
            <button
              type="button"
              onClick={restoreDraft}
              className="px-3 py-1.5 bg-surface text-ink border border-line-strong text-xs font-medium rounded-lg hover:bg-surface-muted/60"
            >
              Restore Draft
            </button>
            <button
              type="button"
              onClick={clearDraft}
              className="px-3 py-1.5 bg-surface text-ink-muted border border-line text-xs font-medium rounded-lg hover:bg-surface-muted/60"
            >
              Discard
            </button>
          </div>
        </div>
      )}

      {/* Stitch Header Row (Title left, Save Draft + Register Inward right) */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div className="space-y-1 min-w-0">
          <div className="flex flex-wrap items-center gap-2.5">
            <Link
              href="/lab/inward"
              className="inline-flex items-center justify-center w-7 h-7 rounded-lg border border-line-strong bg-surface text-ink-muted hover:text-ink hover:bg-surface-muted/60 transition-colors"
              title="Back to Material Inward Register"
            >
              <ArrowLeft className="w-3.5 h-3.5" />
            </Link>
            <h1 className="text-2xl font-bold tracking-[-0.02em] text-ink">
              Material Inward Registration
            </h1>
            <span className="px-2 py-0.5 rounded-md bg-status-info-tint text-primary font-mono text-xs font-medium">
              NEW
            </span>
            {lastSavedTime && (
              <span className="inline-flex items-center gap-1 text-[11px] font-medium text-status-success-ink bg-status-success-tint border border-status-success/20 px-2 py-0.5 rounded-md">
                <CheckCircle2 className="w-3 h-3" />
                Saved {lastSavedTime}
              </span>
            )}
          </div>
          <p className="text-[13px] text-ink-muted">
            Log client PO, sample receipt condition, linked test formulas, specimen chips, and photo
            evidence.
          </p>
        </div>

        <div className="flex items-center gap-2.5 shrink-0">
          <button
            type="button"
            onClick={saveDraftNow}
            className="h-9 px-3.5 rounded-lg border border-line-strong bg-surface hover:bg-surface-muted/60 text-[13px] font-medium text-ink transition-colors whitespace-nowrap"
          >
            Save Draft
          </button>
          <button
            type="submit"
            disabled={isSubmitting}
            className="inline-flex items-center gap-2 h-9 px-4 rounded-lg bg-primary hover:bg-primary-700 text-[13px] font-medium text-white disabled:opacity-50 transition-colors whitespace-nowrap"
          >
            {isSubmitting ? (
              <RefreshCw className="w-4 h-4 animate-spin" />
            ) : (
              <Check className="w-4 h-4" />
            )}
            <span>Register Inward</span>
          </button>
        </div>
      </div>

      {/* Stitch 2-Column Split Grid */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
        {/* Left Column (6 cols): Client, PO & Sample Details */}
        <div className="lg:col-span-6 rounded-xl border border-line bg-surface p-5 space-y-4">
          <div className="pb-2.5 border-b border-line flex items-center justify-between">
            <h2 className="text-base font-semibold text-ink">Client, PO &amp; Sample Details</h2>
            <span className="font-mono text-xs text-ink-muted tabular-nums">
              {new Date().toLocaleDateString("en-IN", {
                day: "2-digit",
                month: "short",
                year: "numeric",
              })}
            </span>
          </div>

          <div className="space-y-1.5">
            <label className={labelCls}>Client Organization *</label>
            <select
              value={customerId}
              onChange={(e) => setCustomerId(e.target.value)}
              className={inputCls}
              required
            >
              <option value="">-- Select Customer Account --</option>
              {customers.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name} ({c.customer_code}){c.gstin ? ` — GSTIN: ${c.gstin}` : ""}
                </option>
              ))}
            </select>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
            <div className="space-y-1.5">
              <label className={labelCls}>Client PO / Ref No.</label>
              <input
                type="text"
                value={customerRefNumber}
                onChange={(e) => setCustomerRefNumber(e.target.value)}
                placeholder="Challan / PO Ref No"
                className={`${inputCls} font-mono text-xs`}
              />
            </div>
            <div className="space-y-1.5">
              <label className={labelCls}>Ref Date</label>
              <input
                type="date"
                value={customerRefDate}
                onChange={(e) => setCustomerRefDate(e.target.value)}
                className={inputCls}
              />
            </div>
          </div>

          {/* Item Line Switcher (supports multi-material consignments cleanly) */}
          {items.length > 1 && (
            <div className="flex flex-wrap items-center gap-1.5 pt-1">
              {items.map((it, idx) => (
                <button
                  key={it.item_index}
                  type="button"
                  onClick={() => setActiveItemIdx(idx)}
                  className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md text-xs font-medium border transition-colors ${
                    idx === activeItemIdx
                      ? "border-primary bg-status-info-tint text-primary"
                      : "border-line bg-surface-subtle text-ink-muted hover:text-ink"
                  }`}
                >
                  <span>Item #{it.item_index}</span>
                  <span
                    role="button"
                    tabIndex={0}
                    onClick={(ev) => {
                      ev.stopPropagation();
                      removeItemRow(idx);
                    }}
                    className="hover:text-status-error"
                  >
                    <X className="w-3 h-3" />
                  </span>
                </button>
              ))}
            </div>
          )}

          <div className="space-y-1.5">
            <div className="flex items-center justify-between">
              <label className={labelCls}>
                Sample Name &amp; Grade *{" "}
                {items.length > 1 ? `(Item #${currentItem.item_index})` : ""}
              </label>
              <button
                type="button"
                onClick={addItemRow}
                className="text-xs font-medium text-primary hover:text-primary-700"
              >
                + Add Item Line
              </button>
            </div>
            <input
              type="text"
              value={currentItem.sample_name}
              onChange={(e) => {
                const val = e.target.value;
                setItems((prev) =>
                  prev.map((it, i) => (i === activeItemIdx ? { ...it, sample_name: val } : it))
                );
              }}
              placeholder="e.g. M25 Concrete Cube (150 × 150 × 150 mm)"
              className={inputCls}
              required
            />
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
            <div className="space-y-1.5">
              <label className={labelCls}>Grade / Specification</label>
              <input
                type="text"
                value={currentItem.grade_or_specification}
                onChange={(e) => {
                  const val = e.target.value;
                  setItems((prev) =>
                    prev.map((it, i) =>
                      i === activeItemIdx ? { ...it, grade_or_specification: val } : it
                    )
                  );
                }}
                placeholder="e.g. M25, Fe 500D"
                className={inputCls}
              />
            </div>
            <div className="space-y-1.5">
              <label className={labelCls}>Batch / Lot / Casting ID</label>
              <input
                type="text"
                value={currentItem.batch_number}
                onChange={(e) => {
                  const val = e.target.value;
                  setItems((prev) =>
                    prev.map((it, i) => (i === activeItemIdx ? { ...it, batch_number: val } : it))
                  );
                }}
                placeholder="Batch # or ID"
                className={`${inputCls} font-mono text-xs`}
              />
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
            <div className="space-y-1.5">
              <label className={labelCls}>Sample Condition on Receipt</label>
              <select
                value={sampleCondition}
                onChange={(e) => setSampleCondition(e.target.value)}
                className={inputCls}
              >
                <option value="Good">Sealed &amp; Intact</option>
                <option value="Damaged">Damaged / Disturbed Container</option>
                <option value="Leaking">Leaking / Moisture Loss</option>
                <option value="Improper Packaging">Improper Packaging</option>
                <option value="Other">Other (Specify in Remarks)</option>
              </select>
            </div>
            <div className="space-y-1.5">
              <label className={labelCls}>Delivery Mode *</label>
              <select
                value={deliveryMode}
                onChange={(e) => setDeliveryMode(e.target.value)}
                className={inputCls}
              >
                {deliveryModes.map((dm) => (
                  <option key={dm.code} value={dm.code}>
                    {dm.display_name}
                  </option>
                ))}
              </select>
            </div>
          </div>

          {selectedDeliveryObj?.requires_courier_details && (
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
              <div className="space-y-1.5">
                <label className={labelCls}>Courier / Logistics Partner *</label>
                <input
                  type="text"
                  value={courierName}
                  onChange={(e) => setCourierName(e.target.value)}
                  placeholder="e.g. Blue Dart, DTDC"
                  className={inputCls}
                  required
                />
              </div>
              <div className="space-y-1.5">
                <label className={labelCls}>Tracking / Consignment No *</label>
                <input
                  type="text"
                  value={trackingNumber}
                  onChange={(e) => setTrackingNumber(e.target.value)}
                  placeholder="AWB / Waybill No"
                  className={`${inputCls} font-mono text-xs`}
                  required
                />
              </div>
            </div>
          )}

          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3.5">
            <div className="space-y-1.5">
              <label className={labelCls}>Temperature (°C)</label>
              <input
                type="number"
                step="0.1"
                value={temperatureCelsius}
                onChange={(e) => setTemperatureCelsius(e.target.value)}
                placeholder="24.5"
                className={`${inputCls} tabular-nums`}
              />
            </div>
            <div className="space-y-1.5">
              <label className={labelCls}>Sampling Date</label>
              <input
                type="date"
                value={currentItem.sampling_date}
                onChange={(e) => {
                  const val = e.target.value;
                  setItems((prev) =>
                    prev.map((it, i) => (i === activeItemIdx ? { ...it, sampling_date: val } : it))
                  );
                }}
                className={inputCls}
              />
            </div>
            <div className="space-y-1.5">
              <label className={labelCls}>Vehicle / Ref</label>
              <input
                type="text"
                value={carrierVehicleNo}
                onChange={(e) => setCarrierVehicleNo(e.target.value)}
                placeholder="MH-12-AB-1234"
                className={inputCls}
              />
            </div>
          </div>

          <div className="flex items-center gap-2">
            <input
              type="checkbox"
              id="sealIntact"
              checked={sealIntact}
              onChange={(e) => setSealIntact(e.target.checked)}
              className="w-4 h-4 rounded border-line-strong text-primary focus:ring-primary/20"
            />
            <label htmlFor="sealIntact" className="text-xs font-medium text-ink cursor-pointer">
              Security Seal Intact on Receipt
            </label>
          </div>

          <div className="space-y-1.5">
            <label className={labelCls}>Custody &amp; Curing Remarks</label>
            <textarea
              rows={3}
              value={specialInstructions}
              onChange={(e) => setSpecialInstructions(e.target.value)}
              placeholder="Cubes cast date, curing notes, or client instructions..."
              className="w-full p-3 rounded-lg border border-line-strong bg-surface text-[13px] text-ink placeholder:text-ink-subtle focus:outline-none focus:border-primary focus:ring-1 focus:ring-primary"
            />
          </div>
        </div>

        {/* Right Column (6 cols): Test Picker + Specimens + Photo Upload */}
        <div className="lg:col-span-6 space-y-4">
          {/* Live Searchable Test Picker Card */}
          <div className="rounded-xl border border-line bg-surface p-5 space-y-3.5">
            <div className="flex items-center justify-between gap-2">
              <h2 className="text-base font-semibold text-ink">Test Picker</h2>
              <span className="font-mono text-xs text-primary tabular-nums">
                {selectedIdsOnCurrent.size} selected
                {selectedTotalPrice > 0
                  ? ` • ₹${selectedTotalPrice.toLocaleString("en-IN", {
                      minimumFractionDigits: 2,
                    })}`
                  : ""}
              </span>
            </div>

            <div className="relative">
              <Search className="w-4 h-4 text-ink-subtle absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
              <input
                type="search"
                value={testSearchQuery}
                onChange={(e) => setTestSearchQuery(e.target.value)}
                placeholder="Search IS / ASTM tests, codes, or formula codes..."
                className="w-full h-9 pl-9 pr-3 rounded-lg border border-line-strong bg-surface text-[13px] text-ink placeholder:text-ink-subtle focus:outline-none focus:border-primary focus:ring-1 focus:ring-primary"
              />
            </div>

            <div className="max-h-[300px] overflow-y-auto space-y-2 pr-0.5">
              {isLoadingTests && enabledTests.length === 0 ? (
                <div className="py-6 text-center text-xs text-ink-subtle">
                  Syncing lab catalogue...
                </div>
              ) : filteredTests.length === 0 ? (
                <div className="py-6 text-center text-xs text-ink-subtle">
                  No enabled tests match &quot;{testSearchQuery}&quot;.
                </div>
              ) : (
                filteredTests.map((t) => {
                  const isSel = selectedIdsOnCurrent.has(t.id);
                  return (
                    <button
                      key={t.id}
                      type="button"
                      onClick={() => toggleTestOnActiveItem(t)}
                      className={`w-full p-2.5 rounded-lg border flex items-center justify-between gap-3 text-left transition-colors ${
                        isSel
                          ? "border-primary bg-status-info-tint/60"
                          : "border-line bg-surface hover:bg-surface-muted/50"
                      }`}
                    >
                      <div className="min-w-0 space-y-1">
                        <div className="text-[13px] font-medium text-ink truncate">
                          {t.test_name}
                        </div>
                        <div className="flex flex-wrap items-center gap-1.5">
                          <span
                            className={`px-1.5 py-0.5 rounded font-mono text-[11px] border ${
                              isSel
                                ? "bg-surface border-primary/20 text-primary"
                                : "bg-surface-muted border-line text-ink-muted"
                            }`}
                          >
                            {t.formula_code || t.test_code || "TEST"}
                          </span>
                          {t.standard_price !== undefined && Number(t.standard_price) > 0 && (
                            <span className="text-xs text-ink-muted tabular-nums">
                              ₹
                              {Number(t.standard_price).toLocaleString("en-IN", {
                                minimumFractionDigits: 2,
                              })}
                            </span>
                          )}
                          {t.standard_code && (
                            <span className="text-[11px] text-ink-subtle">{t.standard_code}</span>
                          )}
                        </div>
                      </div>
                      {isSel ? (
                        <CheckCircle2 className="w-4 h-4 text-primary shrink-0" />
                      ) : (
                        <Plus className="w-4 h-4 text-ink-subtle shrink-0" />
                      )}
                    </button>
                  );
                })
              )}
            </div>
          </div>

          {/* Specimens Card */}
          <div className="rounded-xl border border-line bg-surface p-5 space-y-3">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-semibold text-ink tabular-nums">
                Specimens ({currentItem.samples.length})
              </h2>
              <button
                type="button"
                onClick={() => addSubSample(activeItemIdx)}
                className="h-8 px-2.5 rounded-lg border border-line-strong bg-surface hover:bg-surface-muted/60 text-xs font-medium text-ink transition-colors"
              >
                + Add Specimen
              </button>
            </div>

            <div className="flex flex-wrap gap-2">
              {currentItem.samples.map((s) => (
                <div
                  key={s.sample_sub_index}
                  className="px-3 py-1.5 rounded-lg border border-line-strong bg-surface-muted/60 flex items-center gap-2 text-xs"
                >
                  <span className="font-mono font-medium text-primary">#{s.sample_sub_index}</span>
                  <span className="font-medium text-ink">
                    {currentItem.grade_or_specification || currentItem.sample_name || "Specimen"}
                    {s.tests.length > 0 ? ` • ${s.tests.length} test(s)` : ""}
                  </span>
                </div>
              ))}
            </div>
          </div>

          {/* Compact Photo Upload Card */}
          <div className="rounded-xl border border-line bg-surface p-4 space-y-3">
            <div className="flex items-center justify-between gap-4">
              <div className="flex items-center gap-3 min-w-0">
                <div className="w-10 h-10 rounded-lg border border-dashed border-line-strong bg-surface-muted flex items-center justify-center shrink-0">
                  <Camera className="w-4 h-4 text-ink" />
                </div>
                <div className="min-w-0">
                  <div className="text-[13px] font-medium text-ink truncate">
                    Specimen &amp; Seal Photo
                  </div>
                  <div className="text-xs text-ink-muted tabular-nums">
                    {capturedPhotos.length > 0
                      ? `${capturedPhotos.length} photo(s) attached`
                      : "Attach receipt or sample seal photos"}
                  </div>
                </div>
              </div>
              <input
                ref={cameraInputRef}
                type="file"
                accept="image/*"
                capture="environment"
                multiple
                onChange={handlePhotoCapture}
                className="hidden"
              />
              <button
                type="button"
                onClick={() => cameraInputRef.current?.click()}
                className="h-8 px-3 rounded-lg border border-line-strong bg-surface hover:bg-surface-muted/60 text-xs font-medium text-ink whitespace-nowrap shrink-0 transition-colors"
              >
                Upload Photo
              </button>
            </div>

            {capturedPhotos.length > 0 && (
              <div className="grid grid-cols-3 sm:grid-cols-4 gap-2 pt-2 border-t border-line">
                {capturedPhotos.map((p, pIdx) => (
                  <div
                    key={pIdx}
                    className="relative rounded-lg overflow-hidden border border-line bg-canvas"
                  >
                    <img src={p.previewUrl} alt={p.name} className="w-full h-16 object-cover" />
                    <button
                      type="button"
                      onClick={() => setCapturedPhotos((prev) => prev.filter((_, i) => i !== pIdx))}
                      className="absolute top-1 right-1 bg-status-error text-white rounded-md p-0.5 hover:opacity-90"
                    >
                      <Trash2 className="w-3 h-3" />
                    </button>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      </div>
    </form>
  );
}
