"use client";

import { useCallback, useEffect, useState } from "react";
import { Download, ExternalLink, FileCheck2, RefreshCw } from "lucide-react";
import { api } from "@/services/api";

interface HtmlPdfPreviewFrameProps {
  title: string;
  pdfPath: string;
  params?: Record<string, string | number | boolean | undefined>;
  defaultFilename?: string;
  sha256?: string | null;
  heightClassName?: string;
}

export function HtmlPdfPreviewFrame({
  title,
  pdfPath,
  params,
  defaultFilename = "document.pdf",
  sha256,
  heightClassName = "h-[640px]",
}: HtmlPdfPreviewFrameProps) {
  const [blobUrl, setBlobUrl] = useState<string | null>(null);
  const [filename, setFilename] = useState<string>(defaultFilename);
  const [isLoading, setIsLoading] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  const serializedParams = JSON.stringify(params || {});

  const loadPreview = useCallback(async () => {
    try {
      setIsLoading(true);
      setError(null);
      const parsedParams = serializedParams
        ? (JSON.parse(serializedParams) as Record<string, string | number | boolean | undefined>)
        : undefined;
      const res = await api.downloadBlob(pdfPath, parsedParams);
      const pdfBlob =
        res.blob.type === "application/pdf"
          ? res.blob
          : new Blob([res.blob], { type: "application/pdf" });
      const url = URL.createObjectURL(pdfBlob);
      setBlobUrl((prev) => {
        if (prev) URL.revokeObjectURL(prev);
        return url;
      });
      if (res.filename) setFilename(res.filename);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load PDF preview");
    } finally {
      setIsLoading(false);
    }
  }, [pdfPath, serializedParams]);

  useEffect(() => {
    void loadPreview();
  }, [loadPreview]);

  useEffect(() => {
    return () => {
      if (blobUrl) URL.revokeObjectURL(blobUrl);
    };
  }, [blobUrl]);

  const handleDownload = () => {
    if (!blobUrl) return;
    const anchor = document.createElement("a");
    anchor.href = blobUrl;
    anchor.download = filename;
    document.body.appendChild(anchor);
    anchor.click();
    document.body.removeChild(anchor);
  };

  return (
    <div className="overflow-hidden rounded-2xl border border-line bg-white">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line bg-canvas px-4 py-3">
        <div className="space-y-0.5">
          <div className="text-xs font-bold text-ink">{title}</div>
          {sha256 && (
            <div className="inline-flex items-center gap-1 font-mono text-[10px] text-status-success-ink">
              <FileCheck2 className="h-3 w-3" />
              <span>SHA-256: {sha256.slice(0, 16)}...</span>
            </div>
          )}
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => void loadPreview()}
            disabled={isLoading}
            className="inline-flex items-center gap-1.5 rounded-lg border border-line-strong bg-white px-3 py-1.5 text-xs font-semibold text-ink-muted hover:bg-surface-muted/80 disabled:opacity-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${isLoading ? "animate-spin" : ""}`} />
            <span>Refresh</span>
          </button>
          <button
            type="button"
            onClick={() => blobUrl && window.open(blobUrl, "_blank", "noopener,noreferrer")}
            disabled={!blobUrl || isLoading}
            className="inline-flex items-center gap-1.5 rounded-lg border border-line-strong bg-white px-3 py-1.5 text-xs font-semibold text-ink-muted hover:bg-surface-muted/80 disabled:opacity-50"
          >
            <ExternalLink className="h-3.5 w-3.5" />
            <span>Open PDF</span>
          </button>
          <button
            type="button"
            onClick={handleDownload}
            disabled={!blobUrl || isLoading}
            className="inline-flex items-center gap-1.5 rounded-lg bg-ink px-3 py-1.5 text-xs font-semibold text-white hover:bg-ink disabled:opacity-50"
          >
            <Download className="h-3.5 w-3.5" />
            <span>Download PDF</span>
          </button>
        </div>
      </div>

      {error ? (
        <div className="p-6 text-center text-xs text-status-error">{error}</div>
      ) : isLoading && !blobUrl ? (
        <div className="flex h-64 items-center justify-center text-xs text-ink-muted">
          Rendering PDF document...
        </div>
      ) : blobUrl ? (
        <object
          data={blobUrl}
          type="application/pdf"
          aria-label={title}
          className={`w-full border-0 ${heightClassName}`}
        >
          <iframe title={title} src={blobUrl} className={`w-full border-0 ${heightClassName}`} />
        </object>
      ) : null}
    </div>
  );
}
