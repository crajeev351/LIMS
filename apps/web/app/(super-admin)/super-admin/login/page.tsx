"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { Activity, KeyRound, Lock, Mail, ShieldCheck } from "lucide-react";
import { useSuperAdminAuth } from "@/modules/auth/SuperAdminAuthProvider";
import { useToast } from "@/components/ui/Toast";
import { FormInput } from "@/components/ui/FormInput";

const loginSchema = z.object({
  email: z.string().email("Please provide a valid corporate email address"),
  password: z.string().min(8, "Password must be at least 8 characters"),
});

type LoginFormData = z.infer<typeof loginSchema>;

export default function SuperAdminLoginPage() {
  const router = useRouter();
  const { login, verifyMfa } = useSuperAdminAuth();
  const { error: toastError, success: toastSuccess } = useToast();

  const [step, setStep] = useState<"credentials" | "mfa">("credentials");
  const [mfaToken, setMfaToken] = useState<string>("");
  const [mfaCode, setMfaCode] = useState("");
  const [isSubmitting, setIsSubmitting] = useState(false);

  const {
    register,
    handleSubmit,
    formState: { errors },
  } = useForm<LoginFormData>({
    resolver: zodResolver(loginSchema),
  });

  const onCredentialsSubmit = async (data: LoginFormData) => {
    setIsSubmitting(true);
    try {
      const res = await login(data);
      if (res.mfaRequired && res.mfaToken) {
        setMfaToken(res.mfaToken);
        setStep("mfa");
        toastSuccess("Credentials Verified", "Please provide your 6-digit MFA authenticator code.");
      } else {
        toastSuccess("Authentication Successful", "Welcome back, Platform Administrator.");
        router.push("/super-admin/dashboard");
      }
    } catch (err: any) {
      toastError("Login Failed", err?.message || "Invalid administrative credentials");
    } finally {
      setIsSubmitting(false);
    }
  };

  const onMfaSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (mfaCode.length !== 6) {
      toastError("Invalid Code", "Please enter a 6-digit TOTP code.");
      return;
    }
    setIsSubmitting(true);
    try {
      await verifyMfa({ mfaToken, code: mfaCode });
      toastSuccess("MFA Verified", "Authorized access granted.");
      router.push("/super-admin/dashboard");
    } catch (err: any) {
      toastError("Verification Failed", err?.message || "Invalid or expired MFA code");
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <div className="min-h-screen flex items-center justify-center p-4 bg-slate-50 font-sans">
      <div className="max-w-md w-full rounded-2xl border border-slate-200/80 bg-white/95 p-8 shadow-xl backdrop-blur-xl space-y-6">
        {/* Brand Header */}
        <div className="text-center space-y-2">
          <div className="mx-auto w-12 h-12 rounded-2xl bg-gradient-to-br from-primary-600 to-primary-700 text-white flex items-center justify-center shadow-md shadow-primary-500/20">
            <Activity className="w-6 h-6" />
          </div>
          <span className="inline-block px-2.5 py-0.5 rounded-full text-2xs font-bold bg-primary-50 text-primary-700 border border-primary-200 uppercase tracking-wider">
            Super Admin Portal
          </span>
          <h2 className="text-2xl font-bold tracking-tight text-slate-900">
            Platform Control Center
          </h2>
          <p className="text-xs text-slate-500">
            {step === "credentials"
              ? "Sign in with your authorized platform credentials"
              : "Enter the 6-digit TOTP code from your authenticator app"}
          </p>
        </div>

        {/* Step 1: Credentials Form */}
        {step === "credentials" ? (
          <form onSubmit={handleSubmit(onCredentialsSubmit)} className="space-y-4">
            <FormInput
              label="Corporate Email"
              type="email"
              placeholder="admin@imperium.local"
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
              className="w-full mt-2 inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-xl font-semibold text-sm text-white bg-primary-600 hover:bg-primary-700 shadow-sm transition disabled:opacity-50"
            >
              {isSubmitting ? "Authenticating..." : "Sign In to Portal"}
            </button>
          </form>
        ) : (
          /* Step 2: MFA Code Verification */
          <form onSubmit={onMfaSubmit} className="space-y-4">
            <div className="space-y-1.5">
              <label className="block text-xs font-semibold text-slate-700 uppercase tracking-wider">
                6-Digit Authenticator Code
              </label>
              <div className="relative">
                <div className="absolute inset-y-0 left-0 pl-3 flex items-center pointer-events-none text-slate-400">
                  <KeyRound className="w-4 h-4" />
                </div>
                <input
                  type="text"
                  maxLength={6}
                  value={mfaCode}
                  onChange={(e) => setMfaCode(e.target.value.replace(/\D/g, ""))}
                  placeholder="000000"
                  autoFocus
                  className="w-full tracking-widest text-center font-mono text-lg font-bold rounded-lg border border-slate-200 bg-white px-3.5 py-2.5 text-slate-900 focus:border-primary-500 focus:outline-none focus:ring-2 focus:ring-primary-500/20"
                />
              </div>
            </div>

            <button
              type="submit"
              disabled={isSubmitting || mfaCode.length !== 6}
              className="w-full mt-2 inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-xl font-semibold text-sm text-white bg-primary-600 hover:bg-primary-700 shadow-sm transition disabled:opacity-50"
            >
              <ShieldCheck className="w-4 h-4" />
              <span>{isSubmitting ? "Verifying..." : "Verify & Sign In"}</span>
            </button>

            <button
              type="button"
              onClick={() => {
                setStep("credentials");
                setMfaCode("");
              }}
              className="w-full text-center text-xs text-slate-500 hover:text-slate-800 transition"
            >
              Back to email login
            </button>
          </form>
        )}
      </div>
    </div>
  );
}
