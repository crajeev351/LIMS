"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { FlaskConical, Lock, Mail } from "lucide-react";
import { useLabAuth } from "@/modules/auth/LabAuthProvider";
import { useToast } from "@/components/ui/Toast";
import { FormInput } from "@/components/ui/FormInput";

const labLoginSchema = z.object({
  email: z.string().email("Please provide a valid registered email address"),
  password: z.string().min(8, "Password must be at least 8 characters"),
});

type LabLoginFormData = z.infer<typeof labLoginSchema>;

export default function LabLoginPage() {
  const router = useRouter();
  const { login } = useLabAuth();
  const { error: toastError, success: toastSuccess } = useToast();
  const [isSubmitting, setIsSubmitting] = useState(false);

  const {
    register,
    handleSubmit,
    formState: { errors },
  } = useForm<LabLoginFormData>({
    resolver: zodResolver(labLoginSchema),
  });

  const onSubmit = async (data: LabLoginFormData) => {
    setIsSubmitting(true);
    try {
      await login(data);
      toastSuccess("Login Successful", "Redirecting to your laboratory workspace...");
      router.push("/lab/dashboard");
    } catch (err: any) {
      toastError("Authentication Failed", err?.message || "Invalid email or password");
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

          <FormInput
            label="Password"
            type="password"
            placeholder="••••••••••••"
            leftIcon={<Lock className="w-4 h-4" />}
            error={errors.password?.message}
            {...register("password")}
          />

          <button
            type="submit"
            disabled={isSubmitting}
            className="w-full mt-2 inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-xl font-semibold text-sm text-white bg-teal-700 hover:bg-teal-800 shadow-sm transition disabled:opacity-50"
          >
            {isSubmitting ? "Authenticating..." : "Sign In to Laboratory"}
          </button>
        </form>

        <div className="pt-2 text-center text-2xs text-slate-400">
          First time activating your laboratory? Have your 16-digit license key ready.
        </div>
      </div>
    </div>
  );
}
