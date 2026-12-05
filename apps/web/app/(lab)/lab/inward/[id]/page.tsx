"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useParams, useRouter, useSearchParams } from "next/navigation";
import {
  ArrowLeft,
  Clock,
  FileEdit,
  Lock,
  Package,
  Pencil,
  ShieldCheck,
  Trash2,
  User,
} from "lucide-react";
import { useLabAuth } from "@/modules/auth/LabAuthProvider";
import { LabGuard } from "@/modules/auth/LabGuard";
import { DashboardShell } from "@/components/layout/DashboardShell";
import { labNavItems } from "@/modules/lab/navigation";
import { useToast } from "@/components/ui/Toast";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { api } from "@/services/api";

export default function InwardDetailPage() {
  const params = useParams();
  const router = useRouter();
  const searchParams = useSearchParams();
  const inwardId = params.id as string;

  const { user, logout } = useLabAuth();
  const { success: toastSuccess, error: toastError } = useToast();

  const [detail, setDetail] = useState<any>(null);
  const [isLoading, setIsLoading] = useState(true);

  // Direct Edit Material & Tests Modal State (when not downstream locked)
  const [isEditModalOpen, setIsEditModalOpen] = useState(false);
  const [isSubmittingEdit, setIsSubmittingEdit] = useState(false);
  const [editCustRef, setEditCustRef] = useState("");
  const [editCondition, setEditCondition] = useState("");
  const [editInstructions, setEditInstructions] = useState("");
  const [editItems, setEditItems] = useState<
    Array<{
      item_id: string;
      sample_name: string;
      material_category_id: string;
      grade_or_specification: string;
      batch_number: string;
      quantity: string;
      requested_test_ids: string[];
    }>
  >([]);
  const [materialCategories, setMaterialCategories] = useState<
    Array<{ id: string; display_name: string }>
  >([]);
  const [catalogueTests, setCatalogueTests] = useState<
    Array<{ id: string; test_name: string; test_code: string }>
  >([]);

  // Delete Modal State
  const [isDeleteModalOpen, setIsDeleteModalOpen] = useState(false);
  const [isDeleting, setIsDeleting] = useState(false);

  // Amendment Request Modal State
  const [isAmendmentModalOpen, setIsAmendmentModalOpen] = useState(false);
  const [amendmentReason, setAmendmentReason] = useState("");
  const [amendedCustRef, setAmendedCustRef] = useState("");
  const [amendedInstructions, setAmendedInstructions] = useState("");
  const [isSubmittingAmendment, setIsSubmittingAmendment] = useState(false);

  // Acceptance Decision Modal State
  const [isAcceptanceModalOpen, setIsAcceptanceModalOpen] = useState(false);
  const [decision, setDecision] = useState("ACCEPTED");
  const [acceptanceRemarks, setAcceptanceRemarks] = useState("");
  const [isSubmittingAcceptance, setIsSubmittingAcceptance] = useState(false);

  const loadDetail = async () => {
    try {
      setIsLoading(true);
      const res = await api.get(`/api/v1/lab/inward/${inwardId}/detail`);
      setDetail(res);
    } catch (err: any) {
      toastError(err.message || "Failed to load inward detail.");
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    if (inwardId) loadDetail();
  }, [inwardId]);

  const openEditModal = async (currentDetail?: any) => {
    const target = currentDetail || detail;
    if (!target) return;
    setEditCustRef(target.receiving_info?.customer_ref_number || "");
    setEditCondition(target.receiving_info?.sample_condition_on_receipt || "");
    setEditInstructions(target.receiving_info?.special_instructions || "");
    setEditItems(
      (target.items || []).map((it: any) => ({
        item_id: it.id,
        sample_name: it.sample_name || "",
        material_category_id: it.material_category_id || "",
        grade_or_specification: it.grade_or_specification || "",
        batch_number: it.batch_number || "",
        quantity: String(it.quantity ?? "1"),
        requested_test_ids: Array.from(
          new Set(
            (it.samples || []).flatMap((s: any) =>
              (s.requested_tests || []).map((rt: any) => String(rt.lab_test_id))
            )
          )
        ),
      }))
    );
    setIsEditModalOpen(true);

    try {
      const [catsRes, testsRes] = await Promise.all([
        api.get("/api/v1/lab/inward/metadata/material-categories").catch(() => []),
        api.get("/api/v1/lab/catalogue/tests?page_size=100&is_enabled=true").catch(() => ({
          items: [],
        })),
      ]);
      if (Array.isArray(catsRes)) {
        setMaterialCategories(catsRes);
      }
      const rawTests = (testsRes as any)?.items || (Array.isArray(testsRes) ? testsRes : []);
      setCatalogueTests(
        rawTests.map((t: any) => ({
          id: t.id,
          test_name: t.master_test_name || t.name || t.test_name || "Lab Test",
          test_code: t.master_test_code || t.code || t.test_code || "",
        }))
      );
    } catch {
      // Non-fatal lookup fallback
    }
  };

  useEffect(() => {
    if (
      detail &&
      searchParams.get("edit") === "1" &&
      !detail.is_downstream_locked &&
      detail.status !== "CANCELLED" &&
      detail.status !== "REJECTED"
    ) {
      void openEditModal(detail);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [detail?.id]);

  const handleSaveDirectEdit = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      setIsSubmittingEdit(true);
      await api.put(`/api/v1/lab/inward/${inwardId}`, {
        customer_ref_number: editCustRef.trim(),
        sample_condition_on_receipt: editCondition.trim(),
        special_instructions: editInstructions.trim(),
        items: editItems.map((it) => ({
          item_id: it.item_id,
          material_category_id: it.material_category_id || undefined,
          sample_name: it.sample_name.trim(),
          grade_or_specification: it.grade_or_specification.trim(),
          batch_number: it.batch_number.trim(),
          quantity: it.quantity || "1",
          requested_test_ids: it.requested_test_ids,
        })),
      });
      toastSuccess("Material inward details and requested tests updated.");
      setIsEditModalOpen(false);
      await loadDetail();
    } catch (err: any) {
      toastError(err?.message || "Failed to update inward entry.");
    } finally {
      setIsSubmittingEdit(false);
    }
  };

  const handleDeleteInward = async () => {
    try {
      setIsDeleting(true);
      await api.delete(`/api/v1/lab/inward/${inwardId}`);
      toastSuccess(`Inward entry ${detail?.inward_number || ""} deleted.`);
      router.push("/lab/inward");
    } catch (err: any) {
      toastError(err?.message || "Failed to delete inward entry.");
    } finally {
      setIsDeleting(false);
    }
  };

  const handleRequestAmendment = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!amendmentReason.trim()) {
      toastError("Please provide a formal justification for this amendment.");
      return;
    }

    try {
      setIsSubmittingAmendment(true);
      const changes: Record<string, any> = {};
      if (amendedCustRef.trim()) changes.customer_ref_number = amendedCustRef.trim();
      if (amendedInstructions.trim()) changes.special_instructions = amendedInstructions.trim();

      await api.post(`/api/v1/lab/inward/${inwardId}/amendments`, {
        reason: amendmentReason.trim(),
        changes,
      });

      toastSuccess("Controlled amendment request submitted for Quality review.");
      setIsAmendmentModalOpen(false);
      setAmendmentReason("");
      loadDetail();
    } catch (err: any) {
      toastError(err.message || "Failed to submit amendment request.");
    } finally {
      setIsSubmittingAmendment(false);
    }
  };

  const handleRecordAcceptance = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      setIsSubmittingAcceptance(true);
      await api.post(`/api/v1/lab/inward/${inwardId}/acceptance`, {
        decision,
        remarks: acceptanceRemarks.trim() || undefined,
      });

      toastSuccess(`Acceptance decision '${decision}' recorded successfully.`);
      setIsAcceptanceModalOpen(false);
      loadDetail();
    } catch (err: any) {
      toastError(err.message || "Failed to record acceptance decision.");
    } finally {
      setIsSubmittingAcceptance(false);
    }
  };

  if (isLoading) {
    return (
      <LabGuard>
        <DashboardShell
          portalType="lab"
          portalTitle="Laboratory Portal"
          navItems={labNavItems}
          userFullName={user?.fullName || "Lab Staff"}
          userEmail={user?.email || ""}
          userRole="Staff"
          onLogout={logout}
        >
          <div className="flex items-center justify-center min-h-[400px]">
            <div className="text-sm font-semibold text-slate-500 animate-pulse">
              Loading 10-Dimension Inward Consignment Detail...
            </div>
          </div>
        </DashboardShell>
      </LabGuard>
    );
  }

  if (!detail) {
    return (
      <LabGuard>
        <DashboardShell
          portalType="lab"
          portalTitle="Laboratory Portal"
          navItems={labNavItems}
          userFullName={user?.fullName || "Lab Staff"}
          userEmail={user?.email || ""}
          userRole="Staff"
          onLogout={logout}
        >
          <div className="text-center py-12">
            <h2 className="text-lg font-bold text-slate-800">Inward Consignment Not Found</h2>
            <Link
              href="/lab/inward"
              className="text-sm text-blue-600 hover:underline mt-2 inline-block"
            >
              Return to Inward Register
            </Link>
          </div>
        </DashboardShell>
      </LabGuard>
    );
  }

  return (
    <LabGuard>
      <DashboardShell
        portalType="lab"
        portalTitle="Laboratory Portal"
        navItems={labNavItems}
        userFullName={user?.fullName || "Lab Staff"}
        userEmail={user?.email || ""}
        userRole="Staff"
        onLogout={logout}
      >
        <div className="space-y-6 max-w-6xl mx-auto pb-16">
          {/* Top Bar Navigation */}
          <div className="flex items-center justify-between">
            <Link
              href="/lab/inward"
              className="flex items-center space-x-1.5 text-xs font-semibold text-slate-600 hover:text-slate-900"
            >
              <ArrowLeft className="w-4 h-4" />
              <span>Back to Inward Register</span>
            </Link>

            <div className="flex items-center space-x-3">
              {/* Acceptance Review Button */}
              {detail.status === "RECEIVED" || detail.status === "UNDER_REVIEW" ? (
                <button
                  type="button"
                  onClick={() => setIsAcceptanceModalOpen(true)}
                  className="flex items-center space-x-1.5 px-4 py-2 bg-emerald-600 text-white text-xs font-bold rounded-xl hover:bg-emerald-700 min-h-[44px]"
                >
                  <ShieldCheck className="w-4 h-4" />
                  <span>Acceptance Review</span>
                </button>
              ) : null}

              {/* Direct Edit & Delete Actions (unlocked consignments) */}
              {!detail.is_downstream_locked &&
                detail.status !== "CANCELLED" &&
                detail.status !== "REJECTED" && (
                  <>
                    <button
                      type="button"
                      onClick={() => void openEditModal()}
                      className="flex items-center space-x-1.5 px-4 py-2 bg-slate-900 text-white text-xs font-bold rounded-xl hover:bg-slate-800 min-h-[44px]"
                    >
                      <Pencil className="w-4 h-4" />
                      <span>Edit Material &amp; Tests</span>
                    </button>
                    <button
                      type="button"
                      onClick={() => setIsDeleteModalOpen(true)}
                      className="flex items-center space-x-1.5 px-4 py-2 border border-rose-200 bg-rose-50 text-rose-700 text-xs font-bold rounded-xl hover:bg-rose-100 min-h-[44px]"
                    >
                      <Trash2 className="w-4 h-4" />
                      <span>Delete Entry</span>
                    </button>
                  </>
                )}

              {/* Amendment Request Button */}
              {detail.is_downstream_locked && (
                <button
                  type="button"
                  onClick={() => setIsAmendmentModalOpen(true)}
                  className="flex items-center space-x-1.5 px-4 py-2 bg-amber-600 text-white text-xs font-bold rounded-xl hover:bg-amber-700 min-h-[44px]"
                >
                  <FileEdit className="w-4 h-4" />
                  <span>Request Amendment</span>
                </button>
              )}
            </div>
          </div>

          {/* Consignment Header Card */}
          <div className="bg-white border border-slate-200 rounded-2xl p-6 shadow-sm">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
              <div>
                <div className="flex items-center space-x-3">
                  <h1 className="text-2xl font-bold font-mono text-slate-900">
                    {detail.inward_number}
                  </h1>
                  <StatusBadge status={detail.status} />
                  {detail.is_downstream_locked ? (
                    <span className="inline-flex items-center space-x-1 px-2.5 py-1 rounded-full text-xs font-semibold bg-red-50 text-red-700 border border-red-200">
                      <Lock className="w-3 h-3" />
                      <span>Downstream Locked</span>
                    </span>
                  ) : (
                    <span className="inline-flex items-center space-x-1 px-2.5 py-1 rounded-full text-xs font-semibold bg-emerald-50 text-emerald-700 border border-emerald-200">
                      <span>Direct Editable</span>
                    </span>
                  )}
                </div>
                <p className="text-xs text-slate-500 mt-1">
                  Received on {new Date(detail.receiving_info.received_date).toLocaleString()} by{" "}
                  <span className="font-semibold text-slate-700">
                    {detail.receiving_info.received_by_name}
                  </span>
                </p>
              </div>

              <div className="flex items-center space-x-2">
                <div className="text-right">
                  <div className="text-xs text-slate-400">Total Specimens</div>
                  <div className="text-lg font-bold text-slate-800">
                    {detail.total_samples_count}
                  </div>
                </div>
              </div>
            </div>
          </div>

          {/* Dimension Grid */}
          <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
            {/* Dimension 1: Commercial Customer Account */}
            <div className="bg-white border border-slate-200 rounded-2xl p-5 shadow-sm space-y-3">
              <h2 className="text-xs font-bold uppercase tracking-wider text-slate-500 flex items-center gap-1.5 border-b pb-2">
                <User className="w-4 h-4 text-blue-600" />
                Customer Account Profile
              </h2>
              <div className="space-y-1.5 text-xs">
                <div className="text-sm font-bold text-slate-900">{detail.customer.name}</div>
                <div className="text-slate-500">
                  Code:{" "}
                  <span className="font-mono text-slate-700">{detail.customer.customer_code}</span>{" "}
                  • Type:{" "}
                  <span className="font-semibold text-slate-700">
                    {detail.customer.customer_type}
                  </span>
                </div>
                {detail.customer.masked_gstin && (
                  <div className="text-slate-600">
                    GSTIN:{" "}
                    <span className="font-mono font-semibold">{detail.customer.masked_gstin}</span>
                  </div>
                )}
                {detail.customer.masked_mobile && (
                  <div className="text-slate-600">
                    Phone: <span className="font-mono">{detail.customer.masked_mobile}</span>
                  </div>
                )}
                {detail.customer.billing_address && (
                  <div className="text-slate-500 pt-1 border-t text-[11px]">
                    {detail.customer.billing_address}, {detail.customer.city},{" "}
                    {detail.customer.state}
                  </div>
                )}
              </div>
            </div>

            {/* Dimension 2: Receiving & Health Preservations */}
            <div className="bg-white border border-slate-200 rounded-2xl p-5 shadow-sm space-y-3">
              <h2 className="text-xs font-bold uppercase tracking-wider text-slate-500 flex items-center gap-1.5 border-b pb-2">
                <Package className="w-4 h-4 text-indigo-600" />
                Receiving & Transit Conditions
              </h2>
              <div className="grid grid-cols-2 gap-3 text-xs">
                <div>
                  <span className="text-slate-400 block">Delivery Mode</span>
                  <span className="font-semibold text-slate-800">
                    {detail.receiving_info.delivery_mode}
                  </span>
                </div>
                {detail.receiving_info.tracking_number && (
                  <div>
                    <span className="text-slate-400 block">Courier / AWB</span>
                    <span className="font-mono font-semibold text-slate-800">
                      {detail.receiving_info.courier_name}: {detail.receiving_info.tracking_number}
                    </span>
                  </div>
                )}
                <div>
                  <span className="text-slate-400 block">Condition on Receipt</span>
                  <span className="font-semibold text-slate-800">
                    {detail.receiving_info.sample_condition_on_receipt || "Good"}
                  </span>
                </div>
                <div>
                  <span className="text-slate-400 block">Temperature</span>
                  <span className="font-semibold text-slate-800">
                    {detail.receiving_info.temperature_celsius
                      ? `${detail.receiving_info.temperature_celsius}°C`
                      : "Ambient"}
                  </span>
                </div>
                {detail.receiving_info.customer_ref_number && (
                  <div className="col-span-2">
                    <span className="text-slate-400 block">Customer Reference #</span>
                    <span className="font-mono font-semibold text-slate-800">
                      {detail.receiving_info.customer_ref_number}
                    </span>
                  </div>
                )}
                {detail.receiving_info.special_instructions && (
                  <div className="col-span-2 text-slate-600 bg-slate-50 p-2 rounded-lg text-[11px]">
                    <span className="font-bold text-slate-700">Special Instructions:</span>{" "}
                    {detail.receiving_info.special_instructions}
                  </div>
                )}
              </div>
            </div>
          </div>

          {/* Dimension 3: Consignment Line Items & Specimens */}
          <div className="bg-white border border-slate-200 rounded-2xl p-6 shadow-sm space-y-4">
            <h2 className="text-sm font-bold text-slate-900 flex items-center gap-2">
              <Package className="w-5 h-5 text-blue-600" />
              Consignment Items & Physical Traceable Specimens ({detail.items.length} Items)
            </h2>

            <div className="divide-y divide-slate-100">
              {detail.items.map((item: any) => (
                <div key={item.id} className="py-4 space-y-3">
                  <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                    <div>
                      <div className="text-sm font-bold text-slate-900">
                        #{item.item_index}: {item.sample_name}
                      </div>
                      <div className="text-xs text-slate-500">
                        {item.grade_or_specification
                          ? `Grade: ${item.grade_or_specification} • `
                          : ""}
                        {item.batch_number ? `Batch: ${item.batch_number} • ` : ""}
                        Quantity:{" "}
                        <span className="font-semibold text-slate-800">{item.quantity}</span>
                      </div>
                    </div>
                  </div>

                  {/* Specimen Pills */}
                  <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 gap-2">
                    {item.samples.map((s: any) => (
                      <div
                        key={s.id}
                        className="bg-slate-50 border border-slate-200 p-2.5 rounded-xl text-xs space-y-1 shadow-sm"
                      >
                        <div className="flex items-center justify-between">
                          <span className="font-mono font-bold text-blue-700">
                            {s.sample_number}
                          </span>
                          <span className="text-[10px] uppercase font-bold text-slate-500">
                            {s.operational_status}
                          </span>
                        </div>
                        {s.requested_tests && s.requested_tests.length > 0 && (
                          <div className="text-[11px] text-slate-600">
                            <span className="text-slate-400">Tests:</span>{" "}
                            {s.requested_tests
                              .map((t: any) => t.test_name || "Assigned Test")
                              .join(", ")}
                          </div>
                        )}
                      </div>
                    ))}
                  </div>
                </div>
              ))}
            </div>
          </div>

          {/* Dimension 4 & 5: Acceptance Records & Controlled Amendments */}
          <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
            {/* Acceptance Records */}
            <div className="bg-white border border-slate-200 rounded-2xl p-5 shadow-sm space-y-3">
              <h2 className="text-xs font-bold uppercase tracking-wider text-slate-500 flex items-center gap-1.5 border-b pb-2">
                <ShieldCheck className="w-4 h-4 text-emerald-600" />
                Acceptance Decisions
              </h2>
              {detail.acceptance_records && detail.acceptance_records.length > 0 ? (
                <div className="space-y-3">
                  {detail.acceptance_records.map((acc: any) => (
                    <div
                      key={acc.id}
                      className="text-xs bg-slate-50 p-3 rounded-xl border border-slate-200"
                    >
                      <div className="flex items-center justify-between font-semibold">
                        <StatusBadge status={acc.decision} />
                        <span className="text-slate-400 text-[10px]">
                          {new Date(acc.decision_date).toLocaleDateString()}
                        </span>
                      </div>
                      {acc.remarks && (
                        <p className="text-slate-600 mt-2 text-[11px]">
                          <span className="font-bold text-slate-700">Remarks:</span> {acc.remarks}
                        </p>
                      )}
                    </div>
                  ))}
                </div>
              ) : (
                <div className="text-slate-400 text-xs py-4 text-center">
                  No formal acceptance record logged yet.
                </div>
              )}
            </div>

            {/* Controlled Amendments */}
            <div className="bg-white border border-slate-200 rounded-2xl p-5 shadow-sm space-y-3">
              <h2 className="text-xs font-bold uppercase tracking-wider text-slate-500 flex items-center gap-1.5 border-b pb-2">
                <FileEdit className="w-4 h-4 text-amber-600" />
                Controlled Amendments ({detail.amendments?.length || 0})
              </h2>
              {detail.amendments && detail.amendments.length > 0 ? (
                <div className="space-y-3">
                  {detail.amendments.map((amd: any) => (
                    <div
                      key={amd.id}
                      className="text-xs bg-slate-50 p-3 rounded-xl border border-slate-200 space-y-1"
                    >
                      <div className="flex items-center justify-between font-semibold">
                        <span className="text-slate-800 font-bold">
                          Revision #{amd.amendment_number}
                        </span>
                        <StatusBadge status={amd.status} />
                      </div>
                      <p className="text-slate-600 text-[11px]">
                        <span className="font-bold text-slate-700">Justification:</span>{" "}
                        {amd.reason}
                      </p>
                      <div className="text-[10px] text-slate-400">
                        Requested: {new Date(amd.requested_at).toLocaleString()}
                      </div>
                    </div>
                  ))}
                </div>
              ) : (
                <div className="text-slate-400 text-xs py-4 text-center">
                  No controlled amendments requested.
                </div>
              )}
            </div>
          </div>

          {/* Dimension 6: Status Transition Audit History Timeline */}
          <div className="bg-white border border-slate-200 rounded-2xl p-6 shadow-sm space-y-4">
            <h2 className="text-sm font-bold text-slate-900 flex items-center gap-2">
              <Clock className="w-5 h-5 text-slate-600" />
              Consignment Lifecycle Audit Trail
            </h2>

            <div className="relative pl-6 space-y-6 before:absolute before:left-2.5 before:top-2 before:bottom-2 before:w-0.5 before:bg-slate-200">
              {detail.status_history?.map((h: any) => (
                <div key={h.id} className="relative text-xs">
                  <div className="absolute -left-6 top-1 w-3 h-3 rounded-full bg-blue-600 border-2 border-white shadow-sm" />
                  <div className="font-semibold text-slate-800">
                    Status transitioned:{" "}
                    <span className="font-mono text-slate-900">{h.previous_status}</span> →{" "}
                    <span className="font-mono text-blue-600">{h.new_status}</span>
                  </div>
                  {h.reason && <p className="text-slate-600 text-[11px] mt-0.5">{h.reason}</p>}
                  <span className="text-[10px] text-slate-400 block mt-0.5">
                    {new Date(h.created_at).toLocaleString()}
                  </span>
                </div>
              ))}
            </div>
          </div>
        </div>

        {/* Modal: Direct Edit Material & Requested Tests */}
        {isEditModalOpen && (
          <div className="fixed inset-0 bg-black/50 backdrop-blur-sm z-50 flex items-center justify-center p-4 overflow-y-auto">
            <div className="bg-white rounded-2xl max-w-2xl w-full p-6 shadow-xl space-y-4 my-8 max-h-[90vh] overflow-y-auto">
              <h3 className="text-lg font-bold text-slate-900 flex items-center gap-2">
                <Pencil className="w-5 h-5 text-blue-600" />
                Edit Material Inward &amp; Assigned Tests
              </h3>
              <p className="text-xs text-slate-500">
                Update material details or attach/remove requested tests before scheduling and
                execution begin.
              </p>

              <form onSubmit={handleSaveDirectEdit} className="space-y-4 pt-2">
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 uppercase mb-1">
                      Customer Ref No
                    </label>
                    <input
                      type="text"
                      value={editCustRef}
                      onChange={(e) => setEditCustRef(e.target.value)}
                      className="w-full px-3 py-2 border border-slate-300 rounded-xl text-sm"
                    />
                  </div>
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 uppercase mb-1">
                      Condition on Receipt
                    </label>
                    <input
                      type="text"
                      value={editCondition}
                      onChange={(e) => setEditCondition(e.target.value)}
                      className="w-full px-3 py-2 border border-slate-300 rounded-xl text-sm"
                    />
                  </div>
                  <div className="sm:col-span-2">
                    <label className="block text-xs font-semibold text-slate-700 uppercase mb-1">
                      Special Instructions
                    </label>
                    <textarea
                      rows={2}
                      value={editInstructions}
                      onChange={(e) => setEditInstructions(e.target.value)}
                      className="w-full px-3 py-2 border border-slate-300 rounded-xl text-sm"
                    />
                  </div>
                </div>

                <div className="space-y-3">
                  <div className="text-xs font-bold uppercase text-slate-600">
                    Material Items &amp; Requested Tests
                  </div>
                  {editItems.map((it, idx) => (
                    <div
                      key={it.item_id}
                      className="space-y-3 rounded-xl border border-slate-200 bg-slate-50 p-3.5"
                    >
                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                        <div>
                          <label className="block text-[11px] font-semibold text-slate-600 mb-1">
                            Material / Sample Name *
                          </label>
                          <input
                            type="text"
                            required
                            value={it.sample_name}
                            onChange={(e) =>
                              setEditItems((prev) =>
                                prev.map((x, i) =>
                                  i === idx ? { ...x, sample_name: e.target.value } : x
                                )
                              )
                            }
                            className="w-full px-2.5 py-2 border border-slate-300 bg-white rounded-lg text-xs"
                          />
                        </div>
                        <div>
                          <label className="block text-[11px] font-semibold text-slate-600 mb-1">
                            Material Category
                          </label>
                          <select
                            value={it.material_category_id}
                            onChange={(e) =>
                              setEditItems((prev) =>
                                prev.map((x, i) =>
                                  i === idx ? { ...x, material_category_id: e.target.value } : x
                                )
                              )
                            }
                            className="w-full px-2.5 py-2 border border-slate-300 bg-white rounded-lg text-xs"
                          >
                            <option value="">Select category...</option>
                            {materialCategories.map((cat) => (
                              <option key={cat.id} value={cat.id}>
                                {cat.display_name}
                              </option>
                            ))}
                          </select>
                        </div>
                        <div>
                          <label className="block text-[11px] font-semibold text-slate-600 mb-1">
                            Grade / Specification
                          </label>
                          <input
                            type="text"
                            value={it.grade_or_specification}
                            onChange={(e) =>
                              setEditItems((prev) =>
                                prev.map((x, i) =>
                                  i === idx ? { ...x, grade_or_specification: e.target.value } : x
                                )
                              )
                            }
                            className="w-full px-2.5 py-2 border border-slate-300 bg-white rounded-lg text-xs"
                          />
                        </div>
                        <div className="grid grid-cols-2 gap-2">
                          <div>
                            <label className="block text-[11px] font-semibold text-slate-600 mb-1">
                              Batch #
                            </label>
                            <input
                              type="text"
                              value={it.batch_number}
                              onChange={(e) =>
                                setEditItems((prev) =>
                                  prev.map((x, i) =>
                                    i === idx ? { ...x, batch_number: e.target.value } : x
                                  )
                                )
                              }
                              className="w-full px-2.5 py-2 border border-slate-300 bg-white rounded-lg text-xs"
                            />
                          </div>
                          <div>
                            <label className="block text-[11px] font-semibold text-slate-600 mb-1">
                              Quantity
                            </label>
                            <input
                              type="number"
                              step="0.001"
                              min="0.001"
                              value={it.quantity}
                              onChange={(e) =>
                                setEditItems((prev) =>
                                  prev.map((x, i) =>
                                    i === idx ? { ...x, quantity: e.target.value } : x
                                  )
                                )
                              }
                              className="w-full px-2.5 py-2 border border-slate-300 bg-white rounded-lg text-xs"
                            />
                          </div>
                        </div>
                      </div>

                      <div>
                        <div className="text-[11px] font-semibold text-slate-600 mb-1.5">
                          Assigned Laboratory Tests ({it.requested_test_ids.length} selected)
                        </div>
                        <div className="grid grid-cols-1 sm:grid-cols-2 gap-1.5 max-h-40 overflow-y-auto rounded-lg border border-slate-200 bg-white p-2">
                          {catalogueTests.map((t) => {
                            const checked = it.requested_test_ids.includes(t.id);
                            return (
                              <label
                                key={t.id}
                                className="flex items-center gap-2 text-xs text-slate-700 cursor-pointer rounded px-1.5 py-1 hover:bg-slate-50"
                              >
                                <input
                                  type="checkbox"
                                  checked={checked}
                                  onChange={(e) =>
                                    setEditItems((prev) =>
                                      prev.map((x, i) => {
                                        if (i !== idx) return x;
                                        const nextIds = e.target.checked
                                          ? [...x.requested_test_ids, t.id]
                                          : x.requested_test_ids.filter((id) => id !== t.id);
                                        return { ...x, requested_test_ids: nextIds };
                                      })
                                    )
                                  }
                                />
                                <span className="truncate">
                                  {t.test_code ? `${t.test_code} — ` : ""}
                                  {t.test_name}
                                </span>
                              </label>
                            );
                          })}
                        </div>
                      </div>
                    </div>
                  ))}
                </div>

                <div className="flex items-center justify-end space-x-3 pt-3 border-t">
                  <button
                    type="button"
                    onClick={() => setIsEditModalOpen(false)}
                    disabled={isSubmittingEdit}
                    className="px-4 py-2 border border-slate-300 text-slate-700 rounded-xl text-xs font-semibold hover:bg-slate-50 min-h-[44px]"
                  >
                    Cancel
                  </button>
                  <button
                    type="submit"
                    disabled={isSubmittingEdit}
                    className="px-4 py-2 bg-slate-900 text-white rounded-xl text-xs font-bold hover:bg-slate-800 min-h-[44px]"
                  >
                    {isSubmittingEdit ? "Saving..." : "Save Changes"}
                  </button>
                </div>
              </form>
            </div>
          </div>
        )}

        {/* Modal: Delete Confirmation */}
        {isDeleteModalOpen && (
          <div className="fixed inset-0 bg-black/50 backdrop-blur-sm z-50 flex items-center justify-center p-4">
            <div className="bg-white rounded-2xl max-w-md w-full p-6 shadow-xl space-y-4">
              <h3 className="text-lg font-bold text-slate-900 flex items-center gap-2">
                <Trash2 className="w-5 h-5 text-rose-600" />
                Delete Material Inward Entry
              </h3>
              <p className="text-xs text-slate-600 leading-relaxed">
                Are you sure you want to delete{" "}
                <strong className="font-mono text-slate-900">{detail.inward_number}</strong>? This
                removes accidental or empty entries that have no scheduled testing or invoices.
              </p>
              <div className="flex items-center justify-end space-x-3 pt-2 border-t">
                <button
                  type="button"
                  onClick={() => setIsDeleteModalOpen(false)}
                  disabled={isDeleting}
                  className="px-4 py-2 border border-slate-300 text-slate-700 rounded-xl text-xs font-semibold hover:bg-slate-50"
                >
                  Cancel
                </button>
                <button
                  type="button"
                  onClick={() => void handleDeleteInward()}
                  disabled={isDeleting}
                  className="px-4 py-2 bg-rose-600 text-white rounded-xl text-xs font-bold hover:bg-rose-700 disabled:opacity-50"
                >
                  {isDeleting ? "Deleting..." : "Delete Entry"}
                </button>
              </div>
            </div>
          </div>
        )}

        {/* Modal: Controlled Amendment Request */}
        {isAmendmentModalOpen && (
          <div className="fixed inset-0 bg-black/50 backdrop-blur-sm z-50 flex items-center justify-center p-4">
            <div className="bg-white rounded-2xl max-w-lg w-full p-6 shadow-xl space-y-4">
              <h3 className="text-lg font-bold text-slate-900 flex items-center gap-2">
                <FileEdit className="w-5 h-5 text-amber-600" />
                Submit Controlled Amendment Request
              </h3>
              <p className="text-xs text-slate-500">
                This consignment is locked downstream. Changes require formal justification and
                Quality Head approval under NABL / ISO 17025 governance.
              </p>

              <form onSubmit={handleRequestAmendment} className="space-y-4 pt-2">
                <div>
                  <label className="block text-xs font-semibold text-slate-700 uppercase mb-1">
                    Amendment Justification / SOP Reason *
                  </label>
                  <textarea
                    rows={3}
                    value={amendmentReason}
                    onChange={(e) => setAmendmentReason(e.target.value)}
                    placeholder="e.g. Revised client challan letter attached amending cube casting dates."
                    className="w-full px-3 py-2 border border-slate-300 rounded-xl text-sm"
                    required
                  />
                </div>

                <div>
                  <label className="block text-xs font-semibold text-slate-700 uppercase mb-1">
                    Amended Customer Ref No (Optional)
                  </label>
                  <input
                    type="text"
                    value={amendedCustRef}
                    onChange={(e) => setAmendedCustRef(e.target.value)}
                    placeholder="New Reference Number"
                    className="w-full px-3 py-2 border border-slate-300 rounded-xl text-sm min-h-[44px]"
                  />
                </div>

                <div>
                  <label className="block text-xs font-semibold text-slate-700 uppercase mb-1">
                    Amended Special Instructions (Optional)
                  </label>
                  <textarea
                    rows={2}
                    value={amendedInstructions}
                    onChange={(e) => setAmendedInstructions(e.target.value)}
                    placeholder="Updated testing or curing instructions"
                    className="w-full px-3 py-2 border border-slate-300 rounded-xl text-sm"
                  />
                </div>

                <div className="flex items-center justify-end space-x-3 pt-3 border-t">
                  <button
                    type="button"
                    onClick={() => setIsAmendmentModalOpen(false)}
                    className="px-4 py-2 border border-slate-300 text-slate-700 rounded-xl text-xs font-semibold hover:bg-slate-50 min-h-[44px]"
                  >
                    Cancel
                  </button>
                  <button
                    type="submit"
                    disabled={isSubmittingAmendment}
                    className="px-4 py-2 bg-amber-600 text-white rounded-xl text-xs font-bold hover:bg-amber-700 min-h-[44px]"
                  >
                    {isSubmittingAmendment ? "Submitting..." : "Submit Amendment Request"}
                  </button>
                </div>
              </form>
            </div>
          </div>
        )}

        {/* Modal: Acceptance Decision Review */}
        {isAcceptanceModalOpen && (
          <div className="fixed inset-0 bg-black/50 backdrop-blur-sm z-50 flex items-center justify-center p-4">
            <div className="bg-white rounded-2xl max-w-lg w-full p-6 shadow-xl space-y-4">
              <h3 className="text-lg font-bold text-slate-900 flex items-center gap-2">
                <ShieldCheck className="w-5 h-5 text-emerald-600" />
                Material Acceptance & Quality Verification
              </h3>
              <p className="text-xs text-slate-500">
                Confirm physical sample suitability, packaging preservation, and quantity match
                before routing for laboratory testing.
              </p>

              <form onSubmit={handleRecordAcceptance} className="space-y-4 pt-2">
                <div>
                  <label className="block text-xs font-semibold text-slate-700 uppercase mb-1">
                    Acceptance Decision *
                  </label>
                  <select
                    value={decision}
                    onChange={(e) => setDecision(e.target.value)}
                    className="w-full px-3 py-2.5 border border-slate-300 rounded-xl text-sm min-h-[44px]"
                  >
                    <option value="ACCEPTED">Accepted (Suitable for Testing)</option>
                    <option value="PARTIALLY_ACCEPTED">Partially Accepted</option>
                    <option value="REJECTED">Rejected (Condition Unsuitable)</option>
                  </select>
                </div>

                <div>
                  <label className="block text-xs font-semibold text-slate-700 uppercase mb-1">
                    Quality Remarks / Observations
                  </label>
                  <textarea
                    rows={3}
                    value={acceptanceRemarks}
                    onChange={(e) => setAcceptanceRemarks(e.target.value)}
                    placeholder="Remarks regarding specimen integrity or rejection justification"
                    className="w-full px-3 py-2 border border-slate-300 rounded-xl text-sm"
                  />
                </div>

                <div className="flex items-center justify-end space-x-3 pt-3 border-t">
                  <button
                    type="button"
                    onClick={() => setIsAcceptanceModalOpen(false)}
                    className="px-4 py-2 border border-slate-300 text-slate-700 rounded-xl text-xs font-semibold hover:bg-slate-50 min-h-[44px]"
                  >
                    Cancel
                  </button>
                  <button
                    type="submit"
                    disabled={isSubmittingAcceptance}
                    className="px-4 py-2 bg-emerald-600 text-white rounded-xl text-xs font-bold hover:bg-emerald-700 min-h-[44px]"
                  >
                    {isSubmittingAcceptance ? "Recording..." : "Confirm Decision"}
                  </button>
                </div>
              </form>
            </div>
          </div>
        )}
      </DashboardShell>
    </LabGuard>
  );
}
