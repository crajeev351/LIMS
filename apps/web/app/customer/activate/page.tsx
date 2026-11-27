"use client";

import { Suspense, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import {
  AlertCircle,
  Building2,
  CheckCircle2,
  Eye,
  EyeOff,
  KeyRound,
  Lock,
  ShieldCheck,
  User,
} from "lucide-react";
import {
  evaluatePasswordCriteria,
  PasswordStrengthMeter,
} from "@/components/lab/PasswordStrengthMeter";
import { api } from "@/services/api";

interface CustomerInviteInspection {
  invitation_id: string;
  email: string;
  contact_name: string;
  customer_name: string;
  customer_code: string;
  laboratory_name: string;
  invitation_type: "ONBOARDING" | "PASSWORD_RESET";
  personal_message?: string | null;
  expires_at: string;
}

interface CustomerTokenResponse {
  portal: "customer";
  access_token: string;
  refresh_token: string;
  token_type: string;
  expires_in: number;
  user: {
    id: string;
    email: string;
    contact_name: string;
    customer_id: string;
    customer_code: string;
    customer_name: string;
    laboratory_name: string;
  };
}

function CustomerActivateContent() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const token = searchParams.get("token");

  const [invite, setInvite] = useState<CustomerInviteInspection | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);

  const [contactName, setContactName] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [showConfirmPassword, setShowConfirmPassword] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [isActivated, setIsActivated] = useState(false);

  useEffect(() => {
    async function inspectLink() {
      if (!token) {
        setLoadError("Missing activation token. Please open the full setup link from your email.");
        setIsLoading(false);
        return;
      }

      try {
        setIsLoading(true);
        const data = (await api.get(
          `/api/v1/customer-portal/invitations/inspect?token=${encodeURIComponent(token)}`
        )) as CustomerInviteInspection;
        setInvite(data);
        setContactName(data.contact_name || "");
      } catch (err: any) {
        setLoadError(
          err?.message || "This customer setup link is invalid, expired, or has already been used."
        );
      } finally {
        setIsLoading(false);
      }
    }
    inspectLink();
  }, [token]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!token || !invite) return;

    const criteria = evaluatePasswordCriteria(password);
    if (!criteria.isValid) {
      setFormError(
        "Password must be 12-128 characters with uppercase, lowercase, a digit, and a special character."
      );
      return;
    }
    if (password !== confirmPassword) {
      setFormError("Passwords do not match. Please confirm your chosen password.");
      return;
    }

    try {
      setIsSubmitting(true);
      setFormError(null);

      const res = (await api.post("/api/v1/customer-portal/invitations/accept", {
        token,
        contact_name: contactName.trim() || undefined,
        password,
      })) as CustomerTokenResponse;

      if (typeof window !== "undefined") {
        sessionStorage.setItem("lims_customer_access_token", res.access_token);
        localStorage.setItem("lims_customer_access_token", res.access_token);
        if (res.refresh_token) {
          sessionStorage.setItem("lims_customer_refresh_token", res.refresh_token);
          localStorage.setItem("lims_customer_refresh_token", res.refresh_token);
        }
      }
      api.setAccessToken(res.access_token);

      setIsActivated(true);
      setTimeout(() => {
        router.push("/customer/dashboard");
      }, 1800);
    } catch (err: any) {
      setFormError(err?.message || "Unable to activate customer portal access.");
    } finally {
      setIsSubmitting(false);
    }
  };

  if (isLoading) {
    return (
      <div className="min-h-screen bg-[#EDF0F3]/40 flex flex-col justify-center py-12 px-4">
        <div className="max-w-md w-full mx-auto text-center space-y-3">
          <div className="w-10 h-10 border-4 border-[#003EED] border-t-transparent rounded-full animate-spin mx-auto" />
          <h2 className="text-base font-bold text-[#0E0E0F]">Verifying Secure Setup Link...</h2>
          <p className="text-xs text-[#8794A2]">
            Validating single-use cryptographic token with your testing laboratory.
          </p>
        </div>
      </div>
    );
  }

  if (loadError || !invite) {
    return (
      <div className="min-h-screen bg-[#EDF0F3]/40 flex flex-col justify-center py-12 px-4">
        <div className="max-w-md w-full mx-auto bg-white p-8 rounded-2xl border border-[#EDF0F3] shadow-sm text-center space-y-4">
          <div className="w-12 h-12 rounded-full bg-rose-50 text-rose-600 flex items-center justify-center mx-auto">
            <AlertCircle className="w-6 h-6" />
          </div>
          <h2 className="text-lg font-bold text-[#0E0E0F]">Invalid or Expired Link</h2>
          <p className="text-xs text-[#8794A2] leading-relaxed">{loadError}</p>
          <p className="text-xs text-slate-600 bg-slate-50 border border-slate-200 rounded-xl p-3 text-left">
            <strong>Need a fresh link?</strong> If multiple invitations were dispatched, only the
            newest link stays active. Contact your laboratory administrator to click{" "}
            <strong>Send Login</strong> in the Customer Directory for a fresh link.
          </p>
          <div className="pt-2 flex flex-col gap-2">
            <Link
              href="/customer/login"
              className="inline-flex justify-center w-full px-4 py-2.5 text-xs font-bold text-white bg-[#003EED] rounded-xl hover:bg-[#0032C2] transition"
            >
              Already Activated? Sign In
            </Link>
          </div>
        </div>
      </div>
    );
  }

  if (isActivated) {
    return (
      <div className="min-h-screen bg-[#EDF0F3]/40 flex flex-col justify-center py-12 px-4">
        <div className="max-w-md w-full mx-auto bg-white p-8 rounded-2xl border border-[#EDF0F3] shadow-sm text-center space-y-4">
          <div className="w-14 h-14 rounded-full bg-emerald-50 text-emerald-600 flex items-center justify-center mx-auto">
            <CheckCircle2 className="w-8 h-8" />
          </div>
          <h2 className="text-lg font-bold text-[#0E0E0F]">Customer Portal Account Activated</h2>
          <p className="text-xs text-[#8794A2]">
            Your password has been saved securely. Redirecting you to the Customer Portal for{" "}
            <strong className="text-[#0E0E0F]">{invite.customer_name}</strong>...
          </p>
          <Link
            href="/customer/dashboard"
            className="inline-flex justify-center w-full px-4 py-2.5 text-xs font-bold text-white bg-[#003EED] rounded-xl hover:bg-[#0032C2]"
          >
            Enter Customer Portal Now
          </Link>
        </div>
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-[#EDF0F3]/40 flex flex-col justify-center py-10 px-4">
      <div className="max-w-md w-full mx-auto space-y-5">
        <div className="text-center space-y-1.5">
          <div className="w-11 h-11 rounded-2xl bg-[#003EED] text-white flex items-center justify-center mx-auto shadow-sm">
            <ShieldCheck className="w-6 h-6" />
          </div>
          <h1 className="text-xl font-bold text-[#0E0E0F] tracking-tight">
            {invite.invitation_type === "PASSWORD_RESET"
              ? "Reset Customer Portal Password"
              : "Set Up Your Customer Portal Login"}
          </h1>
          <p className="text-xs text-[#8794A2]">
            Issued by <strong className="text-[#0E0E0F]">{invite.laboratory_name}</strong>
          </p>
        </div>

        <div className="bg-white rounded-2xl border border-[#EDF0F3] shadow-sm p-6 space-y-5">
          {/* Organization Summary Card */}
          <div className="bg-blue-50/70 border border-blue-200/80 rounded-xl p-3.5 space-y-1">
            <div className="flex items-center justify-between">
              <span className="text-xs font-bold text-[#003EED] flex items-center gap-1.5">
                <Building2 className="w-3.5 h-3.5" />
                {invite.customer_name}
              </span>
              <span className="font-mono text-[10px] font-bold px-2 py-0.5 rounded bg-white text-[#003EED] border border-blue-200">
                {invite.customer_code}
              </span>
            </div>
            <p className="text-[11px] text-slate-600">
              Account Email: <span className="font-semibold text-slate-900">{invite.email}</span>
            </p>
            {invite.personal_message && (
              <p className="text-[11px] italic text-slate-600 pt-1 border-t border-blue-200/60 mt-1">
                &ldquo;{invite.personal_message}&rdquo;
              </p>
            )}
          </div>

          {formError && (
            <div className="bg-rose-50 border border-rose-200 text-rose-700 px-3.5 py-2.5 rounded-xl text-xs font-medium flex items-start gap-2">
              <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />
              <span>{formError}</span>
            </div>
          )}

          <form onSubmit={handleSubmit} className="space-y-4">
            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">
                Authorized Contact Name
              </label>
              <div className="relative">
                <User className="w-4 h-4 text-slate-400 absolute left-3 top-3" />
                <input
                  type="text"
                  value={contactName}
                  onChange={(e) => setContactName(e.target.value)}
                  placeholder="Your full name"
                  className="w-full pl-9 pr-3 py-2.5 text-sm border border-slate-300 rounded-xl focus:outline-none focus:ring-2 focus:ring-[#003EED]/25 focus:border-[#003EED]"
                  required
                />
              </div>
            </div>

            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">
                Create Strong Password <span className="text-rose-500">*</span>
              </label>
              <div className="relative">
                <Lock className="w-4 h-4 text-slate-400 absolute left-3 top-3" />
                <input
                  type={showPassword ? "text" : "password"}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="Minimum 12 characters"
                  className="w-full pl-9 pr-10 py-2.5 text-sm border border-slate-300 rounded-xl focus:outline-none focus:ring-2 focus:ring-[#003EED]/25 focus:border-[#003EED]"
                  required
                />
                <button
                  type="button"
                  onClick={() => setShowPassword((prev) => !prev)}
                  className="absolute right-3 top-3 text-slate-400 hover:text-slate-700"
                  aria-label="Toggle password visibility"
                >
                  {showPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                </button>
              </div>
            </div>

            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">
                Confirm Password <span className="text-rose-500">*</span>
              </label>
              <div className="relative">
                <KeyRound className="w-4 h-4 text-slate-400 absolute left-3 top-3" />
                <input
                  type={showConfirmPassword ? "text" : "password"}
                  value={confirmPassword}
                  onChange={(e) => setConfirmPassword(e.target.value)}
                  placeholder="Re-enter password"
                  className="w-full pl-9 pr-10 py-2.5 text-sm border border-slate-300 rounded-xl focus:outline-none focus:ring-2 focus:ring-[#003EED]/25 focus:border-[#003EED]"
                  required
                />
                <button
                  type="button"
                  onClick={() => setShowConfirmPassword((prev) => !prev)}
                  className="absolute right-3 top-3 text-slate-400 hover:text-slate-700"
                  aria-label="Toggle confirm password visibility"
                >
                  {showConfirmPassword ? (
                    <EyeOff className="w-4 h-4" />
                  ) : (
                    <Eye className="w-4 h-4" />
                  )}
                </button>
              </div>
            </div>

            <PasswordStrengthMeter password={password} confirmPassword={confirmPassword} />

            <button
              type="submit"
              disabled={isSubmitting}
              className="w-full py-2.5 px-4 rounded-xl bg-[#003EED] text-white text-xs font-bold hover:bg-[#0032C2] transition-colors shadow-sm disabled:opacity-60"
            >
              {isSubmitting
                ? "Activating Secure Access..."
                : "Create Password & Enter Customer Portal"}
            </button>
          </form>

          <p className="text-[11px] text-center text-[#8794A2]">
            Link valid until {new Date(invite.expires_at).toLocaleString()}
          </p>
        </div>
      </div>
    </div>
  );
}

export default function CustomerActivatePage() {
  return (
    <Suspense
      fallback={
        <div className="min-h-screen flex items-center justify-center bg-[#EDF0F3]/40">
          <div className="text-xs font-semibold text-[#8794A2]">Loading Customer Setup...</div>
        </div>
      }
    >
      <CustomerActivateContent />
    </Suspense>
  );
}
