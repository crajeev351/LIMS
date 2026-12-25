"use client";

import { useEffect, useRef, useState } from "react";
import { useParams } from "next/navigation";
import Link from "next/link";
import {
  ArrowLeft,
  Check,
  CheckCircle2,
  ChevronDown,
  ClipboardCheck,
  ClipboardList,
  FileText,
  RefreshCw,
  Search,
  ShieldAlert,
  X,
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
  sample_name?: string;
  inward_requested_test_id?: string;
  lab_test_id: string;
  test_name?: string;
  test_code?: string;
  test_method_name?: string;
  test_standard_code?: string;
  confirmed_section_id?: string;
  confirmed_section_name?: string;
  is_confirmed: boolean;
  is_sample_suitable: boolean;
  quantity_confirmed: number;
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
  scheduled_items_count?: number;
  completed_items_count?: number;
  job_card_numbers?: string[];
  latest_job_card_status?: string | null;
  execution_stage?: string;
  is_fully_scheduled?: boolean;
  is_completed?: boolean;
}

interface SectionOption {
  id: string;
  name: string;
  code: string;
}

interface EnabledTestOption {
  id: string;
  master_test_name: string;
  master_test_code?: string;
  discipline?: string;
  section_id?: string;
}

interface ItemFormState {
  section_id: string;
  test_id: string;
  is_sample_suitable: boolean;
  quantity_confirmed: number;
  is_subcontracted: boolean;
  requires_witness: boolean;
  notes: string;
}

