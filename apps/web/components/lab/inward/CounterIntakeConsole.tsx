"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import {
  AlertCircle,
  ArrowLeft,
  Barcode,
  Camera,
  CheckCircle2,
  FileCheck,
  Package,
  Plus,
  RefreshCw,
  Save,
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
}

interface SearchableTestPickerProps {
  tests: MasterTestOption[];
  isLoading?: boolean;
  onAutoSync?: () => void;
  onSelectTest: (test: MasterTestOption) => void;
}

function SearchableTestPicker({
  tests,
  isLoading,
  onAutoSync,
  onSelectTest,
}: SearchableTestPickerProps) {
  const [isOpen, setIsOpen] = useState(false);
  const [searchQuery, setSearchQuery] = useState("");
  const dropdownRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    function handleClickOutside(event: MouseEvent) {
      if (dropdownRef.current && !dropdownRef.current.contains(event.target as Node)) {
        setIsOpen(false);
      }
    }
    if (isOpen) {
      document.addEventListener("mousedown", handleClickOutside);
    }
    return () => document.removeEventListener("mousedown", handleClickOutside);
  }, [isOpen]);

  const handleToggle = () => {
    if (!isOpen && onAutoSync) {
      onAutoSync();
    }
    setIsOpen((prev) => !prev);
  };

  const filteredTests = tests.filter((t) => {
    const q = searchQuery.toLowerCase().trim();
    if (!q) return true;
    return (
      (t.test_name && t.test_name.toLowerCase().includes(q)) ||
      (t.test_code && t.test_code.toLowerCase().includes(q)) ||
      (t.standard_code && t.standard_code.toLowerCase().includes(q)) ||
      (t.section_name && t.section_name.toLowerCase().includes(q))
    );
  });

  return (
    <div className="relative" ref={dropdownRef}>
      <label className="block text-xs font-semibold text-slate-700 uppercase mb-1">
        Assign Requested Test
      </label>

      <button
        type="button"
        onClick={handleToggle}
        className={`w-full px-3 py-2.5 border rounded-xl text-sm min-h-[44px] flex items-center justify-between transition-all bg-white text-left ${
          isOpen
            ? "border-blue-500 ring-2 ring-blue-500/20 shadow-sm"
            : "border-slate-300 hover:border-slate-400"
        }`}
      >
        <span className="text-slate-500 truncate text-xs sm:text-sm">
          -- Add Test from Catalogue --
        </span>
        <div className="flex items-center gap-1.5 text-slate-400 shrink-0">
          <Search className="w-4 h-4" />
          <Plus className="w-4 h-4" />
        </div>
      </button>

      {isOpen && (
        <div className="absolute left-0 right-0 top-full mt-1.5 bg-white border border-slate-200 rounded-xl shadow-2xl z-50 p-3 space-y-2 max-w-lg min-w-[300px]">
          <div className="relative">
            <Search className="w-4 h-4 absolute left-3 top-2.5 text-slate-400" />
            <input
              type="text"
              autoFocus
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Search by test name, code, or standard..."
              className="w-full pl-9 pr-12 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500"
            />
            {searchQuery && (
              <button
                type="button"
                onClick={() => setSearchQuery("")}
                className="absolute right-2.5 top-2 text-slate-400 hover:text-slate-600 text-xs px-1.5 py-0.5 rounded"
              >
                Clear
              </button>
            )}
          </div>

          <div className="flex items-center justify-between px-1 text-[11px] text-slate-400">
            <span>
              {filteredTests.length} test{filteredTests.length === 1 ? "" : "s"} available
            </span>
            {isLoading ? (
              <span className="text-blue-600 font-medium animate-pulse flex items-center gap-1">
                <span className="w-1.5 h-1.5 rounded-full bg-blue-600 animate-ping" />
                Auto-syncing...
              </span>
            ) : (
              <span className="text-emerald-600 font-medium">Live Linked to Lab Catalogue</span>
            )}
          </div>

          <div className="max-h-56 overflow-y-auto space-y-1 divide-y divide-slate-100">
            {filteredTests.length === 0 ? (
              <div className="p-4 text-center text-xs text-slate-400">
                No enabled tests match &quot;{searchQuery}&quot;
              </div>
            ) : (
              filteredTests.map((t) => (
                <button
                  key={t.id}
                  type="button"
                  onClick={() => {
                    onSelectTest(t);
                    setSearchQuery("");
                    setIsOpen(false);
                  }}
                  className="w-full text-left p-2 hover:bg-blue-50 rounded-lg transition-colors flex items-start justify-between gap-2 group"
                >
                  <div className="space-y-0.5 min-w-0">
                    <div className="text-xs font-semibold text-slate-900 group-hover:text-blue-700 truncate">
                      {t.test_name}
                    </div>
                    <div className="flex flex-wrap items-center gap-1.5">
                      {t.test_code && (
                        <span className="font-mono text-[10px] bg-blue-50 text-blue-700 px-1.5 py-0.5 rounded border border-blue-200 font-medium">
                          {t.test_code}
                        </span>
                      )}
                      {t.standard_code && (
                        <span className="text-[10px] bg-emerald-50 text-emerald-700 px-1.5 py-0.5 rounded border border-emerald-200 font-medium">
                          {t.standard_code}
                        </span>
                      )}
                      {t.section_name && (
                        <span className="text-[10px] text-slate-500">{t.section_name}</span>
                      )}
                    </div>
                  </div>
                  <Plus className="w-4 h-4 text-slate-400 group-hover:text-blue-600 shrink-0 mt-0.5" />
                </button>
              ))
            )}
          </div>
        </div>
      )}
    </div>
  );
}

