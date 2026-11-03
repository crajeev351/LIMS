import { LoadingSpinner } from "@/components/feedback/LoadingSpinner";

export default function Loading() {
  return (
    <div className="flex flex-col items-center justify-center min-h-[50vh] p-8">
      <LoadingSpinner size="lg" />
      <p className="mt-4 text-sm font-medium text-slate-500">Loading resources...</p>
    </div>
  );
}
