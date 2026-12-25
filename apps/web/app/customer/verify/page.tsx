"use client";

import { Suspense, useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import {
  AlertTriangle,
  ArrowLeft,
  CheckCircle2,
  Search,
  ShieldAlert,
  ShieldCheck,
  XCircle,
} from "lucide-react";
import type { PublicCertificateVerifyResponse } from "@lims/shared-types";
import { api } from "@/services/api";

export default function PublicCertificateVerifyPage() {
  return (
    <Suspense
      fallback={
        <div className="min-h-screen bg-canvas flex items-center justify-center text-sm text-ink-muted">
          Loading certificate verification...
        </div>
      }
    >
      <PublicCertificateVerifyContent />
    </Suspense>
  );
}

function PublicCertificateVerifyContent() {
  const searchParams = useSearchParams();
  const initialUlr = searchParams.get("ulr") || "";
  const initialVersion = searchParams.get("version");

  const [ulrInput, setUlrInput] = useState(initialUlr);
  const [result, setResult] = useState<PublicCertificateVerifyResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const runVerify = useCallback(async (ulr: string, version?: number) => {
    const clean = ulr.trim();
    if (!clean) return;
    setLoading(true);
    setErrorMsg(null);
    try {
      const resp = await api.verifyCertificateByUlr(clean, version);
      setResult(resp);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to verify certificate.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (initialUlr.trim()) {
      const parsedVer = initialVersion ? Number(initialVersion) : undefined;
      void runVerify(initialUlr, Number.isFinite(parsedVer) ? parsedVer : undefined);
    }
  }, [initialUlr, initialVersion, runVerify]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    await runVerify(ulrInput);
  };

  return (
    <div className="min-h-screen bg-canvas text-ink py-10 px-4">
      <div className="max-w-2xl mx-auto space-y-6">
        <div className="flex items-center justify-between">
          <Link
            href="/customer/reports"
            className="inline-flex items-center gap-1.5 text-sm font-medium text-ink-muted hover:text-ink"
          >
            <ArrowLeft className="w-4 h-4" /> Customer Reports
          </Link>
          <span className="text-xs font-semibold uppercase tracking-wider text-primary">
            ISO/IEC 17025 Certificate Verification
          </span>
        </div>

        <div className="bg-white rounded-2xl border border-line p-6 space-y-5">
          <div className="flex items-start gap-3">
            <div className="p-2.5 rounded-xl bg-status-info-tint text-primary">
              <ShieldCheck className="w-6 h-6" />
            </div>
            <div>
              <h1 className="text-xl font-bold text-ink">Verify Test Report Authenticity</h1>
              <p className="text-sm text-ink-muted mt-0.5">
                Enter a ULR (Unique Laboratory Report) number or scan the report QR code to verify
                official issuance status without exposing client details.
              </p>
            </div>
          </div>

          <form onSubmit={handleSubmit} className="flex gap-2">
            <div className="relative flex-1">
              <Search className="w-4 h-4 text-ink-subtle absolute left-3 top-3" />
              <input
                type="text"
                value={ulrInput}
                onChange={(e) => setUlrInput(e.target.value)}
                placeholder="e.g. ULR-TC1234-2026-000001"
                className="w-full pl-9 pr-3 py-2.5 text-sm border border-line-strong rounded-lg focus:outline-none focus:ring-2 focus:ring-primary/15"
                required
              />
            </div>
            <button
              type="submit"
              disabled={loading}
              className="px-5 py-2.5 rounded-lg bg-primary text-white text-sm font-semibold hover:bg-primary-700 disabled:opacity-50"
            >
              {loading ? "Checking..." : "Verify"}
            </button>
          </form>

          {errorMsg && (
            <div className="rounded-lg border border-status-error/25 bg-status-error-tint px-4 py-3 text-sm text-status-error-ink">
              {errorMsg}
            </div>
          )}

          {result && (
            <div
              className={`rounded-xl border p-5 space-y-4 ${
                result.is_authentic
                  ? "border-status-success/25 bg-status-success-tint/70"
                  : result.status === "SUPERSEDED" || result.status === "UNRELEASED"
                    ? "border-signal-yellow/40 bg-status-warning-tint/80"
                    : "border-status-error/25 bg-status-error-tint/70"
              }`}
            >
              <div className="flex items-start gap-3">
                {result.is_authentic ? (
                  <CheckCircle2 className="w-6 h-6 text-status-success-ink shrink-0 mt-0.5" />
                ) : result.status === "WITHDRAWN" ? (
                  <ShieldAlert className="w-6 h-6 text-status-error-ink shrink-0 mt-0.5" />
                ) : result.status === "SUPERSEDED" || result.status === "UNRELEASED" ? (
                  <AlertTriangle className="w-6 h-6 text-status-warning-ink shrink-0 mt-0.5" />
                ) : (
                  <XCircle className="w-6 h-6 text-status-error-ink shrink-0 mt-0.5" />
                )}
                <div>
                  <div className="flex items-center gap-2">
                    <span className="font-bold text-ink">{result.status}</span>
                    <span className="font-mono text-xs px-2 py-0.5 rounded bg-white/80 border border-line">
                      {result.ulr_number}
                    </span>
                  </div>
                  <p className="text-sm text-ink-muted mt-1">{result.message}</p>
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs bg-white/90 rounded-lg border border-line/80 p-4">
                <div>
                  <span className="text-ink-muted block">Report Number</span>
                  <span className="font-semibold text-ink">
                    {result.revision_number_label || result.report_number || "-"}
                  </span>
                </div>
                <div>
                  <span className="text-ink-muted block">Issuing Laboratory</span>
                  <span className="font-semibold text-ink">{result.laboratory_name || "-"}</span>
                </div>
                <div>
                  <span className="text-ink-muted block">NABL Accreditation</span>
                  <span className="font-semibold text-ink">
                    {result.nabl_accreditation_number || "-"}
                  </span>
                </div>
                <div>
                  <span className="text-ink-muted block">Issued Timestamp</span>
                  <span className="font-semibold text-ink">
                    {result.issued_at ? new Date(result.issued_at).toLocaleString() : "-"}
                  </span>
                </div>
                {result.superseded_by_version_number && (
                  <div className="sm:col-span-2 text-status-warning-ink">
                    <strong>Superseded By:</strong> Version v{result.superseded_by_version_number}
                  </div>
                )}
                {result.withdrawal_reason && (
                  <div className="sm:col-span-2 text-status-error-ink">
                    <strong>Withdrawal Reason:</strong> {result.withdrawal_reason}
                  </div>
                )}
                {result.pdf_hash_sha256 && (
                  <div className="sm:col-span-2">
                    <span className="text-ink-muted block">
                      Cryptographic PDF Checksum (SHA-256)
                    </span>
                    <span className="font-mono text-[11px] break-all text-ink">
                      {result.pdf_hash_sha256}
                    </span>
                  </div>
                )}
                {result.signatories.length > 0 && (
                  <div className="sm:col-span-2">
                    <span className="text-ink-muted block">Authorized Signatory</span>
                    <span className="font-medium text-ink">
                      {result.signatories
                        .map((s) => `${s.full_name}${s.designation ? ` (${s.designation})` : ""}`)
                        .join(", ")}
                    </span>
                  </div>
                )}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
