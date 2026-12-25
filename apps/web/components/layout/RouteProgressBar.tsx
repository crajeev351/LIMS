"use client";

import { useEffect, useRef, useState } from "react";
import { usePathname, useSearchParams } from "next/navigation";

/**
 * Ultra-light GPU-composited top navigation progress bar.
 * Starts instantaneously (0ms) on any internal link click and glides to 100%
 * as soon as the destination route finishes rendering.
 */
export function RouteProgressBar() {
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const [visible, setVisible] = useState(false);
  const [progress, setProgress] = useState(0);
  const tricklerRef = useRef<number | null>(null);
  const hideTimerRef = useRef<number | null>(null);
  const safetyTimerRef = useRef<number | null>(null);
  const activeRef = useRef(false);

  const clearTimers = () => {
    if (tricklerRef.current !== null) {
      window.clearInterval(tricklerRef.current);
      tricklerRef.current = null;
    }
    if (hideTimerRef.current !== null) {
      window.clearTimeout(hideTimerRef.current);
      hideTimerRef.current = null;
    }
    if (safetyTimerRef.current !== null) {
      window.clearTimeout(safetyTimerRef.current);
      safetyTimerRef.current = null;
    }
  };

  const finish = () => {
    if (!activeRef.current) return;
    activeRef.current = false;
    clearTimers();
    setProgress(100);
    hideTimerRef.current = window.setTimeout(() => {
      setVisible(false);
      setProgress(0);
    }, 240);
  };

  const start = () => {
    clearTimers();
    activeRef.current = true;
    setVisible(true);
    setProgress(16);

    tricklerRef.current = window.setInterval(() => {
      setProgress((prev) => {
        if (prev >= 94) return prev;
        const step = Math.max(0.8, (95 - prev) * 0.14);
        return Math.min(94, prev + step);
      });
    }, 120);

    safetyTimerRef.current = window.setTimeout(finish, 30000);
  };

  // Finish when route actually changes
  useEffect(() => {
    finish();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pathname, searchParams?.toString()]);

  // Start immediately on internal link clicks or browser history navigation
  useEffect(() => {
    const onDocumentClick = (e: MouseEvent) => {
      if (
        e.defaultPrevented ||
        e.button !== 0 ||
        e.metaKey ||
        e.ctrlKey ||
        e.shiftKey ||
        e.altKey
      ) {
        return;
      }
      const target = (e.target as HTMLElement | null)?.closest?.(
        "a[href]"
      ) as HTMLAnchorElement | null;
      if (!target) return;
      if (target.target && target.target !== "_self") return;
      if (target.hasAttribute("download")) return;

      const rawHref = target.getAttribute("href");
      if (
        !rawHref ||
        rawHref.startsWith("#") ||
        rawHref.startsWith("mailto:") ||
        rawHref.startsWith("tel:")
      ) {
        return;
      }

      try {
        const dest = new URL(target.href, window.location.href);
        if (dest.origin !== window.location.origin) return;
        const current = new URL(window.location.href);
        if (dest.pathname === current.pathname && dest.search === current.search) return;
        start();
      } catch {
        // Ignore malformed URLs
      }
    };

    const onPopState = () => start();

    document.addEventListener("click", onDocumentClick, true);
    window.addEventListener("popstate", onPopState);
    return () => {
      document.removeEventListener("click", onDocumentClick, true);
      window.removeEventListener("popstate", onPopState);
      clearTimers();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  if (!visible && progress === 0) return null;

  return (
    <div
      aria-hidden="true"
      className="fixed top-0 left-0 right-0 h-[2.5px] z-[9999] pointer-events-none"
      style={{
        opacity: visible ? 1 : 0,
        transition: "opacity 220ms cubic-bezier(0.22, 1, 0.36, 1)",
      }}
    >
      <div
        className="h-full bg-primary origin-left will-change-transform"
        style={{
          transform: `scaleX(${progress / 100}) translateZ(0)`,
          transition:
            progress === 100
              ? "transform 180ms cubic-bezier(0.22, 1, 0.36, 1)"
              : "transform 160ms linear",
        }}
      />
    </div>
  );
}
