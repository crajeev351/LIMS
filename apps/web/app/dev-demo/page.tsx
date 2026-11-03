"use client";

import { useState } from "react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation } from "@tanstack/react-query";
import { z } from "zod";
import { AlertCircle, CheckCircle2, Send, RotateCcw } from "lucide-react";
import Link from "next/link";
import { env } from "@/lib/env";

const demoSchema = z.object({
  fullName: z.string().min(2, "Full name must be at least 2 characters long"),
  email: z.string().email("Please enter a valid email address"),
  role: z.enum(["technician", "pathologist", "administrator"], {
    errorMap: () => ({ message: "Please select a valid role" }),
  }),
  comments: z.string().max(200, "Comments cannot exceed 200 characters").optional(),
});

type DemoFormData = z.infer<typeof demoSchema>;

export default function DevDemoPage() {
  const [submittedData, setSubmittedData] = useState<DemoFormData | null>(null);

  const {
    register,
    handleSubmit,
    reset,
    formState: { errors, isValid },
  } = useForm<DemoFormData>({
    resolver: zodResolver(demoSchema),
    mode: "onChange",
  });

  const mutation = useMutation({
    mutationFn: async (data: DemoFormData) => {
      // Harmless dev simulation representing a TanStack Query mutation
      await new Promise((resolve) => setTimeout(resolve, 600));
      return { success: true, timestamp: new Date().toISOString(), payload: data };
    },
    onSuccess: (result) => {
      setSubmittedData(result.payload);
    },
  });

  const onSubmit = (data: DemoFormData) => {
    mutation.mutate(data);
  };

  const handleReset = () => {
    reset();
    setSubmittedData(null);
    mutation.reset();
  };

  return (
    <div className="max-w-xl mx-auto space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-xl font-bold text-slate-900">Developer Verification Form</h1>
          <p className="text-xs text-slate-500 mt-1">
            Validating React Hook Form + Zod resolver + TanStack Query provider integration.
          </p>
        </div>
        <Link
          href="/"
          className="text-xs text-slate-600 hover:text-slate-900 bg-white border border-slate-200 px-3 py-1.5 rounded-lg"
        >
          &larr; Back
        </Link>
      </div>

      {/* Dev-Only Notice Banner */}
      <div className="bg-amber-50 border border-amber-200 rounded-lg p-3 text-xs text-amber-800 flex items-start gap-2">
        <AlertCircle className="w-4 h-4 text-amber-600 shrink-0 mt-0.5" />
        <span>
          <strong>Notice:</strong> This route is for architectural verification only (
          {env.NEXT_PUBLIC_APP_ENV} mode). It will be retired when business modules are introduced.
        </span>
      </div>

      {/* Form Card */}
      <div className="bg-white border border-slate-200 rounded-xl p-6 shadow-sm">
        <form onSubmit={handleSubmit(onSubmit)} className="space-y-4">
          {/* Full Name */}
          <div>
            <label htmlFor="fullName" className="block text-xs font-semibold text-slate-700 mb-1">
              Full Name
            </label>
            <input
              id="fullName"
              type="text"
              {...register("fullName")}
              placeholder="Dr. Jane Doe"
              className={`w-full text-sm px-3 py-2 rounded-lg border ${
                errors.fullName ? "border-rose-300 bg-rose-50/50" : "border-slate-300"
              } focus:outline-none focus:ring-2 focus:ring-primary-500`}
            />
            {errors.fullName && (
              <p className="text-xs text-rose-600 mt-1">{errors.fullName.message}</p>
            )}
          </div>

          {/* Email */}
          <div>
            <label htmlFor="email" className="block text-xs font-semibold text-slate-700 mb-1">
              Email Address
            </label>
            <input
              id="email"
              type="email"
              {...register("email")}
              placeholder="jane.doe@diagnostics.internal"
              className={`w-full text-sm px-3 py-2 rounded-lg border ${
                errors.email ? "border-rose-300 bg-rose-50/50" : "border-slate-300"
              } focus:outline-none focus:ring-2 focus:ring-primary-500`}
            />
            {errors.email && <p className="text-xs text-rose-600 mt-1">{errors.email.message}</p>}
          </div>

          {/* Role */}
          <div>
            <label htmlFor="role" className="block text-xs font-semibold text-slate-700 mb-1">
              Laboratory Role
            </label>
            <select
              id="role"
              {...register("role")}
              className={`w-full text-sm px-3 py-2 rounded-lg border ${
                errors.role ? "border-rose-300 bg-rose-50/50" : "border-slate-300"
              } focus:outline-none focus:ring-2 focus:ring-primary-500 bg-white`}
            >
              <option value="">Select a role...</option>
              <option value="technician">Laboratory Technician</option>
              <option value="pathologist">Consultant Pathologist</option>
              <option value="administrator">Lab Administrator</option>
            </select>
            {errors.role && <p className="text-xs text-rose-600 mt-1">{errors.role.message}</p>}
          </div>

          {/* Optional Comments */}
          <div>
            <label htmlFor="comments" className="block text-xs font-semibold text-slate-700 mb-1">
              Comments (Optional)
            </label>
            <textarea
              id="comments"
              rows={2}
              {...register("comments")}
              placeholder="Verification notes..."
              className="w-full text-sm px-3 py-2 rounded-lg border border-slate-300 focus:outline-none focus:ring-2 focus:ring-primary-500"
            />
            {errors.comments && (
              <p className="text-xs text-rose-600 mt-1">{errors.comments.message}</p>
            )}
          </div>

          {/* Actions */}
          <div className="flex items-center justify-end gap-3 pt-2">
            <button
              type="button"
              onClick={handleReset}
              className="inline-flex items-center gap-1.5 px-3 py-2 text-xs font-medium text-slate-600 hover:text-slate-900 border border-slate-200 rounded-lg hover:bg-slate-50 transition"
            >
              <RotateCcw className="w-3.5 h-3.5" />
              Reset
            </button>
            <button
              type="submit"
              disabled={!isValid || mutation.isPending}
              className="inline-flex items-center gap-1.5 px-4 py-2 text-xs font-medium text-white bg-primary-600 rounded-lg hover:bg-primary-700 disabled:opacity-50 disabled:cursor-not-allowed transition"
            >
              <Send className="w-3.5 h-3.5" />
              {mutation.isPending ? "Submitting..." : "Submit Form"}
            </button>
          </div>
        </form>

        {/* Success Output Feedback */}
        {submittedData && (
          <div className="mt-6 p-4 rounded-lg bg-emerald-50 border border-emerald-200 text-xs text-emerald-900">
            <div className="flex items-center gap-1.5 font-semibold mb-2">
              <CheckCircle2 className="w-4 h-4 text-emerald-600" />
              <span>Mutation Executed Successfully</span>
            </div>
            <pre className="bg-white/80 p-2.5 rounded font-mono text-[11px] overflow-auto">
              {JSON.stringify(submittedData, null, 2)}
            </pre>
          </div>
        )}
      </div>
    </div>
  );
}