const LOCAL_STORAGE_DRAFT_KEY = "lims_inward_counter_draft";

export function CounterIntakeConsole() {
  const { success: toastSuccess, error: toastError, info: toastInfo } = useToast();

  const [customers, setCustomers] = useState<
    Array<{ id: string; name: string; customer_code: string }>
  >([]);
  const [deliveryModes, setDeliveryModes] = useState<
    Array<{ code: string; display_name: string; requires_courier_details: boolean }>
  >([]);
  const [enabledTests, setEnabledTests] = useState<MasterTestOption[]>([]);
  const [isLoadingTests, setIsLoadingTests] = useState(false);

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

  // Sync enabled tests from lab catalogue
  const syncMasterTests = async (showToast = false) => {
    try {
      setIsLoadingTests(true);
      let rawList: any[] = [];
      try {
        // Primary: fetch laboratory enabled tests catalogue (tests active for this tenant)
        const res: any = await api.get("/api/v1/lab/catalogue/tests?page_size=100&is_enabled=true");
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

  // Load Metadata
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

    // Check for saved local draft
    const saved = localStorage.getItem(LOCAL_STORAGE_DRAFT_KEY);
    if (saved) {
      try {
        const parsed = JSON.parse(saved);
        if (parsed.items && parsed.items.length > 0) {
          setIsDraftRestored(true);
        }
      } catch {}
    }

    // Auto-sync master tests dynamically whenever window/tab regains focus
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

  // Autosave Draft every 10 seconds if fields are entered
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
    toastSuccess(`${newPhotos.length} photo(s) captured from device camera.`);
  };

  const addItemRow = () => {
    setItems((prev) => [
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
    ]);
  };

  const removeItemRow = (idx: number) => {
    if (items.length <= 1) return;
    setItems((prev) =>
      prev.filter((_, i) => i !== idx).map((it, i) => ({ ...it, item_index: i + 1 }))
    );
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

      // Upload captured photos if any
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

      // Redirect to inward detail
      window.location.href = `/lab/inward/${res.id}`;
    } catch (err: any) {
      toastError(err.message || "Failed to register material inward consignment.");
    } finally {
      setIsSubmitting(false);
    }
  };

  const selectedDeliveryObj = deliveryModes.find((dm) => dm.code === deliveryMode);

  return (
    <form onSubmit={handleSubmit} className="space-y-6 pb-24 max-w-5xl mx-auto">
      {/* Draft Notification Banner */}
      {isDraftRestored && (
        <div className="bg-amber-50 border border-amber-300 rounded-xl p-4 flex items-center justify-between shadow-sm">
          <div className="flex items-center space-x-3">
            <AlertCircle className="w-5 h-5 text-amber-600 flex-shrink-0" />
            <p className="text-sm text-amber-800">
              An unsubmitted counter intake draft was found in local storage.
            </p>
          </div>
          <div className="flex items-center space-x-2">
            <button
              type="button"
              onClick={restoreDraft}
              className="px-3 py-1.5 bg-amber-600 text-white text-xs font-semibold rounded-lg hover:bg-amber-700 min-h-[44px] min-w-[44px]"
            >
              Restore Draft
            </button>
            <button
              type="button"
              onClick={clearDraft}
              className="px-3 py-1.5 bg-white text-slate-700 border border-slate-300 text-xs font-semibold rounded-lg hover:bg-slate-100 min-h-[44px] min-w-[44px]"
            >
              Discard
            </button>
          </div>
        </div>
      )}

      {/* Header Card */}
      <div className="bg-white border border-slate-200 rounded-2xl p-6 shadow-sm">
        <div className="flex flex-col md:flex-row md:items-center justify-between gap-4 pb-4 border-b border-slate-100">
          <div className="flex items-start gap-3">
            <Link
              href="/lab/test-requests"
              className="mt-0.5 inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold rounded-lg border border-slate-300 bg-white hover:bg-slate-50 text-slate-700 transition-colors shrink-0"
              title="Back to Test Requests & Dispatch Console"
            >
              <ArrowLeft className="w-4 h-4" />
              <span>Back</span>
            </Link>
            <div>
              <h1 className="text-xl font-bold text-slate-900 flex items-center gap-2">
                <Package className="w-6 h-6 text-blue-600" />
                Physical Material Inward Counter Intake
              </h1>
              <p className="text-xs text-slate-500 mt-1">
                Multi-line sample intake console optimized for high-volume receipt desk and counter
                tablets.
              </p>
            </div>
          </div>
          {lastSavedTime && (
            <div className="flex items-center space-x-1.5 text-xs text-emerald-600 bg-emerald-50 px-3 py-1.5 rounded-full border border-emerald-200 self-start md:self-auto">
              <CheckCircle2 className="w-3.5 h-3.5" />
              <span>Autosaved at {lastSavedTime}</span>
            </div>
          )}
        </div>

        {/* Dimension 1: Customer & Delivery Details */}
        <div className="grid grid-cols-1 md:grid-cols-3 gap-4 mt-6">
          <div className="md:col-span-2">
            <label className="block text-xs font-semibold text-slate-700 uppercase mb-1">
              Customer Account *
            </label>
            <select
              value={customerId}
              onChange={(e) => setCustomerId(e.target.value)}
              className="w-full px-3 py-2.5 bg-white border border-slate-300 rounded-xl text-sm font-medium focus:outline-none focus:ring-2 focus:ring-blue-500 min-h-[44px]"
              required
            >
              <option value="">-- Select Customer Account --</option>
              {customers.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name} ({c.customer_code})
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="block text-xs font-semibold text-slate-700 uppercase mb-1">
              Delivery Mode *
            </label>
            <select
              value={deliveryMode}
              onChange={(e) => setDeliveryMode(e.target.value)}
              className="w-full px-3 py-2.5 bg-white border border-slate-300 rounded-xl text-sm font-medium focus:outline-none focus:ring-2 focus:ring-blue-500 min-h-[44px]"
            >
              {deliveryModes.map((dm) => (
                <option key={dm.code} value={dm.code}>
                  {dm.display_name}
                </option>
              ))}
            </select>
          </div>

          {selectedDeliveryObj?.requires_courier_details && (
            <>
              <div>
                <label className="block text-xs font-semibold text-slate-700 uppercase mb-1">
                  Courier / Logistics Partner *
                </label>
                <input
                  type="text"
                  value={courierName}
                  onChange={(e) => setCourierName(e.target.value)}
                  placeholder="e.g. Blue Dart, DTDC, V-Trans"
                  className="w-full px-3 py-2.5 border border-slate-300 rounded-xl text-sm min-h-[44px]"
                  required
                />
              </div>
              <div>
                <label className="block text-xs font-semibold text-slate-700 uppercase mb-1">
                  Tracking / Consignment No *
                </label>
                <input
                  type="text"
                  value={trackingNumber}
                  onChange={(e) => setTrackingNumber(e.target.value)}
                  placeholder="AWB / Waybill Number"
                  className="w-full px-3 py-2.5 border border-slate-300 rounded-xl text-sm font-mono min-h-[44px]"
                  required
                />
              </div>
            </>
          )}

          <div>
            <label className="block text-xs font-semibold text-slate-700 uppercase mb-1">
              Vehicle / Delivery Person No
            </label>
            <input
              type="text"
              value={carrierVehicleNo}
              onChange={(e) => setCarrierVehicleNo(e.target.value)}
              placeholder="e.g. KA-01-AB-1234"
              className="w-full px-3 py-2.5 border border-slate-300 rounded-xl text-sm min-h-[44px]"
            />
          </div>

          <div>
            <label className="block text-xs font-semibold text-slate-700 uppercase mb-1">
              Customer Reference No
            </label>
            <input
              type="text"
              value={customerRefNumber}
              onChange={(e) => setCustomerRefNumber(e.target.value)}
              placeholder="Challan / Letter Ref No"
              className="w-full px-3 py-2.5 border border-slate-300 rounded-xl text-sm min-h-[44px]"
            />
          </div>

          <div>
            <label className="block text-xs font-semibold text-slate-700 uppercase mb-1">
              Customer Ref Date
            </label>
            <input
              type="date"
              value={customerRefDate}
              onChange={(e) => setCustomerRefDate(e.target.value)}
              className="w-full px-3 py-2.5 border border-slate-300 rounded-xl text-sm min-h-[44px]"
            />
          </div>
        </div>

        {/* Receipt Health & Preservation Parameters */}
        <div className="grid grid-cols-1 md:grid-cols-3 gap-4 mt-4 pt-4 border-t border-slate-100">
          <div>
            <label className="block text-xs font-semibold text-slate-700 uppercase mb-1">
              Condition on Receipt
            </label>
            <select
              value={sampleCondition}
              onChange={(e) => setSampleCondition(e.target.value)}
              className="w-full px-3 py-2.5 border border-slate-300 rounded-xl text-sm min-h-[44px]"
            >
              <option value="Good">Intact / Good Condition</option>
              <option value="Damaged">Damaged / Disturbed Container</option>
              <option value="Leaking">Leaking / Moisture Loss</option>
              <option value="Improper Packaging">Improper Packaging</option>
              <option value="Other">Other (Specify in Instructions)</option>
            </select>
          </div>

          <div>
            <label className="block text-xs font-semibold text-slate-700 uppercase mb-1">
              Temperature (°C)
            </label>
            <input
              type="number"
              step="0.1"
              value={temperatureCelsius}
              onChange={(e) => setTemperatureCelsius(e.target.value)}
              placeholder="e.g. 24.5"
              className="w-full px-3 py-2.5 border border-slate-300 rounded-xl text-sm min-h-[44px]"
            />
          </div>

          <div className="flex items-center space-x-3 pt-5">
            <input
              type="checkbox"
              id="sealIntact"
              checked={sealIntact}
              onChange={(e) => setSealIntact(e.target.checked)}
              className="w-5 h-5 text-blue-600 rounded border-slate-300 focus:ring-blue-500"
            />
            <label
              htmlFor="sealIntact"
              className="text-sm font-semibold text-slate-800 cursor-pointer"
            >
              Security Seal Intact
            </label>
          </div>

          <div className="md:col-span-3">
            <label className="block text-xs font-semibold text-slate-700 uppercase mb-1">
              Counter Special Instructions / Site Notes
            </label>
            <textarea
              rows={2}
              value={specialInstructions}
              onChange={(e) => setSpecialInstructions(e.target.value)}
              placeholder="Instructions from client letter (e.g. Test cubes at 7 days and 28 days)"
              className="w-full px-3 py-2 border border-slate-300 rounded-xl text-sm"
            />
          </div>
        </div>
      </div>

      {/* Dimension 2: Multi-Line Consignment Items & Specimens */}
      <div className="space-y-4">
        <div className="flex items-center justify-between">
          <h2 className="text-base font-bold text-slate-900 flex items-center gap-2">
            <Barcode className="w-5 h-5 text-indigo-600" />
            Consignment Line Items & Physical Specimens ({items.length} Lines)
          </h2>
          <button
            type="button"
            onClick={addItemRow}
            className="flex items-center space-x-1.5 px-4 py-2 bg-indigo-50 text-indigo-700 text-xs font-bold rounded-xl hover:bg-indigo-100 border border-indigo-200 min-h-[44px]"
          >
            <Plus className="w-4 h-4" />
            <span>Add Consignment Item</span>
          </button>
        </div>

        {items.map((item, itemIdx) => (
          <div
            key={item.item_index}
            className="bg-white border border-slate-200 rounded-2xl p-5 shadow-sm space-y-4 relative"
          >
            <div className="flex items-center justify-between pb-3 border-b border-slate-100">
              <span className="text-xs font-bold uppercase tracking-wider text-slate-500">
                Item Line #{item.item_index}
              </span>
              {items.length > 1 && (
                <button
                  type="button"
                  onClick={() => removeItemRow(itemIdx)}
                  className="text-red-500 hover:text-red-700 p-2 min-h-[44px] min-w-[44px]"
                  title="Remove Item"
                >
                  <Trash2 className="w-4 h-4" />
                </button>
              )}
            </div>

            <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
              <div className="md:col-span-2">
                <label className="block text-xs font-semibold text-slate-700 uppercase mb-1">
                  Sample Description / Material Name *
                </label>
                <input
                  type="text"
                  value={item.sample_name}
                  onChange={(e) => {
                    const val = e.target.value;
                    setItems((prev) =>
                      prev.map((it, i) => (i === itemIdx ? { ...it, sample_name: val } : it))
                    );
                  }}
                  placeholder="e.g. Concrete Cubes 150mm, Soil Sample Core"
                  className="w-full px-3 py-2.5 border border-slate-300 rounded-xl text-sm min-h-[44px]"
                  required
                />
              </div>

              <div>
                <label className="block text-xs font-semibold text-slate-700 uppercase mb-1">
                  Grade / Specification
                </label>
                <input
                  type="text"
                  value={item.grade_or_specification}
                  onChange={(e) => {
                    const val = e.target.value;
                    setItems((prev) =>
                      prev.map((it, i) =>
                        i === itemIdx ? { ...it, grade_or_specification: val } : it
                      )
                    );
                  }}
                  placeholder="e.g. M25, Fe 500D"
                  className="w-full px-3 py-2.5 border border-slate-300 rounded-xl text-sm min-h-[44px]"
                />
              </div>

              <div>
                <label className="block text-xs font-semibold text-slate-700 uppercase mb-1">
                  Batch / Lot / Identification
                </label>
                <input
                  type="text"
                  value={item.batch_number}
                  onChange={(e) => {
                    const val = e.target.value;
                    setItems((prev) =>
                      prev.map((it, i) => (i === itemIdx ? { ...it, batch_number: val } : it))
                    );
                  }}
                  placeholder="Batch # or Casting ID"
                  className="w-full px-3 py-2.5 border border-slate-300 rounded-xl text-sm font-mono min-h-[44px]"
                />
              </div>

              <div>
                <label className="block text-xs font-semibold text-slate-700 uppercase mb-1">
                  Sampling Location / Source
                </label>
                <input
                  type="text"
                  value={item.sampling_location}
                  onChange={(e) => {
                    const val = e.target.value;
                    setItems((prev) =>
                      prev.map((it, i) => (i === itemIdx ? { ...it, sampling_location: val } : it))
                    );
                  }}
                  placeholder="e.g. Pier 14, RMC Plant 2"
                  className="w-full px-3 py-2.5 border border-slate-300 rounded-xl text-sm min-h-[44px]"
                />
              </div>

              <div>
                <label className="block text-xs font-semibold text-slate-700 uppercase mb-1">
                  Sampling / Casting Date
                </label>
                <input
                  type="date"
                  value={item.sampling_date}
                  onChange={(e) => {
                    const val = e.target.value;
                    setItems((prev) =>
                      prev.map((it, i) => (i === itemIdx ? { ...it, sampling_date: val } : it))
                    );
                  }}
                  className="w-full px-3 py-2.5 border border-slate-300 rounded-xl text-sm min-h-[44px]"
                />
              </div>

              <div>
                <label className="block text-xs font-semibold text-slate-700 uppercase mb-1">
                  Quantity / Specimens Count
                </label>
                <div className="flex items-center space-x-2">
                  <input
                    type="number"
                    min="1"
                    value={item.quantity}
                    onChange={(e) => {
                      const val = parseInt(e.target.value) || 1;
                      setItems((prev) =>
                        prev.map((it, i) => (i === itemIdx ? { ...it, quantity: val } : it))
                      );
                    }}
                    className="w-full px-3 py-2.5 border border-slate-300 rounded-xl text-sm min-h-[44px]"
                  />
                  <button
                    type="button"
                    onClick={() => addSubSample(itemIdx)}
                    className="px-3 py-2.5 bg-slate-100 hover:bg-slate-200 text-slate-700 text-xs font-semibold rounded-xl whitespace-nowrap min-h-[44px]"
                  >
                    + Container
                  </button>
                </div>
              </div>

              <div>
                <SearchableTestPicker
                  tests={enabledTests}
                  isLoading={isLoadingTests}
                  onAutoSync={() => syncMasterTests(false)}
                  onSelectTest={(selected) => {
                    setItems((prev) =>
                      prev.map((it, i) => {
                        if (i !== itemIdx) return it;
                        return {
                          ...it,
                          samples: it.samples.map((s) => {
                            if (
                              s.tests.some(
                                (t) =>
                                  t.lab_test_id === selected.id ||
                                  (selected.test_name && t.test_name === selected.test_name)
                              )
                            )
                              return s;
                            return {
                              ...s,
                              tests: [
                                ...s.tests,
                                { lab_test_id: selected.id, test_name: selected.test_name },
                              ],
                            };
                          }),
                        };
                      })
                    );
                  }}
                />

                {/* Display item-level assigned tests with quick removal */}
                {Array.from(
                  new Map(
                    item.samples.flatMap((s) => s.tests).map((t) => [t.lab_test_id, t])
                  ).values()
                ).length > 0 && (
                  <div className="flex flex-wrap items-center gap-1.5 mt-2">
                    <span className="text-[11px] font-semibold text-slate-500">
                      Assigned Tests:
                    </span>
                    {Array.from(
                      new Map(
                        item.samples.flatMap((s) => s.tests).map((t) => [t.lab_test_id, t])
                      ).values()
                    ).map((t) => (
                      <span
                        key={t.lab_test_id}
                        className="inline-flex items-center gap-1 bg-blue-50 text-blue-700 border border-blue-200 px-2 py-0.5 rounded-md text-xs font-medium"
                      >
                        <span>{t.test_name}</span>
                        <button
                          type="button"
                          onClick={() => {
                            setItems((prev) =>
                              prev.map((it, i) => {
                                if (i !== itemIdx) return it;
                                return {
                                  ...it,
                                  samples: it.samples.map((s) => ({
                                    ...s,
                                    tests: s.tests.filter((x) => x.lab_test_id !== t.lab_test_id),
                                  })),
                                };
                              })
                            );
                          }}
                          className="text-blue-400 hover:text-red-600 transition-colors"
                          title="Remove from all specimens"
                        >
                          <X className="w-3 h-3" />
                        </button>
                      </span>
                    ))}
                  </div>
                )}
              </div>
            </div>

            {/* Sub-sample badges and requested tests */}
            <div className="bg-slate-50 p-3 rounded-xl border border-slate-200 space-y-2">
              <span className="text-xs font-bold text-slate-600 uppercase">
                Physical Traceable Specimens ({item.samples.length})
              </span>
              <div className="flex flex-wrap gap-2">
                {item.samples.map((s) => (
                  <div
                    key={s.sample_sub_index}
                    className="bg-white border border-slate-300 px-3 py-1.5 rounded-lg text-xs font-medium text-slate-700 flex flex-wrap items-center gap-1.5 shadow-sm"
                  >
                    <span className="w-2 h-2 rounded-full bg-blue-500"></span>
                    <span>Specimen #{s.sample_sub_index}</span>
                    {s.tests.length > 0 && (
                      <div className="flex flex-wrap items-center gap-1 ml-1">
                        {s.tests.map((t) => (
                          <span
                            key={t.lab_test_id}
                            className="inline-flex items-center gap-1 text-indigo-700 bg-indigo-50 border border-indigo-200 px-1.5 py-0.5 rounded text-[10px]"
                          >
                            <span>{t.test_name || "Test"}</span>
                            <button
                              type="button"
                              onClick={() => {
                                setItems((prev) =>
                                  prev.map((it, i) => {
                                    if (i !== itemIdx) return it;
                                    return {
                                      ...it,
                                      samples: it.samples.map((sub) => {
                                        if (sub.sample_sub_index !== s.sample_sub_index) return sub;
                                        return {
                                          ...sub,
                                          tests: sub.tests.filter(
                                            (x) => x.lab_test_id !== t.lab_test_id
                                          ),
                                        };
                                      }),
                                    };
                                  })
                                );
                              }}
                              className="text-indigo-400 hover:text-red-500 transition-colors"
                              title="Remove from this specimen"
                            >
                              <X className="w-2.5 h-2.5" />
                            </button>
                          </span>
                        ))}
                      </div>
                    )}
                  </div>
                ))}
              </div>
            </div>
          </div>
        ))}
      </div>

      {/* Dimension 3: Camera Evidence & Photo Capture */}
      <div className="bg-white border border-slate-200 rounded-2xl p-6 shadow-sm">
        <div className="flex items-center justify-between pb-3 border-b border-slate-100">
          <div>
            <h3 className="text-sm font-bold text-slate-900 flex items-center gap-2">
              <Camera className="w-5 h-5 text-teal-600" />
              Counter Camera Capture & Visual Evidence
            </h3>
            <p className="text-xs text-slate-500 mt-0.5">
              Snap real-time photos of damaged samples, packing labels, or challan slips directly
              from tablet camera.
            </p>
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
            className="flex items-center space-x-1.5 px-4 py-2.5 bg-teal-600 text-white text-xs font-bold rounded-xl hover:bg-teal-700 shadow-sm min-h-[44px]"
          >
            <Camera className="w-4 h-4" />
            <span>Open Camera</span>
          </button>
        </div>

        {capturedPhotos.length > 0 ? (
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 mt-4">
            {capturedPhotos.map((p, pIdx) => (
              <div
                key={pIdx}
                className="relative group rounded-xl overflow-hidden border border-slate-200 bg-slate-50"
              >
                <img src={p.previewUrl} alt={p.name} className="w-full h-24 object-cover" />
                <button
                  type="button"
                  onClick={() => setCapturedPhotos((prev) => prev.filter((_, i) => i !== pIdx))}
                  className="absolute top-1 right-1 bg-red-600 text-white rounded-full p-1 opacity-90 hover:opacity-100 min-h-[32px] min-w-[32px] flex items-center justify-center"
                >
                  <Trash2 className="w-3.5 h-3.5" />
                </button>
                <div className="p-1 text-[10px] text-slate-600 truncate">{p.name}</div>
              </div>
            ))}
          </div>
        ) : (
          <div className="text-center py-6 text-slate-400 text-xs">
            No photos captured. Tap &quot;Open Camera&quot; to attach sample inspection photos.
          </div>
        )}
      </div>

      {/* Sticky Bottom Action Bar for Mobile / Counter Consoles */}
      <div className="fixed bottom-0 left-0 right-0 bg-white/95 backdrop-blur border-t border-slate-200 p-4 shadow-lg z-30 flex items-center justify-between max-w-5xl mx-auto px-6">
        <div className="flex items-center space-x-2">
          <span className="text-xs text-slate-600 font-medium hidden sm:inline">
            Counter Desk Console
          </span>
          {lastSavedTime && (
            <span className="text-[11px] text-emerald-600 bg-emerald-50 px-2.5 py-1 rounded-full border border-emerald-200">
              Draft saved
            </span>
          )}
        </div>

        <div className="flex items-center space-x-3">
          <button
            type="button"
            onClick={() => {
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
              toastSuccess("Counter draft explicitly saved.");
            }}
            className="flex items-center space-x-1.5 px-4 py-2.5 bg-slate-100 text-slate-700 text-xs font-semibold rounded-xl hover:bg-slate-200 min-h-[44px] min-w-[44px]"
          >
            <Save className="w-4 h-4" />
            <span>Save Draft</span>
          </button>

          <button
            type="submit"
            disabled={isSubmitting}
            className="flex items-center space-x-2 px-6 py-2.5 bg-blue-600 text-white text-sm font-bold rounded-xl hover:bg-blue-700 disabled:opacity-50 shadow-md min-h-[44px] min-w-[44px]"
          >
            {isSubmitting ? (
              <RefreshCw className="w-4 h-4 animate-spin" />
            ) : (
              <FileCheck className="w-4 h-4" />
            )}
            <span>Register Inward Consignment</span>
          </button>
        </div>
      </div>
    </form>
  );
}
