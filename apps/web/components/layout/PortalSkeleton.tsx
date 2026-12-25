/**
 * Crisp KAVRON shimmer skeleton rendered immediately during Next.js route suspense
 * transitions so navigation never flashes blank or feels frozen.
 */
export function PortalSkeleton() {
  return (
    <div className="min-h-screen bg-canvas p-4 sm:p-6 animate-fade-in-soft">
      <div className="max-w-7xl mx-auto space-y-5">
        {/* Header row */}
        <div className="flex items-center justify-between gap-4">
          <div className="space-y-2">
            <div className="h-6 w-56 rounded-lg skeleton-bar" />
            <div className="h-3.5 w-80 max-w-[70vw] rounded-md skeleton-bar" />
          </div>
          <div className="flex items-center gap-2">
            <div className="h-9 w-24 rounded-lg skeleton-bar" />
            <div className="h-9 w-32 rounded-lg skeleton-bar" />
          </div>
        </div>

        {/* 4-column hairline KPI strip */}
        <div className="bg-surface border border-line rounded-xl grid grid-cols-2 lg:grid-cols-4 divide-y lg:divide-y-0 lg:divide-x divide-line overflow-hidden">
          {[0, 1, 2, 3].map((i) => (
            <div key={i} className="p-4 space-y-2.5">
              <div className="h-3 w-24 rounded skeleton-bar" />
              <div className="h-7 w-16 rounded-md skeleton-bar" />
              <div className="h-3 w-28 rounded skeleton-bar" />
            </div>
          ))}
        </div>

        {/* Content table card */}
        <div className="bg-surface border border-line rounded-xl overflow-hidden">
          <div className="p-4 border-b border-line flex items-center justify-between gap-3">
            <div className="h-8 w-64 max-w-[60vw] rounded-lg skeleton-bar" />
            <div className="h-8 w-28 rounded-lg skeleton-bar" />
          </div>
          <div className="divide-y divide-line">
            {[0, 1, 2, 3, 4, 5].map((row) => (
              <div key={row} className="px-4 py-3.5 flex items-center gap-4">
                <div className="h-4 w-28 rounded skeleton-bar shrink-0" />
                <div className="h-4 flex-1 rounded skeleton-bar" />
                <div className="h-5 w-20 rounded-md skeleton-bar shrink-0" />
                <div className="h-4 w-16 rounded skeleton-bar shrink-0 hidden sm:block" />
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
