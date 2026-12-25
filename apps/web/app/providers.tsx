"use client";

import { keepPreviousData, QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { Suspense, useState, type ReactNode } from "react";
import { ToastProvider } from "@/components/ui/Toast";
import { RouteProgressBar } from "@/components/layout/RouteProgressBar";

/**
 * Root client provider wrapping TanStack Query, instant Route Progress Bar,
 * and Global Toast notification system.
 */
export function Providers({ children }: { children: ReactNode }) {
  const [queryClient] = useState(
    () =>
      new QueryClient({
        defaultOptions: {
          queries: {
            staleTime: 2 * 60 * 1000,
            gcTime: 15 * 60 * 1000,
            retry: 1,
            refetchOnWindowFocus: false,
            refetchOnReconnect: false,
            // Keeps previous rows/cards visible while new filter/page data fetches — zero choppy flashes
            placeholderData: keepPreviousData,
          },
        },
      })
  );

  return (
    <QueryClientProvider client={queryClient}>
      <Suspense fallback={null}>
        <RouteProgressBar />
      </Suspense>
      <ToastProvider>{children}</ToastProvider>
    </QueryClientProvider>
  );
}
