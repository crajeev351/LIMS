"use client";

import { useEffect, useState } from "react";
import { useParams } from "next/navigation";
import Link from "next/link";
import {
  ArrowLeft,
  CheckCircle2,
  ClipboardCheck,
  ClipboardList,
  FileText,
  ShieldAlert,
  XCircle,
} from "lucide-react";
import { useLabAuth } from "@/modules/auth/LabAuthProvider";
import { LabGuard } from "@/modules/auth/LabGuard";
import { DashboardShell } from "@/components/layout/DashboardShell";
import { labNavItems } from "@/modules/lab/navigation";
import { useToast } from "@/components/ui/Toast";
import { useSchedulingMetadata } from "@/hooks/useSchedulingMetadata";
import { api } from "@/services/api";

interface TestRequestItemDetail {
  id: string;
  sample_id: string;
  sample_number?: string;
  sample_description?: string;
  inward_requested_test_id: string;
  requested_test_name?: string;
  verified_section_id?: string | null;
  verified_test_id?: string | null;
  assigned_department?: string | null;
  is_subcontracted: boolean;
  requires_witness: boolean;
  item_notes?: string | null;
  is_verified: boolean;
}

interface TestRequestDetail {
  id: string;
  request_number: string;
  inward_entry_id: string;
  inward_number?: string;
  customer_name?: string;
  status: string;
  verification_notes?: string | null;
  verified_by_user_id?: string | null;
  verified_at?: string | null;
  rejection_reason_id?: string | null;
  rejection_remarks?: string | null;
  created_at: string;
  items: TestRequestItemDetail[];
}

interface SectionOption {
  id: string;
  name: string;
  code: string;
}

interface EnabledTestOption {
  id: string;
  test_name?: string;
  name?: string;
  code?: string;
  section_id?: string;
}

interface ItemFormState {
  section_id: string;
  test_id: string;
  department: string;
  is_subcontracted: boolean;
  requires_witness: boolean;
  notes: string;
}