/** Searchable combobox dropdown for selecting or changing an enabled catalogue test */
function SearchableTestPicker({
  selectedTestId,
  tests,
  disabled,
  onSelect,
}: {
  selectedTestId: string;
  tests: EnabledTestOption[];
  disabled?: boolean;
  onSelect: (test: EnabledTestOption) => void;
}) {
  const [isOpen, setIsOpen] = useState(false);
  const [search, setSearch] = useState("");
  const containerRef = useRef<HTMLDivElement>(null);

  const selectedTest = tests.find((t) => t.id === selectedTestId);

  useEffect(() => {
    function handleClickOutside(event: MouseEvent) {
      if (containerRef.current && !containerRef.current.contains(event.target as Node)) {
        setIsOpen(false);
      }
    }
    if (isOpen) {
      document.addEventListener("mousedown", handleClickOutside);
    }
    return () => document.removeEventListener("mousedown", handleClickOutside);
  }, [isOpen]);

  const filteredTests = tests.filter((t) => {
    if (!search.trim()) return true;
    const q = search.toLowerCase().trim();
    return (
      t.master_test_name.toLowerCase().includes(q) ||
      (t.master_test_code && t.master_test_code.toLowerCase().includes(q)) ||
      (t.discipline && t.discipline.toLowerCase().includes(q))
    );
  });

  return (
    <div className="relative min-w-[220px]" ref={containerRef}>
      <button
        type="button"
        disabled={disabled}
        onClick={() => setIsOpen((prev) => !prev)}
        className={`w-full flex items-center justify-between text-left text-xs px-2.5 py-1.5 rounded-lg border transition-colors ${
          disabled
            ? "bg-surface-muted text-ink-subtle border-line cursor-not-allowed"
            : "bg-white border-line-strong hover:border-primary focus:outline-none focus:ring-1 focus:ring-primary/15"
        }`}
      >
        <div className="truncate pr-1">
          {selectedTest ? (
            <span className="font-medium text-ink">
              {selectedTest.master_test_code && (
                <span className="font-mono text-[10px] bg-status-info-tint text-primary px-1 py-0.5 rounded mr-1">
                  {selectedTest.master_test_code}
                </span>
              )}
              {selectedTest.master_test_name}
            </span>
          ) : (
            <span className="text-ink-subtle">-- Select Catalogue Test --</span>
          )}
        </div>
        <ChevronDown className="w-3.5 h-3.5 text-ink-subtle shrink-0" />
      </button>

      {isOpen && !disabled && (
        <div className="absolute z-50 left-0 right-0 mt-1 w-80 bg-white border border-line rounded-xl shadow-xl overflow-hidden animate-in fade-in zoom-in-95 duration-100">
          <div className="p-2 border-b border-line bg-canvas">
            <div className="relative">
              <Search className="w-3.5 h-3.5 absolute left-2.5 top-2.5 text-ink-subtle" />
              <input
                type="text"
                autoFocus
                placeholder="Search test name, code, section..."
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                className="w-full pl-8 pr-7 py-1.5 text-xs rounded-lg border border-line bg-white text-ink focus:outline-none focus:ring-2 focus:ring-primary/15"
              />
              {search && (
                <button
                  type="button"
                  onClick={() => setSearch("")}
                  className="absolute right-2 top-2 text-ink-subtle hover:text-ink-muted"
                >
                  <X className="w-3.5 h-3.5" />
                </button>
              )}
            </div>
            <div className="flex items-center justify-between mt-1 px-1 text-[10px] text-ink-subtle">
              <span>{filteredTests.length} tests available</span>
              <span className="text-status-success font-medium">Lab Catalogue</span>
            </div>
          </div>

          <div className="max-h-56 overflow-y-auto p-1 divide-y divide-line">
            {filteredTests.length === 0 ? (
              <div className="p-3 text-center text-xs text-ink-subtle">
                No matching tests found.
              </div>
            ) : (
              filteredTests.map((t) => {
                const isCurrent = t.id === selectedTestId;
                return (
                  <button
                    key={t.id}
                    type="button"
                    onClick={() => {
                      onSelect(t);
                      setIsOpen(false);
                      setSearch("");
                    }}
                    className={`w-full text-left p-2 rounded-lg text-xs flex items-start justify-between gap-2 transition-colors ${
                      isCurrent
                        ? "bg-status-info-tint text-ink font-medium"
                        : "hover:bg-surface-subtle text-ink"
                    }`}
                  >
                    <div className="space-y-0.5 min-w-0">
                      <div className="flex items-center gap-1.5 flex-wrap">
                        {t.master_test_code && (
                          <span className="font-mono text-[10px] bg-surface-muted text-ink-muted px-1 py-0.5 rounded border border-line">
                            {t.master_test_code}
                          </span>
                        )}
                        {t.discipline && (
                          <span className="text-[10px] bg-status-success-tint text-status-success-ink px-1.5 py-0.5 rounded">
                            {t.discipline}
                          </span>
                        )}
                      </div>
                      <div className="truncate font-medium">{t.master_test_name}</div>
                    </div>
                    {isCurrent && <Check className="w-4 h-4 text-primary shrink-0 mt-0.5" />}
                  </button>
                );
              })
            )}
          </div>
        </div>
      )}
    </div>
  );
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
        api.get("/api/v1/lab/catalogue/tests?page_size=100&is_enabled=true") as Promise<any>,
      ]);

      setRequest(reqRes);
      if (secRes?.items) setSections(secRes.items);
      else if (Array.isArray(secRes)) setSections(secRes);

      const rawTests = testRes?.items || (Array.isArray(testRes) ? testRes : []);
      const mappedTests: EnabledTestOption[] = rawTests.map((t: any) => ({
        id: t.id,
        master_test_name: t.master_test_name || t.name || t.test_name || "Unnamed Test",
        master_test_code: t.master_test_code || t.code || "",
        discipline: t.discipline || "",
        section_id: t.section_id || "",
      }));
      setEnabledTests(mappedTests);

      // Pre-populate form state using the tests and sections already selected at Material Inward
      const forms: Record<string, ItemFormState> = {};
      (reqRes.items || []).forEach((it) => {
        forms[it.id] = {
          section_id: it.confirmed_section_id || "",
          test_id: it.lab_test_id || "",
          is_sample_suitable: it.is_sample_suitable ?? true,
          quantity_confirmed: Number(it.quantity_confirmed) || 1,
          is_subcontracted: false,
          requires_witness: false,
          notes: "",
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
        is_sample_suitable: true,
        quantity_confirmed: 1,
        is_subcontracted: false,
        requires_witness: false,
        notes: "",
        ...(prev[itemId] || {}),
        [field]: value,
      },
    }));
  };

  const handleTestSelection = (itemId: string, selectedTest: EnabledTestOption) => {
    setItemForms((prev) => {
      const current = prev[itemId] || {
        section_id: "",
        test_id: "",
        is_sample_suitable: true,
        quantity_confirmed: 1,
        is_subcontracted: false,
        requires_witness: false,
        notes: "",
      };
      return {
        ...prev,
        [itemId]: {
          ...current,
          test_id: selectedTest.id,
          // If the test has a known section, auto-suggest section if none or change
          section_id: selectedTest.section_id || current.section_id,
        },
      };
    });
  };

  const handleVerify = async () => {
    if (!request) return;
    try {
      setIsSubmitting(true);
      const payload = {
        verification_notes: verifierRemarks || "Technical review & section allocation completed",
        items: request.items.map((it) => {
          const current = itemForms[it.id] || {
            section_id: it.confirmed_section_id || "",
            test_id: it.lab_test_id || "",
            is_sample_suitable: true,
            quantity_confirmed: 1,
          };
          return {
            item_id: it.id,
            lab_test_id: current.test_id || it.lab_test_id,
            confirmed_section_id: current.section_id || it.confirmed_section_id || null,
            is_sample_suitable: current.is_sample_suitable ?? true,
            quantity_confirmed: Number(current.quantity_confirmed) || 1,
          };
        }),
      };

      await api.post(`/api/v1/lab/test-requests/${requestId}/verify`, payload);
      toastSuccess("Test request verified and section allocated successfully.");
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
        confirmation_notes: confirmRemarks || "Confirmed for testing",
      });
      // Generate Test Records for confirmed line items
      try {
        await api.post(`/api/v1/lab/test-records/generate-from-request/${requestId}`);
      } catch (genErr: any) {
        console.warn("Test records generation note:", genErr);
      }
      toastSuccess("Test request confirmed! Test records created for scheduling.");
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
            <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-primary" />
          </div>
        </DashboardShell>
      </LabGuard>
    );
  }

  const statusMeta = getStateMeta("TEST_REQUEST", request.status);
  const statusColor = statusMeta?.color_code || "#64748b";
  const isEditable = !statusMeta?.locks_editing;
  const isPending = request.status === "PENDING" || request.status === "RECEIVED";
  const isUnderReview = request.status === "UNDER_REVIEW";
  const isConfirmed = request.status === "CONFIRMED";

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
            className="inline-flex items-center gap-1.5 text-sm font-medium text-ink-muted hover:text-ink"
          >
            <ArrowLeft className="w-4 h-4" />
            <span>Back to Test Requests</span>
          </Link>

          {/* Header Card */}
          <div className="bg-white rounded-xl border border-line p-6">
            <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
              <div className="space-y-1">
                <div className="flex items-center gap-3">
                  <h1 className="text-2xl font-bold text-ink flex items-center gap-2">
                    <ClipboardList className="w-6 h-6 text-primary" />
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
                <p className="text-sm text-ink-muted">
                  Inward Consignment:{" "}
                  <span className="font-medium text-ink-muted">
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
                      className="inline-flex items-center gap-1.5 px-3 py-2 text-sm font-medium text-status-error hover:bg-status-error-tint rounded-lg border border-status-error/25 transition-colors"
                    >
                      <XCircle className="w-4 h-4" />
                      <span>Reject Request</span>
                    </button>
                    <button
                      onClick={handleVerify}
                      disabled={isSubmitting}
                      className="inline-flex items-center gap-1.5 px-4 py-2 text-sm font-medium text-white bg-primary hover:bg-primary-700 rounded-lg transition-colors"
                    >
                      <ClipboardCheck className="w-4 h-4" />
                      <span>{isSubmitting ? "Saving..." : "Verify & Allocate Section"}</span>
                    </button>
                  </>
                )}

                {(isUnderReview || request.status === "VERIFIED") && (
                  <div className="flex items-center gap-2">
                    <input
                      type="text"
                      placeholder="Optional confirmation note"
                      value={confirmRemarks}
                      onChange={(e) => setConfirmRemarks(e.target.value)}
                      className="text-xs px-3 py-2 rounded-lg border border-line-strong bg-white text-ink"
                    />
                    <button
                      onClick={handleConfirm}
                      disabled={isSubmitting}
                      className="inline-flex items-center gap-1.5 px-4 py-2 text-sm font-medium text-white bg-status-success hover:bg-status-success-ink rounded-lg transition-colors"
                    >
                      <CheckCircle2 className="w-4 h-4" />
                      <span>
                        {isSubmitting ? "Confirming..." : "Confirm & Create Test Records"}
                      </span>
                    </button>
                  </div>
                )}

                {isConfirmed &&
                  (request.is_completed ||
                  request.is_fully_scheduled ||
                  request.execution_stage === "COMPLETED" ||
                  request.execution_stage === "SCHEDULED" ||
                  request.execution_stage === "IN_PROGRESS" ? (
                    <div className="flex items-center gap-2">
                      <span
                        className={`inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold rounded-lg border ${
                          request.is_completed || request.execution_stage === "COMPLETED"
                            ? "text-status-success-ink bg-status-success-tint border-status-success/25"
                            : "text-primary bg-status-info-tint border-primary/20"
                        }`}
                      >
                        <CheckCircle2 className="w-3.5 h-3.5" />
                        <span>
                          {request.is_completed || request.execution_stage === "COMPLETED"
                            ? "Testing Completed"
                            : "Scheduled / Job Card Issued"}
                          {request.job_card_numbers && request.job_card_numbers.length > 0
                            ? ` (${request.job_card_numbers.join(", ")})`
                            : ""}
                        </span>
                      </span>
                      <Link
                        href="/lab/job-cards"
                        className="inline-flex items-center gap-1.5 px-3 py-2 text-sm font-medium text-ink-muted bg-surface-muted hover:bg-surface-muted rounded-lg transition-colors"
                      >
                        <span>View Job Cards</span>
                      </Link>
                    </div>
                  ) : (
                    <div className="flex items-center gap-2">
                      <button
                        onClick={async () => {
                          try {
                            setIsSubmitting(true);
                            await api.post(
                              `/api/v1/lab/test-records/generate-from-request/${requestId}`
                            );
                            toastSuccess("Test records generated and synchronized successfully!");
                            await loadData();
                          } catch (err: any) {
                            toastError(err.message || "Failed to generate test records.");
                          } finally {
                            setIsSubmitting(false);
                          }
                        }}
                        disabled={isSubmitting}
                        className="inline-flex items-center gap-1.5 px-3 py-2 text-xs font-medium text-ink-muted bg-surface-muted hover:bg-surface-muted rounded-lg transition-colors"
                        title="Sync or generate test records for scheduling"
                      >
                        <RefreshCw className="w-3.5 h-3.5" />
                        <span>{isSubmitting ? "Syncing..." : "Sync Test Records"}</span>
                      </button>
                      <Link
                        href="/lab/scheduling"
                        className="inline-flex items-center gap-1.5 px-4 py-2 text-sm font-medium text-white bg-primary hover:bg-primary-700 rounded-lg transition-colors"
                      >
                        <span>Proceed to Scheduling</span>
                      </Link>
                    </div>
                  ))}
              </div>
            </div>
          </div>

          {/* Test Line Items Verification Grid */}
          <div className="bg-white rounded-xl border border-line p-6 space-y-4">
            <div className="flex items-center justify-between">
              <h2 className="text-lg font-semibold text-ink flex items-center gap-2">
                <FileText className="w-5 h-5 text-primary" />
                <span>Requested Test Items Feasibility & Section Assignment</span>
              </h2>
              <span className="text-xs text-ink-muted">
                Tests selected at Inward are pre-assigned. Review or re-assign if necessary.
              </span>
            </div>

            <div className="overflow-x-auto">
              <table className="w-full min-w-[980px] text-left text-sm">
                <thead className="bg-canvas text-ink-muted text-xs font-semibold uppercase tracking-wider">
                  <tr>
                    <th className="py-3 px-3 w-12 text-center">Line #</th>
                    <th className="py-3 px-4 min-w-[180px]">Sample / Specimen</th>
                    <th className="py-3 px-4 min-w-[180px]">Assigned Section</th>
                    <th className="py-3 px-4 min-w-[280px]">Catalogue Test (Searchable)</th>
                    <th className="py-3 px-3 w-16 text-center">Suitable</th>
                    <th className="py-3 px-3 w-16 text-center">Witness</th>
                    <th className="py-3 px-3 w-20 text-center">Subcontract</th>
                    <th className="py-3 px-4 min-w-[240px]">Notes</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line">
                  {request.items.map((it, idx) => {
                    const itemState: ItemFormState = itemForms[it.id] || {
                      section_id: it.confirmed_section_id || "",
                      test_id: it.lab_test_id || "",
                      is_sample_suitable: it.is_sample_suitable ?? true,
                      quantity_confirmed: Number(it.quantity_confirmed) || 1,
                      is_subcontracted: false,
                      requires_witness: false,
                      notes: "",
                    };

                    return (
                      <tr key={it.id} className="hover:bg-canvas/50">
                        <td className="py-3 px-3 w-12 text-center font-mono text-xs">{idx + 1}</td>
                        <td className="py-3 px-4 min-w-[180px]">
                          <div className="font-semibold text-ink">
                            {it.sample_number || `Sample #${idx + 1}`}
                          </div>
                          <div className="text-xs text-ink-muted">
                            {it.sample_name || "Physical Specimen"}
                          </div>
                          {(it.test_method_name || it.test_standard_code) && (
                            <div className="text-[11px] text-ink-subtle mt-0.5">
                              {it.test_standard_code && (
                                <span className="mr-1.5 font-mono">{it.test_standard_code}</span>
                              )}
                              {it.test_method_name}
                            </div>
                          )}
                        </td>

                        {/* Assigned Section */}
                        <td className="py-3 px-4 min-w-[180px]">
                          <select
                            disabled={!isEditable}
                            value={itemState.section_id}
                            onChange={(e) => handleItemChange(it.id, "section_id", e.target.value)}
                            className="w-full text-xs px-2.5 py-1.5 rounded-lg border border-line-strong bg-white text-ink focus:outline-none focus:ring-1 focus:ring-primary/15"
                          >
                            <option value="">-- Select Section --</option>
                            {sections.map((sec) => (
                              <option key={sec.id} value={sec.id}>
                                {sec.name} ({sec.code})
                              </option>
                            ))}
                          </select>
                        </td>

                        {/* Searchable Catalogue Test Combobox */}
                        <td className="py-3 px-4 min-w-[280px]">
                          <SearchableTestPicker
                            selectedTestId={itemState.test_id || it.lab_test_id}
                            tests={enabledTests}
                            disabled={!isEditable}
                            onSelect={(selected) => handleTestSelection(it.id, selected)}
                          />
                        </td>

                        {/* Sample Suitability Toggle (ISO 17025 Cl 7.4) */}
                        <td className="py-3 px-3 w-16 text-center">
                          <input
                            type="checkbox"
                            disabled={!isEditable}
                            checked={itemState.is_sample_suitable}
                            onChange={(e) =>
                              handleItemChange(it.id, "is_sample_suitable", e.target.checked)
                            }
                            className="rounded border-line-strong text-status-success focus:ring-status-success h-4 w-4"
                            title="Sample is suitable for testing"
                          />
                        </td>

                        {/* Witness Required */}
                        <td className="py-3 px-3 w-16 text-center">
                          <input
                            type="checkbox"
                            disabled={!isEditable}
                            checked={itemState.requires_witness}
                            onChange={(e) =>
                              handleItemChange(it.id, "requires_witness", e.target.checked)
                            }
                            className="rounded border-line-strong text-primary focus:ring-primary/15 h-4 w-4"
                          />
                        </td>

                        {/* Subcontract */}
                        <td className="py-3 px-3 w-20 text-center">
                          <input
                            type="checkbox"
                            disabled={!isEditable}
                            checked={itemState.is_subcontracted}
                            onChange={(e) =>
                              handleItemChange(it.id, "is_subcontracted", e.target.checked)
                            }
                            className="rounded border-line-strong text-primary focus:ring-primary/15 h-4 w-4"
                          />
                        </td>

                        {/* Technical Notes */}
                        <td className="py-3 px-4 min-w-[240px]">
                          <input
                            type="text"
                            disabled={!isEditable}
                            placeholder="Technical notes or observations..."
                            value={itemState.notes}
                            onChange={(e) => handleItemChange(it.id, "notes", e.target.value)}
                            className="w-full text-xs px-3 py-2 rounded-lg border border-line-strong bg-white text-ink placeholder:text-ink-subtle focus:outline-none focus:ring-1 focus:ring-primary/15"
                          />
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>

            {/* General Verification Remarks */}
            <div className="pt-4 border-t border-line">
              <label className="block text-xs font-semibold uppercase text-ink-muted mb-1">
                Section Manager Technical Review Remarks
              </label>
              <textarea
                disabled={!isEditable}
                rows={2}
                placeholder="Enter technical observations, sample conditioning prerequisites, or specific instructions..."
                value={verifierRemarks}
                onChange={(e) => setVerifierRemarks(e.target.value)}
                className="w-full text-sm p-3 rounded-lg border border-line-strong bg-white text-ink focus:outline-none focus:ring-2 focus:ring-primary/15"
              />
            </div>
          </div>

          {/* Rejection Modal */}
          {isRejectModalOpen && (
            <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
              <div className="bg-white rounded-xl max-w-md w-full p-6 shadow-xl border border-line space-y-4">
                <div className="flex items-center gap-2 text-status-error">
                  <ShieldAlert className="w-5 h-5" />
                  <h3 className="text-lg font-bold">Reject Test Request</h3>
                </div>
                <p className="text-sm text-ink-muted">
                  Select a standardized rejection reason from the catalogue and document technical
                  remarks.
                </p>

                <div className="space-y-3">
                  <div>
                    <label className="block text-xs font-medium text-ink-muted mb-1">
                      Reason Code *
                    </label>
                    <select
                      value={rejectReasonId}
                      onChange={(e) => setRejectReasonId(e.target.value)}
                      className="w-full px-3 py-2 text-sm rounded-lg border border-line-strong bg-white text-ink focus:outline-none focus:ring-2 focus:ring-status-error"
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
                    <label className="block text-xs font-medium text-ink-muted mb-1">
                      Technical Remarks
                    </label>
                    <textarea
                      rows={3}
                      placeholder="Explain reasons for rejection..."
                      value={rejectRemarks}
                      onChange={(e) => setRejectRemarks(e.target.value)}
                      className="w-full px-3 py-2 text-sm rounded-lg border border-line-strong bg-white text-ink focus:outline-none focus:ring-2 focus:ring-status-error"
                    />
                  </div>
                </div>

                <div className="flex items-center justify-end gap-2 pt-2">
                  <button
                    type="button"
                    onClick={() => setIsRejectModalOpen(false)}
                    className="px-4 py-2 text-sm font-medium text-ink-muted hover:bg-surface-muted/80 rounded-lg"
                  >
                    Cancel
                  </button>
                  <button
                    type="button"
                    onClick={handleReject}
                    disabled={isSubmitting}
                    className="px-4 py-2 text-sm font-medium text-white bg-status-error hover:bg-status-error-ink rounded-lg"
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
