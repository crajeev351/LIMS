"use client";

import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { FlaskConical, KeyRound, Lock, Mail, ShieldAlert } from "lucide-react";
import { useLabAuth } from "@/modules/auth/LabAuthProvider";
import { useToast } from "@/components/ui/Toast";
import { FormInput } from "@/components/ui/FormInput";

const labLoginSchema = z.object({
  email: z.string().email("Please provide a valid registered email address"),
  password: z.string().min(1, "Password is required"),
});

type LabLoginFormData = z.infer<typeof labLoginSchema>;

export default function LabLoginPage() {
  const router = useRouter();
  const { login } = useLabAuth();
  const { error: toastError, success: toastSuccess } = useToast();
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [genericError, setGenericError] = useState<string | null>(null);

  const {
    register,
    handleSubmit,
    formState: { errors },
  } = useForm<LabLoginFormData>({
    resolver: zodResolver(labLoginSchema),
  });

  const onSubmit = async (data: LabLoginFormData) => {
    setIsSubmitting(true);
    setGenericError(null);
    try {
      await login(data);
      toastSuccess("Login Successful", "Redirecting to your laboratory workspace...");
      router.push("/lab/dashboard");
    } catch (err: any) {
      // SECURITY MANDATE: Generic error response
      const errMsg =
        err?.status === 403
          ? err?.message || "Laboratory access is currently restricted."
          : "Invalid email or password. Please verify your credentials.";
      setGenericError(errMsg);
      toastError("Authentication Failed", errMsg);
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <div className="min-h-screen flex items-center justify-center p-4 bg-slate-50 font-sans">
      <div className="max-w-md w-full rounded-2xl border border-slate-200/80 bg-white/95 p-8 shadow-xl backdrop-blur-xl space-y-6">
        {/* Brand Header */}
        <div className="text-center space-y-2">
          <div className="mx-auto w-12 h-12 rounded-2xl bg-gradient-to-br from-clinical-teal to-teal-700 text-white flex items-center justify-center shadow-md shadow-teal-500/20">
            <FlaskConical className="w-6 h-6" />
          </div>
          <span className="inline-block px-2.5 py-0.5 rounded-full text-2xs font-bold bg-teal-50 text-teal-800 border border-teal-200 uppercase tracking-wider">
            Laboratory Portal
          </span>
          <h2 className="text-2xl font-bold tracking-tight text-slate-900">
            Sign In to Laboratory
          </h2>
          <p className="text-xs text-slate-500">
            Access your diagnostic laboratory workspace and patient records
          </p>
        </div>

        {/* Error Alert */}
        {genericError && (
          <div className="rounded-xl border border-rose-200 bg-rose-50/80 p-3.5 flex items-start gap-2.5 text-xs text-rose-800">
            <ShieldAlert className="w-4 h-4 text-rose-600 shrink-0 mt-0.5" />
            <span className="leading-relaxed">{genericError}</span>
          </div>
        )}

        {/* Login Form */}
        <form onSubmit={handleSubmit(onSubmit)} className="space-y-4">
          <FormInput
            label="Registered Administrator / User Email"
            type="email"
            placeholder="director@pathologylab.in"
            leftIcon={<Mail className="w-4 h-4" />}
            error={errors.email?.message}
            {...register("email")}
          />

          <div className="relative space-y-1">
            <div className="flex justify-between items-center mb-1">
              <span className="text-xs font-semibold text-slate-700 tracking-wide">
                Security Password
              </span>
              <Link
                href="/lab/forgot-password"
                className="text-2xs text-teal-700 hover:text-teal-800 font-semibold transition"
              >
                Forgot Password?
              </Link>
            </div>
            <FormInput
              label="Password"
              type="password"
              placeholder="••••••••••••"
              leftIcon={<Lock className="w-4 h-4" />}
              error={errors.password?.message}
              {...register("password")}
            />
          </div>

          <button
            type="submit"
            disabled={isSubmitting}
            className="w-full mt-2 inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-xl font-semibold text-sm text-white bg-teal-700 hover:bg-teal-800 shadow-sm transition disabled:opacity-50"
          >
            {isSubmitting ? "Authenticating..." : "Sign In to Laboratory"}
          </button>
        </form>

        {/* Activation Link */}
        <div className="pt-4 text-center border-t border-slate-100 space-y-2">
          <div className="text-2xs text-slate-500">First time setting up your facility?</div>
          <Link
            href="/lab/activate"
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-teal-200 bg-teal-50/60 text-xs font-semibold text-teal-800 hover:bg-teal-100/70 transition shadow-2xs"
          >
            <KeyRound className="w-3.5 h-3.5 text-teal-600" />
            <span>Activate with 16-Digit License Key</span>
          </Link>
        </div>
      </div>
    </div>
  );
}
