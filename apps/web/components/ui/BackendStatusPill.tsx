"use client";

import { useEffect, useState } from "react";
import { AlertCircle, RefreshCw } from "lucide-react";
import { env } from "@/lib/env";

export function BackendStatusPill() {
  const [status, setStatus] = useState<"checking" | "online" | "offline">("checking");

  const checkHealth = async () => {
    try {
      const res = await fetch(`${env.NEXT_PUBLIC_API_URL}/health/live`, {
        method: "GET",
        headers: { Accept: "application/json" },
        cache: "no-store",
      });
      if (res.ok) {
        setStatus("online");
      } else {
        setStatus("offline");
      }
    } catch {
      setStatus("offline");
    }
  };

  useEffect(() => {
    checkHealth();
    const interval = setInterval(checkHealth, 10000);
    return () => clearInterval(interval);
  }, []);

  if (status === "checking") {
    return (
      <div className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-2xs font-medium bg-surface-muted text-ink-subtle border border-line">
        <RefreshCw className="w-3 h-3 animate-spin text-ink-subtle" />
        <span>Checking backend service...</span>
      </div>
    );
  }

  if (status === "online") {
    return (
      <div className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-2xs font-semibold bg-status-success/10 text-status-success-ink border border-status-success/30 ">
        <span className="w-1.5 h-1.5 rounded-full bg-status-success animate-pulse" />
        <span>Backend API: Online (Port 8001)</span>
      </div>
    );
  }

  return (
    <div className="rounded-xl border border-status-error/30 bg-status-error/10 p-3 text-xs text-status-error space-y-1.5">
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-1.5 font-bold text-status-error">
          <AlertCircle className="w-4 h-4 text-status-error shrink-0" />
          <span>Backend API Offline (Port 8001)</span>
        </div>
        <button
          type="button"
          onClick={checkHealth}
          className="px-2 py-0.5 rounded text-2xs font-semibold bg-white border border-status-error/30 text-status-error hover:bg-status-error/10 transition"
        >
          Retry
        </button>
      </div>
      <p className="text-2xs text-status-error leading-relaxed">
        The FastAPI server is not responding. Please make sure Docker Desktop is running and run{" "}
        <code className="bg-white/80 px-1 py-0.5 rounded font-mono font-bold text-status-error">
          start-dev.bat
        </code>{" "}
        in the project root.
      </p>
    </div>
  );
}
