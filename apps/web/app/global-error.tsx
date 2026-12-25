"use client";

import { useEffect } from "react";
import { AlertTriangle, RefreshCw } from "lucide-react";
import { captureFrontendError } from "@/lib/sentry";

export default function GlobalError({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  useEffect(() => {
    captureFrontendError(error, { digest: error.digest });
  }, [error]);

  return (
    <html lang="en">
      <body className="antialiased bg-canvas text-ink font-sans min-h-screen flex flex-col items-center justify-center p-6 text-center">
        <div className="w-12 h-12 rounded-full bg-status-error-tint text-status-error flex items-center justify-center mb-4">
          <AlertTriangle className="w-6 h-6" />
        </div>
        <h2 className="text-xl font-semibold text-ink mb-2">Something went wrong</h2>
        <p className="text-sm text-ink-muted max-w-md mb-4">
          An unexpected application error occurred. Please try again or refresh the page.
        </p>
        {error.digest && (
          <div className="bg-surface-muted border border-line rounded px-3 py-1.5 text-xs text-ink-muted font-mono mb-6">
            Reference: {error.digest}
          </div>
        )}
        <button
          onClick={() => reset()}
          className="inline-flex items-center gap-2 px-4 py-2 text-sm font-medium text-white bg-primary rounded-lg hover:bg-primary-700 transition cursor-pointer"
        >
          <RefreshCw className="w-4 h-4" />
          Reload Application
        </button>
      </body>
    </html>
  );
}
