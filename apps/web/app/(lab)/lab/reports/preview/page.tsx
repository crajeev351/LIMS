"use client";

import Link from "next/link";
import { ChangeEvent, Suspense, useEffect, useMemo, useRef, useState } from "react";
import { useSearchParams } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import {
  ArrowRight,
  CheckCircle2,
  Eraser,
  Eye,
  FileCheck2,
  FileSignature,
  Lock,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  Upload,
} from "lucide-react";
import { api } from "@/services/api";
import { useLabAuth } from "@/modules/auth/LabAuthProvider";
import { LabGuard } from "@/modules/auth/LabGuard";
import { DashboardShell } from "@/components/layout/DashboardShell";
import { getLabNavItemsForRole, getLabRoleDisplayName } from "@/modules/lab/navigation";
import { useToast } from "@/components/ui/Toast";
import type { ReportPreviewResponse, VerifyReportSignatureResponse } from "@lims/shared-types";

export default function LabReportPreviewSigningPage() {
  return (
    <Suspense
      fallback={
        <div className="min-h-screen flex items-center justify-center text-xs text-ink-muted">
          Loading Report Preview &amp; Signing Workbench...
        </div>
      }
    >
      <LabReportPreviewSigningContent />
    </Suspense>
  );
}

function LabReportPreviewSigningContent() {
  const { laboratory, user, logout } = useLabAuth();
  const { success: toastSuccess, error: toastError } = useToast();
  const searchParams = useSearchParams();
  const initialReportId = searchParams.get("reportId") || "";

  const [selectedReportId, setSelectedReportId] = useState<string>(initialReportId);
  const [watermarkCode, setWatermarkCode] = useState<string>("DRAFT_PREVIEW");
  const [preview, setPreview] = useState<ReportPreviewResponse | null>(null);
  const [verification, setVerification] = useState<VerifyReportSignatureResponse | null>(null);
  const [isLoadingPreview, setIsLoadingPreview] = useState(false);
  const [isGenerating, setIsGenerating] = useState(false);
  const [isSigning, setIsSigning] = useState(false);
  const [isVerifying, setIsVerifying] = useState(false);

  // Signing controls
  const [selectedSignatoryId, setSelectedSignatoryId] = useState<string>("");
  const [captureMode, setCaptureMode] = useState<string>("");
  const [signingRemarks, setSigningRemarks] = useState<string>("");
  const [capturedBase64, setCapturedBase64] = useState<string>("");

  // Live Job Card Preview form (non-persistent)
  const [liveJobCardId, setLiveJobCardId] = useState<string>("");
  const [liveTemplateId, setLiveTemplateId] = useState<string>("");

  // Canvas signature pad
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const isDrawingRef = useRef(false);

  const {
    data: sigConfig,
    isLoading: isCfgLoading,
    refetch: refetchSigConfig,
  } = useQuery({
    queryKey: ["lab", "reports", "signature-config"],
    queryFn: () => api.getSignatureConfigOptions(),
    staleTime: 0,
    refetchOnMount: "always",
  });

  const {
    data: reportsResp,
    isLoading: isReportsLoading,
    refetch: refetchReports,
  } = useQuery({
    queryKey: ["lab", "reports", "list-preview"],
    queryFn: () => api.listTestReports({ page: 1, page_size: 50 }),
  });

  const { data: templatesResp } = useQuery({
    queryKey: ["lab", "report-templates", "for-preview"],
    queryFn: () => api.listLabReportTemplates({ page_size: 100 }),
  });

  const { data: readyJobsResp, refetch: refetchReadyJobs } = useQuery({
    queryKey: ["lab", "reports", "ready-job-cards"],
    queryFn: () => api.listReadyJobCardsForReport({ pending_only: false }),
  });

  const reports = useMemo(() => reportsResp?.items || [], [reportsResp]);
  const templates = useMemo(() => templatesResp?.items || [], [templatesResp]);
  const readyJobs = useMemo(() => readyJobsResp?.items || [], [readyJobsResp]);
  const eligibleSignatories = sigConfig?.eligible_signatories || [];
  const effSignatoryId = selectedSignatoryId || eligibleSignatories[0]?.id || "";

  useEffect(() => {
    if (!sigConfig) return;
    if (!watermarkCode && sigConfig.preview_watermarks[0]) {
      setWatermarkCode(sigConfig.preview_watermarks[0].code);
    }
    if (!captureMode && sigConfig.capture_modes[0]) {
      setCaptureMode(sigConfig.capture_modes[0].code);
    }
    if (!selectedSignatoryId && sigConfig.eligible_signatories[0]) {
      setSelectedSignatoryId(sigConfig.eligible_signatories[0].id);
    }
  }, [sigConfig, watermarkCode, captureMode, selectedSignatoryId]);

  useEffect(() => {
    if (initialReportId) {
      setSelectedReportId(initialReportId);
      return;
    }
    if (!selectedReportId && reports[0]) {
      setSelectedReportId(reports[0].id);
    }
  }, [initialReportId, reports, selectedReportId]);

  useEffect(() => {
    if (!liveJobCardId && readyJobs[0]) {
      setLiveJobCardId(readyJobs[0].job_card_id);
    }
  }, [readyJobs, liveJobCardId]);

  useEffect(() => {
    if (!liveTemplateId && templates[0]) {
      setLiveTemplateId(templates[0].id);
    }
  }, [templates, liveTemplateId]);

  const loadExistingReportPreview = async (reportId: string, wmCode?: string) => {
    if (!reportId) return;
    setIsLoadingPreview(true);
    setVerification(null);
    try {
      const res = await api.previewReport(reportId, {
        watermark_code: wmCode ?? watermarkCode,
        include_draft_watermark: (wmCode ?? watermarkCode) !== "NONE",
      });
      setPreview(res);
    } catch (err) {
      toastError(err instanceof Error ? err.message : "Failed to load report preview");
    } finally {
      setIsLoadingPreview(false);
    }
  };

  useEffect(() => {
    if (selectedReportId) {
      loadExistingReportPreview(selectedReportId, watermarkCode);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedReportId, watermarkCode]);

  const handleLiveJobCardPreview = async () => {
    if (!liveJobCardId.trim() || !liveTemplateId) {
      toastError("Select a verified Job Card and a Report Template");
      return;
    }
    setIsLoadingPreview(true);
    setVerification(null);
    try {
      const res = await api.previewLiveReport({
        job_card_id: liveJobCardId.trim(),
        template_id: liveTemplateId,
        signatory_id: effSignatoryId || null,
        watermark_code: watermarkCode || null,
        include_draft_watermark: watermarkCode !== "NONE",
      });
      setPreview(res);
      toastSuccess("Draft preview rendered (no official report number used)");
    } catch (err) {
      toastError(err instanceof Error ? err.message : "Failed to render live preview");
    } finally {
      setIsLoadingPreview(false);
    }
  };

  const handleGenerateOfficialReport = async () => {
    if (!liveJobCardId.trim() || !liveTemplateId) {
      toastError("Select a verified Job Card and a Report Template");
      return;
    }
    setIsGenerating(true);
    try {
      const gen = await api.generateTestReport({
        job_card_id: liveJobCardId.trim(),
        template_id: liveTemplateId,
      });
      await Promise.all([refetchReports(), refetchReadyJobs()]);
      setSelectedReportId(gen.report_id);
      toastSuccess(`Generated ${gen.report_number} (ULR ${gen.ulr_number})`);
    } catch (err) {
      toastError(err instanceof Error ? err.message : "Failed to generate official test report");
    } finally {
      setIsGenerating(false);
    }
  };

  // Canvas drawing handlers
  const startDraw = (x: number, y: number) => {
    const canvas = canvasRef.current;
    const ctx = canvas?.getContext("2d");
    if (!canvas || !ctx) return;
    isDrawingRef.current = true;
    ctx.strokeStyle = "#0f172a";
    ctx.lineWidth = 2;
    ctx.lineCap = "round";
    ctx.beginPath();
    ctx.moveTo(x, y);
  };

  const drawMove = (x: number, y: number) => {
    if (!isDrawingRef.current) return;
    const ctx = canvasRef.current?.getContext("2d");
    if (!ctx) return;
    ctx.lineTo(x, y);
    ctx.stroke();
  };

  const endDraw = () => {
    if (!isDrawingRef.current) return;
    isDrawingRef.current = false;
    if (canvasRef.current) {
      setCapturedBase64(canvasRef.current.toDataURL("image/png"));
    }
  };

  const clearCanvas = () => {
    const canvas = canvasRef.current;
    const ctx = canvas?.getContext("2d");
    if (!canvas || !ctx) return;
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    setCapturedBase64("");
  };

  const handleFileSignature = (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file || !sigConfig) return;
    const maxBytes = sigConfig.max_captured_signature_kb * 1024;
    if (file.size > maxBytes) {
      toastError(`Signature file exceeds ${sigConfig.max_captured_signature_kb} KB limit`);
      return;
    }
    const reader = new FileReader();
    reader.onload = () => {
      if (typeof reader.result === "string") {
        setCapturedBase64(reader.result);
      }
    };
    reader.readAsDataURL(file);
  };

  const handleSignVersion = async () => {
    if (!preview?.version_id) {
      toastError("Select a generated report version to sign");
      return;
    }
    if ((captureMode === "DRAWN_PAD" || captureMode === "UPLOADED_IMAGE") && !capturedBase64) {
      toastError("Capture or upload a signature image before signing");
      return;
    }
    setIsSigning(true);
    try {
      await api.signReportVersion(preview.version_id, {
        signatory_id: effSignatoryId || null,
        capture_mode: captureMode || undefined,
        captured_signature_base64: capturedBase64 || null,
        signing_remarks: signingRemarks.trim() || null,
      });
      await refetchReports();
      await loadExistingReportPreview(preview.report_id || selectedReportId, "NONE");
      const ver = await api.verifyReportVersionSignature(preview.version_id);
      setVerification(ver);
      toastSuccess("Report version digitally signed and cryptographically verified");
    } catch (err) {
      toastError(err instanceof Error ? err.message : "Digital signature failed");
    } finally {
      setIsSigning(false);
    }
  };

  const handleVerifySignature = async () => {
    if (!preview?.version_id) return;
    setIsVerifying(true);
    try {
      const ver = await api.verifyReportVersionSignature(preview.version_id);
      setVerification(ver);
      if (ver.is_valid) {
        toastSuccess("Signature cryptographic integrity verified");
      } else {
        toastError(`Verification failed: ${ver.verification_status}`);
      }
    } catch (err) {
      toastError(err instanceof Error ? err.message : "Failed to verify signature");
    } finally {
      setIsVerifying(false);
    }
  };

  const navItems = getLabNavItemsForRole(user?.role, user?.roleName);
  const roleLabel = getLabRoleDisplayName(user?.role, user?.roleName);

  return (
    <LabGuard>
      <DashboardShell
        portalType="lab"
        portalTitle={laboratory?.name || "Laboratory Workspace"}
        navItems={navItems}
        userFullName={user?.fullName || "Lab User"}
        userEmail={user?.email || ""}
        userRole={roleLabel}
        onLogout={logout}
      >
        <div className="max-w-[1400px] mx-auto space-y-5">
          {/* Header (Matches Stitch Report Preview & Signing) */}
          <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
            <div>
              <h1 className="text-[22px] font-bold text-ink tracking-[-0.02em]">
                Report Preview &amp; Signing
              </h1>
              <p className="text-[13px] text-ink-muted mt-0.5">
                Inspect ISO/IEC 17025 test certificates, verify ULR numbers, apply watermark, and
                sign digitally.
              </p>
            </div>
            <div className="flex items-center gap-2 shrink-0">
              <span className="inline-flex items-center px-2.5 py-1 rounded-md text-[11px] font-semibold bg-status-warning-tint text-status-warning-ink border border-signal-yellow/40 tabular-nums">
                {reports.length} REPORTS
              </span>
              <Link
                href={
                  selectedReportId
                    ? `/lab/reports/release-queue?reportId=${selectedReportId}`
                    : "/lab/reports/release-queue"
                }
                className="inline-flex items-center gap-1.5 h-8 px-3 text-xs font-medium text-primary bg-status-info-tint border border-primary/20 rounded-lg hover:bg-primary/10 transition-colors"
              >
                Release Queue
                <ArrowRight className="w-3.5 h-3.5" />
              </Link>
              <button
                type="button"
                onClick={() => {
                  void refetchReports();
                  void refetchReadyJobs();
                }}
                className="inline-flex items-center gap-1.5 h-8 px-3 text-xs font-medium text-ink bg-surface border border-line-strong rounded-lg hover:bg-surface-muted/60 transition-colors"
              >
                <RefreshCw className="w-3.5 h-3.5 text-ink-muted" />
                Refresh
              </button>
            </div>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
            {/* Left Control Column */}
            <div className="lg:col-span-4 space-y-5">
              {/* Generated Reports Selector */}
              <div className="bg-white border border-line rounded-xl p-4 space-y-3">
                <h2 className="text-xs font-semibold uppercase tracking-wider text-ink-muted">
                  Generated Test Reports ({reports.length})
                </h2>
                {isReportsLoading ? (
                  <p className="text-xs text-ink-subtle py-4 text-center">Loading reports...</p>
                ) : reports.length === 0 ? (
                  <p className="text-xs text-ink-subtle py-4 text-center">
                    No generated reports found yet. Use Live Job Card Preview below.
                  </p>
                ) : (
                  <div className="space-y-1.5 max-h-56 overflow-y-auto pr-1">
                    {reports.map((rpt) => (
                      <button
                        key={rpt.id}
                        type="button"
                        onClick={() => setSelectedReportId(rpt.id)}
                        className={`w-full text-left p-2.5 rounded-lg border text-xs transition ${
                          selectedReportId === rpt.id
                            ? "border-primary bg-status-info-tint/60"
                            : "border-line hover:bg-surface-subtle"
                        }`}
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-semibold text-ink truncate">{rpt.ulr_number}</span>
                          <span className="px-1.5 py-0.5 rounded bg-surface-muted text-[10px] font-semibold">
                            {rpt.status}
                          </span>
                        </div>
                        <p className="text-[11px] text-ink-muted mt-0.5">
                          {rpt.report_number} · v{rpt.current_version_number ?? 1}
                        </p>
                      </button>
                    ))}
                  </div>
                )}

                <div className="pt-2 border-t border-line">
                  <label className="block text-xs font-medium text-ink-muted mb-1">
                    Preview Watermark Overlay
                  </label>
                  <select
                    value={watermarkCode}
                    onChange={(e) => setWatermarkCode(e.target.value)}
                    className="w-full rounded-lg border border-line px-2.5 py-1.5 text-xs"
                  >
                    {(sigConfig?.preview_watermarks || []).map((w) => (
                      <option key={w.code} value={w.code}>
                        {w.label}
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              {/* Generate / Preview from Verified Job Card */}
              <div className="bg-white border border-line rounded-xl p-4 space-y-3">
                <h2 className="text-xs font-semibold uppercase tracking-wider text-ink-muted flex items-center gap-1.5">
                  <Eye className="w-3.5 h-3.5 text-primary" />
                  Generate / Preview from Verified Job Card
                </h2>
                {readyJobs.length === 0 ? (
                  <p className="text-xs text-ink-subtle">
                    No verified job cards waiting. Verify datasheets in Review Queue first.
                  </p>
                ) : (
                  <>
                    <select
                      value={liveJobCardId}
                      onChange={(e) => setLiveJobCardId(e.target.value)}
                      className="w-full rounded-lg border border-line px-2.5 py-1.5 text-xs"
                    >
                      {readyJobs.map((jc) => (
                        <option key={jc.job_card_id} value={jc.job_card_id}>
                          {jc.job_card_number}
                          {jc.customer_name ? ` — ${jc.customer_name}` : ""}
                          {jc.has_existing_report ? ` (${jc.existing_report_number})` : " (New)"}
                        </option>
                      ))}
                    </select>
                    <select
                      value={liveTemplateId}
                      onChange={(e) => setLiveTemplateId(e.target.value)}
                      className="w-full rounded-lg border border-line px-2.5 py-1.5 text-xs"
                    >
                      {templates.map((tpl) => (
                        <option key={tpl.id} value={tpl.id}>
                          {tpl.name} ({tpl.code})
                        </option>
                      ))}
                    </select>
                    <div className="grid grid-cols-2 gap-2">
                      <button
                        type="button"
                        onClick={handleLiveJobCardPreview}
                        disabled={isLoadingPreview || !liveJobCardId}
                        className="px-2.5 py-1.5 text-xs font-semibold bg-surface-muted text-ink rounded-lg hover:bg-surface-muted disabled:opacity-50"
                      >
                        Draft Preview
                      </button>
                      <button
                        type="button"
                        onClick={handleGenerateOfficialReport}
                        disabled={isGenerating || !liveJobCardId}
                        className="px-2.5 py-1.5 text-xs font-semibold bg-status-success text-white rounded-lg hover:bg-status-success-ink disabled:opacity-50"
                      >
                        {isGenerating ? "Generating..." : "Generate Report"}
                      </button>
                    </div>
                  </>
                )}
              </div>

              {/* Digital Signature Capture & Verification */}
              <div className="bg-white border border-line rounded-xl p-4 space-y-3">
                <h2 className="text-xs font-semibold uppercase tracking-wider text-ink-muted flex items-center gap-1.5">
                  <ShieldCheck className="w-3.5 h-3.5 text-primary" />
                  Digital Signature Capture
                </h2>
                {isCfgLoading ? (
                  <p className="text-xs text-ink-subtle">Loading signature policies...</p>
                ) : (
                  <>
                    <div>
                      <div className="flex items-center justify-between mb-1">
                        <label className="block text-xs font-medium text-ink-muted">
                          Authorized Signatory
                        </label>
                        <button
                          type="button"
                          onClick={() => void refetchSigConfig()}
                          className="text-[11px] font-medium text-primary hover:underline"
                        >
                          Refresh
                        </button>
                      </div>
                      <select
                        value={effSignatoryId}
                        onChange={(e) => setSelectedSignatoryId(e.target.value)}
                        className="w-full rounded-lg border border-line bg-white px-2.5 py-1.5 text-xs text-ink"
                      >
                        {eligibleSignatories.length === 0 ? (
                          <option value="">
                            No active authorized signatory configured (set under Settings)
                          </option>
                        ) : (
                          eligibleSignatories.map((sig) => (
                            <option key={sig.id} value={sig.id}>
                              {sig.employee_name || sig.employee_email} — {sig.designation}
                            </option>
                          ))
                        )}
                      </select>
                    </div>

                    <div>
                      <label className="block text-xs font-medium text-ink-muted mb-1">
                        Capture Mode
                      </label>
                      <select
                        value={captureMode}
                        onChange={(e) => setCaptureMode(e.target.value)}
                        className="w-full rounded-lg border border-line px-2.5 py-1.5 text-xs"
                      >
                        {(sigConfig?.capture_modes || []).map((m) => (
                          <option key={m.code} value={m.code}>
                            {m.label}
                          </option>
                        ))}
                      </select>
                    </div>

                    {captureMode === "DRAWN_PAD" && (
                      <div className="space-y-1.5">
                        <div className="flex items-center justify-between">
                          <span className="text-[11px] font-medium text-ink-muted">
                            Sign inside pad:
                          </span>
                          <button
                            type="button"
                            onClick={clearCanvas}
                            className="inline-flex items-center gap-1 text-[11px] text-ink-muted hover:text-ink"
                          >
                            <Eraser className="w-3 h-3" /> Clear
                          </button>
                        </div>
                        <canvas
                          ref={canvasRef}
                          width={300}
                          height={96}
                          onMouseDown={(e) => {
                            const rect = e.currentTarget.getBoundingClientRect();
                            startDraw(e.clientX - rect.left, e.clientY - rect.top);
                          }}
                          onMouseMove={(e) => {
                            const rect = e.currentTarget.getBoundingClientRect();
                            drawMove(e.clientX - rect.left, e.clientY - rect.top);
                          }}
                          onMouseUp={endDraw}
                          onMouseLeave={endDraw}
                          className="w-full h-24 rounded-lg border border-line-strong bg-canvas cursor-crosshair"
                        />
                      </div>
                    )}

                    {captureMode === "UPLOADED_IMAGE" && (
                      <div>
                        <label className="cursor-pointer w-full inline-flex items-center justify-center gap-1.5 px-3 py-2 text-xs font-medium text-primary bg-status-info-tint border border-primary/20 rounded-lg hover:bg-status-info-tint">
                          <Upload className="w-3.5 h-3.5" />
                          Choose PNG/JPEG Signature
                          <input
                            type="file"
                            accept={(sigConfig?.allowed_image_mimes || []).join(",")}
                            className="hidden"
                            onChange={handleFileSignature}
                          />
                        </label>
                      </div>
                    )}

                    <div>
                      <label className="block text-xs font-medium text-ink-muted mb-1">
                        Authorization Remarks
                      </label>
                      <input
                        type="text"
                        placeholder="Optional verification / sign-off note..."
                        value={signingRemarks}
                        onChange={(e) => setSigningRemarks(e.target.value)}
                        className="w-full rounded-lg border border-line px-2.5 py-1.5 text-xs"
                      />
                    </div>

                    <div className="flex flex-col gap-2 pt-1">
                      <button
                        type="button"
                        onClick={handleSignVersion}
                        disabled={isSigning || !preview?.version_id || !preview?.can_sign}
                        className="w-full inline-flex items-center justify-center gap-1.5 px-3.5 py-2 text-xs font-semibold text-white bg-primary rounded-lg hover:bg-primary-700 disabled:opacity-50"
                      >
                        <FileSignature className="w-3.5 h-3.5" />
                        {preview?.is_locked ? "Version Locked (Released)" : "Sign Report Version"}
                      </button>
                      <button
                        type="button"
                        onClick={handleVerifySignature}
                        disabled={isVerifying || !preview?.version_id}
                        className="w-full inline-flex items-center justify-center gap-1.5 px-3.5 py-2 text-xs font-semibold text-ink-muted bg-surface-muted rounded-lg hover:bg-surface-muted disabled:opacity-50"
                      >
                        <FileCheck2 className="w-3.5 h-3.5" />
                        Verify Cryptographic Digest
                      </button>
                    </div>
                  </>
                )}
              </div>
            </div>

            {/* Right Preview & Integrity Canvas */}
            <div className="lg:col-span-8 space-y-4">
              {preview ? (
                <>
                  {/* Status Banner */}
                  <div className="bg-white border border-line rounded-xl p-4 flex flex-wrap items-center justify-between gap-3">
                    <div>
                      <div className="flex items-center gap-2">
                        <span className="text-sm font-bold text-ink">{preview.ulr_number}</span>
                        <span className="px-2 py-0.5 text-[10px] font-semibold rounded-full bg-surface-muted text-ink-muted">
                          {preview.status}
                        </span>
                        {preview.is_locked && (
                          <span className="inline-flex items-center gap-1 text-[11px] text-status-warning-ink">
                            <Lock className="w-3 h-3" /> Locked
                          </span>
                        )}
                      </div>
                      <p className="text-xs text-ink-muted mt-0.5">
                        {preview.report_number} · Mode: {preview.mode}
                        {preview.version_number ? ` · Version ${preview.version_number}` : ""}
                      </p>
                    </div>
                    <div className="flex items-center gap-2">
                      <span
                        className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-full text-xs font-semibold border ${
                          preview.verification_status === "VERIFIED"
                            ? "bg-status-success-tint text-status-success-ink border-status-success/25"
                            : preview.verification_status === "HASH_MISMATCH" ||
                                preview.verification_status === "SIGNATORY_REVOKED"
                              ? "bg-status-error-tint text-status-error-ink border-status-error/25"
                              : "bg-canvas text-ink-muted border-line"
                        }`}
                      >
                        {preview.verification_status === "VERIFIED" ? (
                          <CheckCircle2 className="w-3.5 h-3.5" />
                        ) : (
                          <ShieldAlert className="w-3.5 h-3.5" />
                        )}
                        {preview.verification_status}
                      </span>
                    </div>
                  </div>

                  {/* Cryptographic Verification Result */}
                  {verification && (
                    <div
                      className={`border rounded-xl p-4 space-y-2 text-xs ${
                        verification.is_valid
                          ? "bg-status-success-tint/70 border-status-success/25 text-status-success-ink"
                          : "bg-status-error-tint/70 border-status-error/25 text-status-error-ink"
                      }`}
                    >
                      <div className="flex items-center justify-between font-semibold">
                        <span>Cryptographic Verification: {verification.verification_status}</span>
                        <span className="font-mono text-[10px]">
                          Doc Hash: {verification.computed_document_hash.slice(0, 16)}...
                        </span>
                      </div>
                      <div className="grid grid-cols-1 md:grid-cols-2 gap-1.5">
                        {verification.checks.map((chk) => (
                          <div key={chk.name} className="flex items-start gap-1.5">
                            {chk.passed ? (
                              <CheckCircle2 className="w-3.5 h-3.5 text-status-success shrink-0 mt-0.5" />
                            ) : (
                              <ShieldAlert className="w-3.5 h-3.5 text-status-error shrink-0 mt-0.5" />
                            )}
                            <span>{chk.detail}</span>
                          </div>
                        ))}
                      </div>
                    </div>
                  )}

                  {/* Isolated Report HTML Preview Frame */}
                  <div className="bg-white border border-line rounded-xl overflow-hidden">
                    <iframe
                      title="Test Report HTML Preview"
                      srcDoc={preview.html_content}
                      sandbox=""
                      className="w-full h-[760px] bg-white"
                    />
                  </div>
                </>
              ) : (
                <div className="bg-white border border-line rounded-xl p-14 text-center text-sm text-ink-muted">
                  {isLoadingPreview
                    ? "Rendering report HTML preview..."
                    : "Select a generated report or render a live Job Card preview to inspect and sign."}
                </div>
              )}
            </div>
          </div>
        </div>
      </DashboardShell>
    </LabGuard>
  );
}
