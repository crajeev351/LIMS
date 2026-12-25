"use client";

import { useEffect } from "react";
import { AlertTriangle, RefreshCw } from "lucide-react";
import { captureFrontendError } from "@/lib/sentry";

export default function ErrorBoundary({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  useEffect(() => {
    // Log error securely via Sentry / console without exposing sensitive states
    captureFrontendError(error, { digest: error.digest });
  }, [error]);

  return (
    <div className="flex flex-col items-center justify-center min-h-[60vh] p-6 text-center">
      <div className="w-12 h-12 rounded-full bg-status-error-tint text-status-error flex items-center justify-center mb-4">
        <AlertTriangle className="w-6 h-6" />
      </div>
      <h2 className="text-xl font-semibold text-ink mb-2">Something went wrong</h2>
      <p className="text-sm text-ink-muted max-w-md mb-4">
        An unexpected error occurred while processing your request. Please try again.
      </p>
      {error.digest && (
        <div className="bg-canvas border border-line rounded px-3 py-1.5 text-xs text-ink-muted font-mono mb-6">
          Error Reference: {error.digest}
        </div>
      )}
      <button
        onClick={() => reset()}
        className="inline-flex items-center gap-2 px-4 py-2 text-sm font-medium text-white bg-primary-600 rounded-lg hover:bg-primary-700 transition"
      >
        <RefreshCw className="w-4 h-4" />
        Try again
      </button>
    </div>
  );
}
