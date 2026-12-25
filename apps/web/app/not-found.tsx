import Link from "next/link";
import { FileQuestion, ArrowLeft } from "lucide-react";

export default function NotFound() {
  return (
    <div className="flex flex-col items-center justify-center min-h-[60vh] p-6 text-center">
      <div className="w-12 h-12 rounded-full bg-surface-muted text-ink-muted flex items-center justify-center mb-4">
        <FileQuestion className="w-6 h-6" />
      </div>
      <h2 className="text-xl font-semibold text-ink mb-2">Page Not Found</h2>
      <p className="text-sm text-ink-muted max-w-md mb-6">
        The requested resource could not be found or you may not have authorization to view it.
      </p>
      <Link
        href="/"
        className="inline-flex items-center gap-2 px-4 py-2 text-sm font-medium text-ink-muted bg-white border border-line-strong rounded-lg hover:bg-surface-subtle transition"
      >
        <ArrowLeft className="w-4 h-4" />
        Return to Home
      </Link>
    </div>
  );
}
