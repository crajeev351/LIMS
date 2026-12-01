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
        <div className="min-h-screen bg-slate-50 flex items-center justify-center text-sm text-slate-500">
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
    <div className="min-h-screen bg-slate-50 text-slate-900 py-10 px-4">
      <div className="max-w-2xl mx-auto space-y-6">
        <div className="flex items-center justify-between">
          <Link
            href="/customer/reports"
            className="inline-flex items-center gap-1.5 text-sm font-medium text-slate-600 hover:text-slate-900"
          >
            <ArrowLeft className="w-4 h-4" /> Customer Reports
          </Link>
          <span className="text-xs font-semibold uppercase tracking-wider text-blue-700">
            ISO/IEC 17025 Certificate Verification
          </span>
        </div>

        <div className="bg-white rounded-2xl border border-slate-200 shadow-sm p-6 space-y-5">
          <div className="flex items-start gap-3">
            <div className="p-2.5 rounded-xl bg-blue-50 text-blue-700">
              <ShieldCheck className="w-6 h-6" />
            </div>
            <div>
              <h1 className="text-xl font-bold text-slate-900">Verify Test Report Authenticity</h1>
              <p className="text-sm text-slate-600 mt-0.5">
                Enter a ULR (Unique Laboratory Report) number or scan the report QR code to verify
                official issuance status without exposing client details.
              </p>
            </div>
          </div>

          <form onSubmit={handleSubmit} className="flex gap-2">
            <div className="relative flex-1">
              <Search className="w-4 h-4 text-slate-400 absolute left-3 top-3" />
              <input
                type="text"
                value={ulrInput}
                onChange={(e) => setUlrInput(e.target.value)}
                placeholder="e.g. ULR-TC1234-2026-000001"
                className="w-full pl-9 pr-3 py-2.5 text-sm border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-600"
                required
              />
            </div>
            <button
              type="submit"
              disabled={loading}
              className="px-5 py-2.5 rounded-lg bg-blue-700 text-white text-sm font-semibold hover:bg-blue-800 disabled:opacity-50"
            >
              {loading ? "Checking..." : "Verify"}
            </button>
          </form>

          {errorMsg && (
            <div className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">
              {errorMsg}
            </div>
          )}

          {result && (
            <div
              className={`rounded-xl border p-5 space-y-4 ${
                result.is_authentic
                  ? "border-emerald-200 bg-emerald-50/70"
                  : result.status === "SUPERSEDED" || result.status === "UNRELEASED"
                    ? "border-amber-200 bg-amber-50/70"
                    : "border-red-200 bg-red-50/70"
              }`}
            >
              <div className="flex items-start gap-3">
                {result.is_authentic ? (
                  <CheckCircle2 className="w-6 h-6 text-emerald-700 shrink-0 mt-0.5" />
                ) : result.status === "WITHDRAWN" ? (
                  <ShieldAlert className="w-6 h-6 text-red-700 shrink-0 mt-0.5" />
                ) : result.status === "SUPERSEDED" || result.status === "UNRELEASED" ? (
                  <AlertTriangle className="w-6 h-6 text-amber-700 shrink-0 mt-0.5" />
                ) : (
                  <XCircle className="w-6 h-6 text-red-700 shrink-0 mt-0.5" />
                )}
                <div>
                  <div className="flex items-center gap-2">
                    <span className="font-bold text-slate-900">{result.status}</span>
                    <span className="font-mono text-xs px-2 py-0.5 rounded bg-white/80 border border-slate-200">
                      {result.ulr_number}
                    </span>
                  </div>
                  <p className="text-sm text-slate-700 mt-1">{result.message}</p>
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs bg-white/90 rounded-lg border border-slate-200/80 p-4">
                <div>
                  <span className="text-slate-500 block">Report Number</span>
                  <span className="font-semibold text-slate-900">
                    {result.revision_number_label || result.report_number || "-"}
                  </span>
                </div>
                <div>
                  <span className="text-slate-500 block">Issuing Laboratory</span>
                  <span className="font-semibold text-slate-900">
                    {result.laboratory_name || "-"}
                  </span>
                </div>
                <div>
                  <span className="text-slate-500 block">NABL Accreditation</span>
                  <span className="font-semibold text-slate-900">
                    {result.nabl_accreditation_number || "-"}
                  </span>
                </div>
                <div>
                  <span className="text-slate-500 block">Issued Timestamp</span>
                  <span className="font-semibold text-slate-900">
                    {result.issued_at ? new Date(result.issued_at).toLocaleString() : "-"}
                  </span>
                </div>
                {result.superseded_by_version_number && (
                  <div className="sm:col-span-2 text-amber-800">
                    <strong>Superseded By:</strong> Version v{result.superseded_by_version_number}
                  </div>
                )}
                {result.withdrawal_reason && (
                  <div className="sm:col-span-2 text-red-800">
                    <strong>Withdrawal Reason:</strong> {result.withdrawal_reason}
                  </div>
                )}
                {result.pdf_hash_sha256 && (
                  <div className="sm:col-span-2">
                    <span className="text-slate-500 block">
                      Cryptographic PDF Checksum (SHA-256)
                    </span>
                    <span className="font-mono text-[11px] break-all text-slate-800">
                      {result.pdf_hash_sha256}
                    </span>
                  </div>
                )}
                {result.signatories.length > 0 && (
                  <div className="sm:col-span-2">
                    <span className="text-slate-500 block">Authorized Signatory</span>
                    <span className="font-medium text-slate-900">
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
