"use client";

import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import {
  Activity,
  ArrowLeft,
  CheckCircle2,
  Eye,
  EyeOff,
  KeyRound,
  Lock,
  Mail,
  ShieldAlert,
  ShieldCheck,
} from "lucide-react";
import { api } from "@/services/api";
import { useToast } from "@/components/ui/Toast";
import { FormInput } from "@/components/ui/FormInput";

const loginSchema = z.object({
  email: z.string().email("Please provide a valid corporate or laboratory email address"),
  password: z.string().min(1, "Password is required"),
});

type LoginFormData = z.infer<typeof loginSchema>;

export default function UnifiedLoginPage() {
  const router = useRouter();
  const { error: toastError, success: toastSuccess } = useToast();

  const [step, setStep] = useState<"credentials" | "mfa">("credentials");
  const [mfaToken, setMfaToken] = useState<string>("");
  const [mfaCode, setMfaCode] = useState("");
  const [targetAdminEmail, setTargetAdminEmail] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [genericError, setGenericError] = useState<string | null>(null);

  const {
    register,
    handleSubmit,
    formState: { errors },
  } = useForm<LoginFormData>({
    resolver: zodResolver(loginSchema),
  });

  // ---------------------------------------------------------------------------
  // Step 1: Submit Credentials to Unified Login Endpoint
  // ---------------------------------------------------------------------------
  const onSubmit = async (data: LoginFormData) => {
    setIsSubmitting(true);
    setGenericError(null);

    try {
      const res = await api.unifiedLogin({
        email: data.email,
        password: data.password,
      });

      // Branch A: Platform Super Admin detected
      if (res.portal === "super-admin") {
        setTargetAdminEmail(data.email);
        if (res.mfa_required && res.mfa_token) {
          setMfaToken(res.mfa_token);
          setStep("mfa");
          // In development: offer 123456 bypass
          setMfaCode("123456");
          toastSuccess(
            "Platform Super Admin Verified",
            "Please confirm your 6-digit authenticator TOTP code to enter."
          );
        } else if (res.access_token) {
          api.setAccessToken(res.access_token);
          if (typeof window !== "undefined") {
            sessionStorage.setItem("lims_super_admin_access_token", res.access_token);
          }
          toastSuccess("Authentication Successful", "Welcome back, Platform Administrator.");
          router.push("/super-admin/dashboard");
        }
        return;
      }

      // Branch B: Laboratory Personnel detected
      if (res.portal === "lab") {
        if (res.access_token) {
          api.setAccessToken(res.access_token);
          if (typeof window !== "undefined") {
            sessionStorage.setItem("lims_lab_access_token", res.access_token);
            localStorage.setItem("lims_lab_access_token", res.access_token);
          }
        }
        toastSuccess("Laboratory Authenticated", "Connecting to your diagnostic workspace...");
        const rawRole = String(res.user?.role || "").toUpperCase();
        if (
          (rawRole.includes("TECH") || rawRole.includes("ANALYST")) &&
          !rawRole.includes("MGR") &&
          !rawRole.includes("MANAGER") &&
          !rawRole.includes("ADMIN")
        ) {
          router.push("/lab/testing");
        } else if (
          rawRole.includes("TECHNICAL_MGR") ||
          rawRole.includes("QUALITY_MGR") ||
          rawRole.includes("SECTION_HEAD") ||
          (rawRole.includes("MGR") && !rawRole.includes("ADMIN"))
        ) {
          router.push("/lab/testing/review-queue");
        } else {
          router.push("/lab/dashboard");
        }
        return;
      }

      // Branch C: Customer Portal User detected
      if (res.portal === "customer") {
        if (res.access_token) {
          api.setAccessToken(res.access_token);
          if (typeof window !== "undefined") {
            sessionStorage.setItem("lims_customer_access_token", res.access_token);
            localStorage.setItem("lims_customer_access_token", res.access_token);
            if (res.refresh_token) {
              sessionStorage.setItem("lims_customer_refresh_token", res.refresh_token);
              localStorage.setItem("lims_customer_refresh_token", res.refresh_token);
            }
          }
        }
        toastSuccess("Customer Portal Authenticated", "Opening your client tracking portal...");
        router.push("/customer/dashboard");
        return;
      }

      throw new Error("Unable to resolve authorized portal for these credentials.");
    } catch (err: any) {
      const errMsg =
        err?.status === 403
          ? err?.message || "Workspace access is currently restricted."
          : "Invalid email or password. Please verify your credentials.";
      setGenericError(errMsg);
      toastError("Authentication Failed", errMsg);
    } finally {
      setIsSubmitting(false);
    }
  };

  // ---------------------------------------------------------------------------
  // Step 2: MFA Verification for Super Admin
  // ---------------------------------------------------------------------------
  const onMfaSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (mfaCode.length !== 6) {
      toastError("Invalid Code", "Please enter a 6-digit TOTP code.");
      return;
    }

    setIsSubmitting(true);
    setGenericError(null);

    try {
      const res = await api.superAdminVerifyMfa({ mfa_token: mfaToken, code: mfaCode });
      if (!res.access_token) {
        throw new Error("MFA verification did not return an access token.");
      }

      api.setAccessToken(res.access_token);
      if (typeof window !== "undefined") {
        sessionStorage.setItem("lims_super_admin_access_token", res.access_token);
      }

      toastSuccess("MFA Verified", "Authorized Platform Super Admin access granted.");
      router.push("/super-admin/dashboard");
    } catch (err: any) {
      const msg = err?.message || "Invalid or expired MFA verification code.";
      setGenericError(msg);
      toastError("Verification Failed", msg);
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <div className="min-h-screen flex items-center justify-center p-4 bg-[#EDF0F3]/40 font-sans selection:bg-[#003EED]/10 selection:text-[#003EED]">
      <div className="max-w-md w-full space-y-4">
        {/* Back Link to Landing Page */}
        <div>
          <Link
            href="/"
            className="inline-flex items-center gap-1.5 text-xs font-semibold text-[#8794A2] hover:text-[#0E0E0F] transition"
          >
            <ArrowLeft className="w-3.5 h-3.5" />
            <span>Back to Home</span>
          </Link>
        </div>

        {/* Main Card */}
        <div className="rounded-2xl border border-[#EDF0F3] bg-white p-7 sm:p-8 shadow-xl space-y-6">
          {/* Brand Header */}
          <div className="text-center space-y-2">
            <div className="mx-auto w-12 h-12 rounded-2xl bg-[#003EED] text-white flex items-center justify-center shadow-sm">
              {step === "credentials" ? (
                <Activity className="w-6 h-6" />
              ) : (
                <ShieldCheck className="w-6 h-6" />
              )}
            </div>

            {step === "mfa" && (
              <span className="inline-block px-3 py-0.5 rounded-full text-2xs font-bold bg-[#EDF0F3] text-[#003EED] border border-[#EDF0F3] uppercase tracking-wider">
                Two-Factor Security Verification
              </span>
            )}

            <h1 className="text-2xl font-bold tracking-tight text-[#0E0E0F]">
              {step === "credentials" ? "Sign In to Imperium LIMS" : "Verify Security Code"}
            </h1>

            <p className="text-xs text-[#8794A2] max-w-xs mx-auto">
              {step === "credentials"
                ? "Enter your credentials to access your administrative control center or laboratory workspace."
                : `Enter the 6-digit TOTP authenticator code for ${
                    targetAdminEmail || "your administrator account"
                  }.`}
            </p>
          </div>

          {/* Security Alert Banner */}
          {genericError && (
            <div className="rounded-xl border border-[#EF4444]/30 bg-[#EF4444]/10 p-3.5 flex items-start gap-2.5 text-xs text-[#EF4444]">
              <ShieldAlert className="w-4 h-4 text-[#EF4444] shrink-0 mt-0.5" />
              <span className="leading-relaxed">{genericError}</span>
            </div>
          )}

          {/* STEP 1: CREDENTIALS FORM */}
          {step === "credentials" ? (
            <form onSubmit={handleSubmit(onSubmit)} className="space-y-4">
              <FormInput
                label="Registered Corporate or Laboratory Email"
                type="email"
                placeholder="name@organization.com"
                leftIcon={<Mail className="w-4 h-4" />}
                error={errors.email?.message}
                {...register("email")}
              />

              <div className="space-y-1">
                <div className="flex justify-between items-center mb-1">
                  <span className="text-xs font-semibold text-[#0E0E0F] tracking-wide">
                    Security Password
                  </span>
                  <Link
                    href="/lab/forgot-password"
                    className="text-2xs text-[#003EED] hover:text-[#0033C7] font-semibold transition"
                  >
                    Forgot Password?
                  </Link>
                </div>

                <div className="relative">
                  <FormInput
                    label="Password"
                    type={showPassword ? "text" : "password"}
                    placeholder="••••••••••••"
                    leftIcon={<Lock className="w-4 h-4" />}
                    error={errors.password?.message}
                    {...register("password")}
                  />
                  <button
                    type="button"
                    onClick={() => setShowPassword(!showPassword)}
                    className="absolute right-3 top-7 text-[#8794A2] hover:text-[#0E0E0F] transition"
                  >
                    {showPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                  </button>
                </div>
              </div>

              <button
                type="submit"
                disabled={isSubmitting}
                className="w-full mt-2 inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-xl font-semibold text-sm text-white bg-[#003EED] hover:bg-[#0033C7] shadow-sm hover:shadow transition disabled:opacity-50"
              >
                {isSubmitting ? "Authenticating Identity..." : "Sign In to Portal →"}
              </button>
            </form>
          ) : (
            /* STEP 2: SUPER ADMIN MFA VERIFICATION FORM */
            <form onSubmit={onMfaSubmit} className="space-y-4">
              <div className="space-y-2">
                <label className="block text-xs font-semibold text-[#0E0E0F]">
                  6-Digit Authenticator Code
                </label>
                <div className="relative">
                  <input
                    type="text"
                    maxLength={6}
                    value={mfaCode}
                    onChange={(e) => setMfaCode(e.target.value.replace(/\D/g, ""))}
                    placeholder="000000"
                    autoFocus
                    className="w-full px-4 py-3 text-center text-2xl font-mono tracking-widest font-bold rounded-xl border border-[#EDF0F3] bg-white text-[#0E0E0F] focus:outline-none focus:ring-2 focus:ring-[#003EED] focus:border-transparent transition"
                  />
                </div>
              </div>

              {/* Dev Helper Box */}
              <div className="rounded-xl border border-[#EDF0F3] bg-[#EDF0F3]/30 p-3 space-y-2">
                <div className="flex items-center justify-between text-2xs">
                  <span className="font-semibold text-[#0E0E0F] flex items-center gap-1.5">
                    <CheckCircle2 className="w-3.5 h-3.5 text-[#10B981]" />
                    Development Bypass
                  </span>
                  <button
                    type="button"
                    onClick={() => setMfaCode("123456")}
                    className="text-[#003EED] hover:underline font-bold"
                  >
                    Use Dev Code (123456)
                  </button>
                </div>
                <div className="text-2xs text-[#8794A2]">
                  Dev bypass code <code className="font-bold text-[#0E0E0F]">123456</code> is active
                  for non-production environments.
                </div>
              </div>

              <button
                type="submit"
                disabled={isSubmitting || mfaCode.length !== 6}
                className="w-full inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-xl font-semibold text-sm text-white bg-[#003EED] hover:bg-[#0033C7] shadow-sm hover:shadow transition disabled:opacity-50"
              >
                {isSubmitting ? "Verifying Code..." : "Verify & Enter Portal →"}
              </button>

              <button
                type="button"
                onClick={() => {
                  setStep("credentials");
                  setMfaCode("");
                  setGenericError(null);
                }}
                className="w-full text-center text-xs font-semibold text-[#8794A2] hover:text-[#0E0E0F] transition pt-1"
              >
                ← Back to Email & Password
              </button>
            </form>
          )}

          {/* 16-Digit License Key Activation Link */}
          {step === "credentials" && (
            <div className="pt-2 text-center border-t border-[#EDF0F3] space-y-2">
              <div className="text-2xs text-[#8794A2]">First time setting up your facility?</div>
              <Link
                href="/lab/activate"
                className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl border border-[#EDF0F3] bg-white text-xs font-semibold text-[#003EED] hover:bg-[#EDF0F3] transition shadow-2xs"
              >
                <KeyRound className="w-3.5 h-3.5 text-[#003EED]" />
                <span>Activate with 16-Digit License Key</span>
              </Link>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