export default function TestRequestDetailPage() {
  const params = useParams();
  const requestId = params?.id as string;

  const { user, logout } = useLabAuth();
  const { success: toastSuccess, error: toastError } = useToast();
  const { getStateMeta, getReasonsByCategory } = useSchedulingMetadata();

  const [request, setRequest] = useState<TestRequestDetail | null>(null);
  const [sections, setSections] = useState<SectionOption[]>([]);
  const [enabledTests, setEnabledTests] = useState<EnabledTestOption[]>([]);
  const [itemForms, setItemForms] = useState<Record<string, ItemFormState>>({});
  const [verifierRemarks, setVerifierRemarks] = useState("");
  const [confirmRemarks, setConfirmRemarks] = useState("");
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [isLoading, setIsLoading] = useState(true);

  // Rejection Modal
  const [isRejectModalOpen, setIsRejectModalOpen] = useState(false);
  const [rejectReasonId, setRejectReasonId] = useState("");
  const [rejectRemarks, setRejectRemarks] = useState("");

  const rejectionReasons = getReasonsByCategory("REJECTION");

  const loadData = async () => {
    try {
      setIsLoading(true);
      const [reqRes, secRes, testRes] = await Promise.all([
        api.get(`/api/v1/lab/test-requests/${requestId}`) as Promise<TestRequestDetail>,
        api.get("/api/v1/lab/sections") as Promise<any>,
        api.get("/api/v1/lab/catalogue/tests") as Promise<any>,
      ]);

      setRequest(reqRes);
      if (secRes?.items) setSections(secRes.items);
      else if (Array.isArray(secRes)) setSections(secRes);

      if (testRes?.items) setEnabledTests(testRes.items);
      else if (Array.isArray(testRes)) setEnabledTests(testRes);

      const forms: Record<string, ItemFormState> = {};
      (reqRes.items || []).forEach((it) => {
        forms[it.id] = {
          section_id: it.verified_section_id || "",
          test_id: it.verified_test_id || "",
          department: it.assigned_department || "",
          is_subcontracted: it.is_subcontracted || false,
          requires_witness: it.requires_witness || false,
          notes: it.item_notes || "",
        };
      });
      setItemForms(forms);
      setVerifierRemarks(reqRes.verification_notes || "");
    } catch (err: any) {
      toastError(err.message || "Failed to load test request details.");
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    if (requestId) {
      loadData();
    }
  }, [requestId]);

  const handleItemChange = (itemId: string, field: keyof ItemFormState, value: any) => {
    setItemForms((prev) => ({
      ...prev,
      [itemId]: {
        section_id: "",
        test_id: "",
        department: "",
        is_subcontracted: false,
        requires_witness: false,
        notes: "",
        ...(prev[itemId] || {}),
        [field]: value,
      },
    }));
  };

  const handleVerify = async () => {
    if (!request) return;
    try {
      setIsSubmitting(true);
      const payload = {
        verifier_remarks: verifierRemarks,
        items: request.items.map((it) => {
          const current: ItemFormState = itemForms[it.id] || {
            section_id: "",
            test_id: "",
            department: "",
            is_subcontracted: false,
            requires_witness: false,
            notes: "",
          };
          return {
            item_id: it.id,
            verified_section_id: current.section_id || null,
            verified_test_id: current.test_id || null,
            assigned_department: current.department || "GENERAL",
            is_subcontracted: !!current.is_subcontracted,
            requires_witness: !!current.requires_witness,
            item_notes: current.notes || "",
          };
        }),
      };

      await api.post(`/api/v1/lab/test-requests/${requestId}/verify`, payload);
      toastSuccess("Test request verification registered successfully.");
      await loadData();
    } catch (err: any) {
      toastError(err.message || "Verification failed.");
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleConfirm = async () => {
    if (!request) return;
    try {
      setIsSubmitting(true);
      await api.post(`/api/v1/lab/test-requests/${requestId}/confirm`, {
        remarks: confirmRemarks || "Confirmed for testing",
      });
      toastSuccess("Test request confirmed! Test records and job items created.");
      await loadData();
    } catch (err: any) {
      toastError(err.message || "Confirmation failed.");
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleReject = async () => {
    if (!rejectReasonId) {
      toastError("Please select a valid rejection reason.");
      return;
    }
    try {
      setIsSubmitting(true);
      await api.post(`/api/v1/lab/test-requests/${requestId}/reject`, {
        rejection_reason_id: rejectReasonId,
        rejection_remarks: rejectRemarks,
      });
      toastSuccess("Test request rejected.");
      setIsRejectModalOpen(false);
      await loadData();
    } catch (err: any) {
      toastError(err.message || "Rejection failed.");
    } finally {
      setIsSubmitting(false);
    }
  };

  if (isLoading || !request) {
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
            <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-blue-600" />
          </div>
        </DashboardShell>
      </LabGuard>
    );
  }

  const statusMeta = getStateMeta("TEST_REQUEST", request.status);
  const statusColor = statusMeta?.color_code || "#64748b";
  const isEditable = !statusMeta?.locks_editing;
  const isPending = request.status === "PENDING" || request.status === "RECEIVED";
  const isVerified = request.status === "VERIFIED";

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
        <div className="space-y-6">
          {/* Back Navigation */}
          <Link
            href="/lab/test-requests"
            className="inline-flex items-center gap-1.5 text-sm font-medium text-slate-500 hover:text-slate-800 dark:hover:text-slate-200"
          >
            <ArrowLeft className="w-4 h-4" />
            <span>Back to Test Requests</span>
          </Link>

          {/* Header Card */}
          <div className="bg-white dark:bg-slate-900 rounded-xl border border-slate-200 dark:border-slate-800 p-6 shadow-sm">
            <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
              <div className="space-y-1">
                <div className="flex items-center gap-3">
                  <h1 className="text-2xl font-bold text-slate-900 dark:text-white flex items-center gap-2">
                    <ClipboardList className="w-6 h-6 text-blue-600 dark:text-blue-400" />
                    <span>{request.request_number}</span>
                  </h1>
                  <span
                    className="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-semibold"
                    style={{
                      backgroundColor: `${statusColor}1A`,
                      color: statusColor,
                      border: `1px solid ${statusColor}40`,
                    }}
                  >
                    {statusMeta?.display_name || request.status}
                  </span>
                </div>
                <p className="text-sm text-slate-500 dark:text-slate-400">
                  Inward Consignment:{" "}
                  <span className="font-medium text-slate-700 dark:text-slate-300">
                    {request.inward_number || request.inward_entry_id}
                  </span>
                  {request.customer_name && ` • Customer: ${request.customer_name}`}
                </p>
              </div>

              {/* Status Action Buttons */}
              <div className="flex items-center gap-2">
                {isPending && (
                  <>
                    <button
                      onClick={() => setIsRejectModalOpen(true)}
                      className="inline-flex items-center gap-1.5 px-3 py-2 text-sm font-medium text-red-600 hover:bg-red-50 dark:hover:bg-red-950/30 rounded-lg border border-red-200 dark:border-red-900 transition-colors"
                    >
                      <XCircle className="w-4 h-4" />
                      <span>Reject Request</span>
                    </button>
                    <button
                      onClick={handleVerify}
                      disabled={isSubmitting}
                      className="inline-flex items-center gap-1.5 px-4 py-2 text-sm font-medium text-white bg-blue-600 hover:bg-blue-700 rounded-lg shadow-sm transition-colors"
                    >
                      <ClipboardCheck className="w-4 h-4" />
                      <span>{isSubmitting ? "Saving..." : "Save Verification"}</span>
                    </button>
                  </>
                )}

                {isVerified && (
                  <div className="flex items-center gap-2">
                    <input
                      type="text"
                      placeholder="Optional confirmation note"
                      value={confirmRemarks}
                      onChange={(e) => setConfirmRemarks(e.target.value)}
                      className="text-xs px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800"
                    />
                    <button
                      onClick={handleConfirm}
                      disabled={isSubmitting}
                      className="inline-flex items-center gap-1.5 px-4 py-2 text-sm font-medium text-white bg-emerald-600 hover:bg-emerald-700 rounded-lg shadow-sm transition-colors"
                    >
                      <CheckCircle2 className="w-4 h-4" />
                      <span>{isSubmitting ? "Confirming..." : "Confirm & Allocate Records"}</span>
                    </button>
                  </div>
                )}
              </div>
            </div>
          </div>

          {/* Test Line Items Verification Grid */}
          <div className="bg-white dark:bg-slate-900 rounded-xl border border-slate-200 dark:border-slate-800 p-6 shadow-sm space-y-4">
            <h2 className="text-lg font-semibold text-slate-900 dark:text-white flex items-center gap-2">
              <FileText className="w-5 h-5 text-blue-500" />
              <span>Requested Test Items Feasibility & Section Assignment</span>
            </h2>

            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="bg-slate-50 dark:bg-slate-800 text-slate-600 dark:text-slate-300 text-xs font-semibold uppercase tracking-wider">
                  <tr>
                    <th className="py-3 px-4">Line #</th>
                    <th className="py-3 px-4">Sample / Specimen</th>
                    <th className="py-3 px-4">Assigned Section</th>
                    <th className="py-3 px-4">Catalogue Test</th>
                    <th className="py-3 px-4">Witness Required</th>
                    <th className="py-3 px-4">Subcontract</th>
                    <th className="py-3 px-4">Technical Notes</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-200 dark:divide-slate-800">
                  {request.items.map((it, idx) => {
                    const itemState: ItemFormState = itemForms[it.id] || {
                      section_id: "",
                      test_id: "",
                      department: "",
                      is_subcontracted: false,
                      requires_witness: false,
                      notes: "",
                    };

                    return (
                      <tr key={it.id} className="hover:bg-slate-50/50 dark:hover:bg-slate-800/50">
                        <td className="py-3 px-4 font-mono text-xs">{idx + 1}</td>
                        <td className="py-3 px-4">
                          <div className="font-medium text-slate-900 dark:text-white">
                            {it.sample_number || `Sample #${idx + 1}`}
                          </div>
                          <div className="text-xs text-slate-500">
                            {it.sample_description || it.requested_test_name || "Specimen"}
                          </div>
                        </td>
                        <td className="py-3 px-4">
                          <select
                            disabled={!isEditable}
                            value={itemState.section_id}
                            onChange={(e) => handleItemChange(it.id, "section_id", e.target.value)}
                            className="w-full text-xs px-2 py-1.5 rounded border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 text-slate-900 dark:text-white focus:outline-none focus:ring-1 focus:ring-blue-500"
                          >
                            <option value="">-- Select Section --</option>
                            {sections.map((sec) => (
                              <option key={sec.id} value={sec.id}>
                                {sec.name} ({sec.code})
                              </option>
                            ))}
                          </select>
                        </td>
                        <td className="py-3 px-4">
                          <select
                            disabled={!isEditable}
                            value={itemState.test_id}
                            onChange={(e) => handleItemChange(it.id, "test_id", e.target.value)}
                            className="w-full text-xs px-2 py-1.5 rounded border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 text-slate-900 dark:text-white focus:outline-none focus:ring-1 focus:ring-blue-500"
                          >
                            <option value="">-- Select Catalogue Test --</option>
                            {enabledTests.map((t) => (
                              <option key={t.id} value={t.id}>
                                {t.test_name || t.name || t.code}
                              </option>
                            ))}
                          </select>
                        </td>
                        <td className="py-3 px-4 text-center">
                          <input
                            type="checkbox"
                            disabled={!isEditable}
                            checked={itemState.requires_witness}
                            onChange={(e) =>
                              handleItemChange(it.id, "requires_witness", e.target.checked)
                            }
                            className="rounded border-slate-300 text-blue-600 focus:ring-blue-500 h-4 w-4"
                          />
                        </td>
                        <td className="py-3 px-4 text-center">
                          <input
                            type="checkbox"
                            disabled={!isEditable}
                            checked={itemState.is_subcontracted}
                            onChange={(e) =>
                              handleItemChange(it.id, "is_subcontracted", e.target.checked)
                            }
                            className="rounded border-slate-300 text-blue-600 focus:ring-blue-500 h-4 w-4"
                          />
                        </td>
                        <td className="py-3 px-4">
                          <input
                            type="text"
                            disabled={!isEditable}
                            placeholder="Optional line notes"
                            value={itemState.notes}
                            onChange={(e) => handleItemChange(it.id, "notes", e.target.value)}
                            className="w-full text-xs px-2 py-1.5 rounded border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 text-slate-900 dark:text-white focus:outline-none focus:ring-1 focus:ring-blue-500"
                          />
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>

            {/* General Verification Remarks */}
            <div className="pt-4 border-t border-slate-200 dark:border-slate-800">
              <label className="block text-xs font-semibold uppercase text-slate-500 dark:text-slate-400 mb-1">
                Section Manager Verification Remarks
              </label>
              <textarea
                disabled={!isEditable}
                rows={2}
                placeholder="Enter technical observations, sample conditioning prerequisites, or specific instructions..."
                value={verifierRemarks}
                onChange={(e) => setVerifierRemarks(e.target.value)}
                className="w-full text-sm p-3 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 text-slate-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-blue-500"
              />
            </div>
          </div>

          {/* Rejection Modal */}
          {isRejectModalOpen && (
            <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
              <div className="bg-white dark:bg-slate-900 rounded-xl max-w-md w-full p-6 shadow-xl border border-slate-200 dark:border-slate-800 space-y-4">
                <div className="flex items-center gap-2 text-red-600">
                  <ShieldAlert className="w-5 h-5" />
                  <h3 className="text-lg font-bold">Reject Test Request</h3>
                </div>
                <p className="text-sm text-slate-500">
                  Select a standardized rejection reason from the catalogue and document technical
                  remarks.
                </p>

                <div className="space-y-3">
                  <div>
                    <label className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1">
                      Reason Code *
                    </label>
                    <select
                      value={rejectReasonId}
                      onChange={(e) => setRejectReasonId(e.target.value)}
                      className="w-full px-3 py-2 text-sm rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 text-slate-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-red-500"
                    >
                      <option value="">-- Select Rejection Reason --</option>
                      {rejectionReasons.map((r) => (
                        <option key={r.id} value={r.id}>
                          {r.title} ({r.code})
                        </option>
                      ))}
                    </select>
                  </div>

                  <div>
                    <label className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1">
                      Detailed Remarks
                    </label>
                    <textarea
                      rows={3}
                      placeholder="Explain why this request is non-compliant or technically unfeasible..."
                      value={rejectRemarks}
                      onChange={(e) => setRejectRemarks(e.target.value)}
                      className="w-full px-3 py-2 text-sm rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 text-slate-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-red-500"
                    />
                  </div>
                </div>

                <div className="flex items-center justify-end gap-2 pt-2">
                  <button
                    onClick={() => setIsRejectModalOpen(false)}
                    className="px-4 py-2 text-sm font-medium text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800 rounded-lg transition-colors"
                  >
                    Cancel
                  </button>
                  <button
                    onClick={handleReject}
                    disabled={isSubmitting || !rejectReasonId}
                    className="px-4 py-2 text-sm font-medium text-white bg-red-600 hover:bg-red-700 rounded-lg transition-colors disabled:opacity-50"
                  >
                    {isSubmitting ? "Rejecting..." : "Confirm Rejection"}
                  </button>
                </div>
              </div>
            </div>
          )}
        </div>
      </DashboardShell>
    </LabGuard>
  );
}
