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
  Building2,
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
import { getLabPortalHome, getLabRoleDisplayName } from "@/modules/lab/navigation";
import type { UnifiedLoginResponse, UnifiedMembershipChoice } from "@lims/shared-types";

const loginSchema = z.object({
  email: z.string().trim().email("Please provide a valid corporate or laboratory email address"),
  password: z.string().min(1, "Password is required"),
});

type LoginFormData = z.infer<typeof loginSchema>;

export default function UnifiedLoginPage() {
  const router = useRouter();
  const { error: toastError, success: toastSuccess } = useToast();

  const [step, setStep] = useState<"credentials" | "mfa" | "workspace">("credentials");
  const [mfaToken, setMfaToken] = useState<string>("");
  const [mfaCode, setMfaCode] = useState("");
  const [targetAdminEmail, setTargetAdminEmail] = useState("");
  const [workspaceUserId, setWorkspaceUserId] = useState<string>("");
  const [workspaceSelectionToken, setWorkspaceSelectionToken] = useState<string>("");
  const [workspaceChoices, setWorkspaceChoices] = useState<UnifiedMembershipChoice[]>([]);
  const [selectingMembershipId, setSelectingMembershipId] = useState<string | null>(null);
  const [showPassword, setShowPassword] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [genericError, setGenericError] = useState<string | null>(null);

  const finalizeLabLogin = (res: UnifiedLoginResponse) => {
    if (res.access_token) {
      api.setAccessToken(res.access_token);
      if (typeof window !== "undefined") {
        sessionStorage.setItem("lims_lab_access_token", res.access_token);
        localStorage.setItem("lims_lab_access_token", res.access_token);
        if (res.refresh_token) {
          sessionStorage.setItem("lims_lab_refresh_token", res.refresh_token);
          localStorage.setItem("lims_lab_refresh_token", res.refresh_token);
        }
      }
    }
    const roleLabel = getLabRoleDisplayName(res.user?.role, res.user?.role_name);
    toastSuccess(
      "Laboratory Authenticated",
      `Signed in as ${roleLabel}${
        res.user?.laboratory_name ? ` — ${res.user.laboratory_name}` : ""
      }.`
    );
    router.push(getLabPortalHome(res.user?.role, res.user?.role_name));
  };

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
    api.setAccessToken(null);

    const normalizedEmail = data.email.trim().toLowerCase();

    try {
      const res = await api.unifiedLogin({
        email: normalizedEmail,
        password: data.password,
      });

      // Branch A: Platform Super Admin detected
      if (res.portal === "super-admin") {
        setTargetAdminEmail(normalizedEmail);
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
            localStorage.setItem("lims_super_admin_access_token", res.access_token);
            if (res.refresh_token) {
              sessionStorage.setItem("lims_super_admin_refresh_token", res.refresh_token);
              localStorage.setItem("lims_super_admin_refresh_token", res.refresh_token);
            }
          }
          toastSuccess("Authentication Successful", "Welcome back, Platform Administrator.");
          router.push("/super-admin/dashboard");
        }
        return;
      }

      // Branch B: Laboratory Personnel detected
      if (res.portal === "lab") {
        if (
          res.requires_membership_selection &&
          res.selection_token &&
          res.memberships &&
          res.memberships.length > 0
        ) {
          setWorkspaceUserId(String(res.user?.id || ""));
          setWorkspaceSelectionToken(res.selection_token);
          setWorkspaceChoices(res.memberships);
          setStep("workspace");
          toastSuccess(
            "Multiple Workspaces Found",
            "Please select the laboratory and role you want to sign in to."
          );
          return;
        }
        finalizeLabLogin(res);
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
      let errMsg = "Invalid email or password. Please verify your credentials.";
      const status = typeof err?.status === "number" ? err.status : 0;
      if (
        status === 403 ||
        status === 423 ||
        status === 429 ||
        status === 408 ||
        status === 503 ||
        status >= 500
      ) {
        errMsg =
          err?.message || "Unable to complete authentication due to a server or network error.";
      } else if (status !== 401 && err?.message) {
        errMsg = err.message;
      }
      setGenericError(errMsg);
      toastError("Authentication Failed", errMsg);
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleSelectWorkspace = async (choice: UnifiedMembershipChoice) => {
    if (!workspaceUserId || !workspaceSelectionToken) return;
    setSelectingMembershipId(choice.membership_id);
    setGenericError(null);
    try {
      const res = await api.unifiedSelectMembership({
        user_id: workspaceUserId,
        membership_id: choice.membership_id,
        selection_token: workspaceSelectionToken,
      });
      finalizeLabLogin(res);
    } catch (err: any) {
      const msg = err?.message || "Failed to enter selected laboratory workspace.";
      setGenericError(msg);
      toastError("Workspace Selection Failed", msg);
    } finally {
      setSelectingMembershipId(null);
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
        localStorage.setItem("lims_super_admin_access_token", res.access_token);
        if (res.refresh_token) {
          sessionStorage.setItem("lims_super_admin_refresh_token", res.refresh_token);
          localStorage.setItem("lims_super_admin_refresh_token", res.refresh_token);
        }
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
    <div className="min-h-screen flex flex-col bg-canvas font-sans text-ink">
      {/* Minimal Stitch 52px Topbar */}
      <header className="h-[52px] bg-surface border-b border-line px-6 flex items-center justify-between shrink-0">
        <Link href="/" className="inline-flex items-center gap-2.5 group">
          <div className="w-7 h-7 rounded-lg bg-primary text-white flex items-center justify-center shrink-0">
            <Activity className="w-4 h-4" />
          </div>
          <span className="text-[13.5px] font-bold tracking-tight text-ink">Imperium LIMS</span>
        </Link>
        <div className="flex items-center gap-2">
          <span className="px-2 py-0.5 rounded text-[10px] font-mono font-semibold uppercase tracking-wider bg-surface-muted text-ink-muted">
            DEVELOPMENT
          </span>
          <span className="px-2 py-0.5 rounded text-[10px] font-mono font-semibold border border-line-strong text-ink">
            ISO/IEC 17025
          </span>
        </div>
      </header>

      {/* Centered Flat Auth Card */}
      <main className="flex-1 flex flex-col items-center justify-center px-4 py-10">
        <div className="max-w-[400px] w-full space-y-5">
          <div className="rounded-xl border border-line bg-surface p-7 space-y-5">
            {/* Brand Header */}
            <div className="space-y-3">
              <div className="flex items-center justify-between gap-2">
                <div className="w-9 h-9 rounded-lg bg-primary text-white flex items-center justify-center shrink-0">
                  {step === "credentials" ? (
                    <Activity className="w-4 h-4" />
                  ) : step === "workspace" ? (
                    <Building2 className="w-4 h-4" />
                  ) : (
                    <ShieldCheck className="w-4 h-4" />
                  )}
                </div>
                <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md text-[11px] font-medium bg-surface-muted text-ink-muted">
                  <span className="w-1.5 h-1.5 rounded-full bg-signal-yellow" />
                  {step === "credentials"
                    ? "Unified Portal Access"
                    : step === "workspace"
                      ? "Workspace Selection"
                      : "MFA Verification"}
                </span>
              </div>

              <div>
                <h1 className="text-[22px] font-bold tracking-tight text-ink">
                  {step === "credentials"
                    ? "Sign in to Imperium"
                    : step === "workspace"
                      ? "Choose Workspace & Role"
                      : "Verify Security Code"}
                </h1>
                <p className="text-[13px] text-ink-muted mt-1 leading-snug">
                  {step === "credentials"
                    ? "Enter your credentials to access your administrative control center or laboratory workspace."
                    : step === "workspace"
                      ? "This account belongs to multiple laboratories. Select which facility and assigned role to open."
                      : `Enter the 6-digit TOTP authenticator code for ${
                          targetAdminEmail || "your administrator account"
                        }.`}
                </p>
              </div>
            </div>

            {/* Security Alert Banner */}
            {genericError && (
              <div className="rounded-lg border border-status-error/25 bg-status-error-tint p-3 flex items-start gap-2 text-xs text-status-error-ink">
                <ShieldAlert className="w-4 h-4 text-status-error shrink-0 mt-0.5" />
                <span className="leading-relaxed">{genericError}</span>
              </div>
            )}

            {/* STEP 1: CREDENTIALS FORM */}
            {step === "credentials" ? (
              <form onSubmit={handleSubmit(onSubmit)} className="space-y-4">
                <FormInput
                  label="Work Email"
                  type="email"
                  placeholder="name@organization.com"
                  leftIcon={<Mail className="w-4 h-4" />}
                  error={errors.email?.message}
                  {...register("email")}
                />

                <div className="space-y-1">
                  <div className="flex justify-between items-center mb-1">
                    <span className="text-xs font-medium text-ink">Password</span>
                    <Link
                      href="/lab/forgot-password"
                      className="text-xs text-primary hover:text-primary-700 font-medium transition-colors"
                    >
                      Reset password
                    </Link>
                  </div>

                  <div className="relative">
                    <FormInput
                      label=""
                      type={showPassword ? "text" : "password"}
                      placeholder="••••••••••••"
                      leftIcon={<Lock className="w-4 h-4" />}
                      error={errors.password?.message}
                      {...register("password")}
                    />
                    <button
                      type="button"
                      onClick={() => setShowPassword(!showPassword)}
                      aria-label={showPassword ? "Hide password" : "Show password"}
                      className="absolute right-3 top-2.5 text-ink-subtle hover:text-ink transition-colors"
                    >
                      {showPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                    </button>
                  </div>
                </div>

                <button
                  type="submit"
                  disabled={isSubmitting}
                  className="w-full inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-lg font-semibold text-[13px] text-white bg-primary hover:bg-primary-700 transition-colors disabled:opacity-50"
                >
                  {isSubmitting ? "Authenticating..." : "Sign In →"}
                </button>
              </form>
            ) : step === "workspace" ? (
              /* STEP 2B: WORKSPACE & ROLE PICKER FOR MULTI-LAB ACCOUNTS */
              <div className="space-y-2.5">
                {workspaceChoices.map((choice) => {
                  const roleDisplay = getLabRoleDisplayName(choice.role_code, choice.role_name);
                  const isChoosing = selectingMembershipId === choice.membership_id;
                  return (
                    <button
                      key={choice.membership_id}
                      type="button"
                      disabled={selectingMembershipId !== null}
                      onClick={() => handleSelectWorkspace(choice)}
                      className="w-full text-left p-3.5 rounded-lg border border-line hover:border-primary hover:bg-status-info-tint/50 transition-colors flex items-center justify-between gap-3 disabled:opacity-60"
                    >
                      <div className="min-w-0 space-y-1">
                        <div className="text-[13px] font-semibold text-ink truncate">
                          {choice.laboratory_name}
                        </div>
                        <div className="flex flex-wrap items-center gap-2 text-[11px]">
                          <span className="px-1.5 py-0.5 rounded-md font-semibold bg-status-info-tint text-primary">
                            {roleDisplay}
                          </span>
                          <span className="text-ink-muted font-mono">
                            {choice.full_name} • {choice.employee_id}
                          </span>
                        </div>
                      </div>
                      <span className="text-xs font-semibold text-primary shrink-0">
                        {isChoosing ? "Opening..." : "Open →"}
                      </span>
                    </button>
                  );
                })}

                <button
                  type="button"
                  onClick={() => {
                    setStep("credentials");
                    setWorkspaceChoices([]);
                    setWorkspaceSelectionToken("");
                    setGenericError(null);
                  }}
                  className="w-full text-center text-xs font-medium text-ink-muted hover:text-ink transition-colors pt-2"
                >
                  ← Back to Email &amp; Password
                </button>
              </div>
            ) : (
              /* STEP 2: SUPER ADMIN MFA VERIFICATION FORM */
              <form onSubmit={onMfaSubmit} className="space-y-4">
                <div className="space-y-1.5">
                  <label className="block text-xs font-medium text-ink">
                    6-Digit Authenticator Code
                  </label>
                  <input
                    type="text"
                    maxLength={6}
                    value={mfaCode}
                    onChange={(e) => setMfaCode(e.target.value.replace(/\D/g, ""))}
                    placeholder="000000"
                    autoFocus
                    className="w-full px-4 py-2.5 text-center text-2xl font-mono tracking-widest font-bold rounded-lg border border-line-strong bg-surface text-ink focus:outline-none focus:ring-2 focus:ring-primary/15 focus:border-primary transition-colors tabular-nums"
                  />
                </div>

                {/* Dev Helper Box */}
                <div className="rounded-lg border border-line bg-surface-subtle p-3 space-y-1">
                  <div className="flex items-center justify-between text-[11px]">
                    <span className="font-semibold text-ink flex items-center gap-1.5">
                      <CheckCircle2 className="w-3.5 h-3.5 text-status-success" />
                      Development Bypass
                    </span>
                    <button
                      type="button"
                      onClick={() => setMfaCode("123456")}
                      className="text-primary hover:underline font-semibold"
                    >
                      Use Dev Code (123456)
                    </button>
                  </div>
                  <div className="text-[11px] text-ink-muted">
                    Dev bypass code <code className="font-mono font-bold text-ink">123456</code> is
                    active for non-production environments.
                  </div>
                </div>

                <button
                  type="submit"
                  disabled={isSubmitting || mfaCode.length !== 6}
                  className="w-full inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-lg font-semibold text-[13px] text-white bg-primary hover:bg-primary-700 transition-colors disabled:opacity-50"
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
                  className="w-full text-center text-xs font-medium text-ink-muted hover:text-ink transition-colors pt-1"
                >
                  ← Back to Email &amp; Password
                </button>
              </form>
            )}

            {/* Policy Footnote inside Card */}
            <div className="pt-4 border-t border-line flex items-start gap-2.5 text-[11.5px] text-ink-muted leading-snug">
              <ShieldCheck className="w-4 h-4 text-ink-subtle shrink-0 mt-0.5" />
              <span>
                All sessions are verified and logged under ISO/IEC 17025 audit trail policy.
              </span>
            </div>
          </div>

          {/* Secondary Links below Card */}
          <div className="flex items-center justify-center gap-3 text-xs text-ink-muted">
            <Link
              href="/lab/activate"
              className="inline-flex items-center gap-1.5 hover:text-primary font-medium transition-colors"
            >
              <KeyRound className="w-3.5 h-3.5" />
              Activate License Key
            </Link>
            <span className="text-line-strong">•</span>
            <Link
              href="/"
              className="inline-flex items-center gap-1 hover:text-ink transition-colors"
            >
              <ArrowLeft className="w-3.5 h-3.5" />
              Back to Home
            </Link>
          </div>
        </div>
      </main>

      {/* Minimal Stitch Footer */}
      <footer className="px-6 py-4 flex items-center justify-between text-[11px] font-mono text-ink-subtle shrink-0">
        <span>IMPERIUM-AUTH • ISO/IEC 17025</span>
        <span>© 2026 Imperium LIMS</span>
      </footer>
    </div>
  );
}
