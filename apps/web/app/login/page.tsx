"use client";

import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import {
  ArrowRight,
  CheckCircle2,
  Eye,
  EyeOff,
  KeyRound,
  LockKeyhole,
  Mail,
  ShieldAlert,
  ShieldCheck,
} from "lucide-react";
import { api } from "@/services/api";
import { useToast } from "@/components/ui/Toast";
import { GlowEffect } from "@/components/core/glow-effect";
import { getLabPortalHome, getLabRoleDisplayName } from "@/modules/lab/navigation";
import type { UnifiedLoginResponse, UnifiedMembershipChoice } from "@lims/shared-types";
import "./login.css";

const loginSchema = z.object({
  email: z.string().trim().email("Please provide a valid corporate or laboratory email address"),
  password: z.string().min(1, "Password is required"),
});

type LoginFormData = z.infer<typeof loginSchema>;

function BrandMark() {
  return (
    <span className="brand-mark" aria-hidden="true">
      <svg viewBox="0 0 24 24" fill="none">
        <path
          d="M3.5 12h4l2.15-5.25L13 17l2.2-5h5.3"
          stroke="currentColor"
          strokeWidth="1.8"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      </svg>
    </span>
  );
}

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
    <div className="imperium-login-shell">
      {/* =====================================================================
          LEFT BRAND PANEL (Exact imperiumlogin.zip design)
         ===================================================================== */}
      <aside className="brand-panel" aria-label="Imperium LIMS">
        <div className="panel-grid" aria-hidden="true" />
        <div className="panel-orbit panel-orbit-one" aria-hidden="true" />
        <div className="panel-orbit panel-orbit-two" aria-hidden="true" />

        <Link className="brand-lockup" href="/" aria-label="Imperium LIMS home">
          <BrandMark />
          <span className="brand-wordmark">
            Imperium <span>LIMS</span>
          </span>
        </Link>

        <div className="brand-copy">
          <div className="eyebrow brand-eyebrow">
            <span className="eyebrow-dot" /> LABORATORY OPERATIONS
          </div>
          <h2>
            Every result begins with <em>confidence.</em>
          </h2>
          <p>
            A secure workspace for the people behind your laboratory&apos;s most important work.
          </p>

          <div className="assurance-card">
            <div className="assurance-icon">
              <ShieldCheck size={20} strokeWidth={1.8} />
            </div>
            <div className="assurance-text">
              <span className="assurance-title">Trust, built into every session</span>
              <span className="assurance-subtitle">
                Audit-ready access for quality-focused teams
              </span>
            </div>
            <CheckCircle2 className="assurance-check" size={18} aria-hidden="true" />
          </div>
        </div>

        <div className="panel-footer">
          <span className="panel-footer-line" />
          <span>PRECISION IN EVERY PROCESS</span>
        </div>
      </aside>

      {/* =====================================================================
          RIGHT AUTH PANEL (Exact imperiumlogin.zip design + real auth flows)
         ===================================================================== */}
      <main className="login-main">
        <header className="topbar">
          {/* Topbar content removed per imperiumlogin.zip design */}
        </header>

        <section className="login-content" aria-labelledby="login-heading">
          <div className="form-kicker">
            <span className="kicker-rule" />{" "}
            {step === "credentials"
              ? "ACCOUNT ACCESS"
              : step === "workspace"
                ? "WORKSPACE SELECTION"
                : "MFA VERIFICATION"}
          </div>
          <h1 id="login-heading">
            {step === "credentials"
              ? "Sign in to your account"
              : step === "workspace"
                ? "Choose your workspace"
                : "Verify security code"}
          </h1>
          <p className="form-intro">
            {step === "credentials"
              ? "Enter your work credentials to continue to your laboratory workspace."
              : step === "workspace"
                ? "This account belongs to multiple laboratories. Select which facility and assigned role to open."
                : `Enter the 6-digit TOTP authenticator code for ${
                    targetAdminEmail || "your administrator account"
                  }.`}
          </p>

          {/* Security Alert Banner */}
          {genericError && (
            <div className="mb-5 rounded-xl border border-status-error/25 bg-status-error-tint p-3.5 flex items-start gap-2.5 text-xs text-status-error-ink">
              <ShieldAlert className="w-4 h-4 text-status-error shrink-0 mt-0.5" />
              <span className="leading-relaxed">{genericError}</span>
            </div>
          )}

          {/* STEP 1: CREDENTIALS FORM */}
          {step === "credentials" ? (
            <form className="login-form" onSubmit={handleSubmit(onSubmit)}>
              <div className="form-field">
                <label className="field-label" htmlFor="work-email">
                  Work email
                </label>
                <div className={`input-wrap ${errors.email ? "has-error" : ""}`}>
                  <Mail className="input-icon" size={18} strokeWidth={1.8} aria-hidden="true" />
                  <input
                    className="field-input"
                    id="work-email"
                    type="email"
                    autoComplete="username"
                    placeholder="name@organization.com"
                    {...register("email")}
                  />
                </div>
                {errors.email?.message && (
                  <p className="text-xs text-status-error">{errors.email.message}</p>
                )}
              </div>

              <div className="form-field">
                <div className="field-label-row">
                  <label className="field-label" htmlFor="work-password">
                    Password
                  </label>
                  <Link className="text-action" href="/lab/forgot-password">
                    Reset password
                  </Link>
                </div>
                <div className={`input-wrap ${errors.password ? "has-error" : ""}`}>
                  <LockKeyhole
                    className="input-icon"
                    size={18}
                    strokeWidth={1.8}
                    aria-hidden="true"
                  />
                  <input
                    className="field-input password-input"
                    id="work-password"
                    type={showPassword ? "text" : "password"}
                    autoComplete="current-password"
                    placeholder="Enter your password"
                    {...register("password")}
                  />
                  <button
                    className="password-toggle"
                    type="button"
                    onClick={() => setShowPassword((visible) => !visible)}
                    aria-label={showPassword ? "Hide password" : "Show password"}
                    aria-pressed={showPassword}
                  >
                    {showPassword ? (
                      <EyeOff size={18} strokeWidth={1.8} />
                    ) : (
                      <Eye size={18} strokeWidth={1.8} />
                    )}
                  </button>
                </div>
                {errors.password?.message && (
                  <p className="text-xs text-status-error">{errors.password.message}</p>
                )}
              </div>

              <div className="relative group">
                <GlowEffect
                  colors={["#FFFFFF", "#DBEAFE", "#93C5FD", "#FFFFFF"]}
                  mode="colorShift"
                  blur="soft"
                  duration={3}
                  scale={1.01}
                  className="rounded-[9px] opacity-80 group-hover:opacity-100 transition-opacity"
                />
                <button
                  className="sign-in-button glow-sheen-white z-10"
                  type="submit"
                  disabled={isSubmitting}
                >
                  <span className="relative z-10">
                    {isSubmitting ? "Authenticating..." : "Sign in securely"}
                  </span>
                  {!isSubmitting && (
                    <ArrowRight
                      className="relative z-10"
                      size={18}
                      strokeWidth={2}
                      aria-hidden="true"
                    />
                  )}
                </button>
              </div>
            </form>
          ) : step === "workspace" ? (
            /* STEP 2B: WORKSPACE & ROLE PICKER FOR MULTI-LAB ACCOUNTS */
            <div className="space-y-3">
              {workspaceChoices.map((choice) => {
                const roleDisplay = getLabRoleDisplayName(choice.role_code, choice.role_name);
                const isChoosing = selectingMembershipId === choice.membership_id;
                return (
                  <button
                    key={choice.membership_id}
                    type="button"
                    disabled={selectingMembershipId !== null}
                    onClick={() => handleSelectWorkspace(choice)}
                    className="w-full text-left p-4 rounded-[9px] border border-[#dfe5ed] bg-white hover:border-[#2858d8] hover:bg-white shadow-sm hover:shadow-[0_0_0_4px_rgba(40,88,216,0.08)] transition-all flex items-center justify-between gap-3 disabled:opacity-60"
                  >
                    <div className="min-w-0 space-y-1">
                      <div className="text-[13.5px] font-semibold text-[#172337] truncate">
                        {choice.laboratory_name}
                      </div>
                      <div className="flex flex-wrap items-center gap-2 text-[11px]">
                        <span className="px-2 py-0.5 rounded-md font-semibold bg-[#f3f6ff] text-[#2858d8]">
                          {roleDisplay}
                        </span>
                        <span className="text-[#748196] font-mono">
                          {choice.full_name} • {choice.employee_id}
                        </span>
                      </div>
                    </div>
                    <span className="text-xs font-semibold text-[#2858d8] shrink-0">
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
                className="w-full text-center text-xs font-medium text-[#748196] hover:text-[#172337] transition-colors pt-2"
              >
                ← Back to sign in
              </button>
            </div>
          ) : (
            /* STEP 2: SUPER ADMIN MFA VERIFICATION FORM */
            <form className="login-form" onSubmit={onMfaSubmit}>
              <div className="form-field">
                <label className="field-label" htmlFor="mfa-code">
                  6-Digit Authenticator Code
                </label>
                <div className="input-wrap">
                  <input
                    id="mfa-code"
                    type="text"
                    maxLength={6}
                    value={mfaCode}
                    onChange={(e) => setMfaCode(e.target.value.replace(/\D/g, ""))}
                    placeholder="000000"
                    autoFocus
                    className="w-full px-4 py-3 text-center text-2xl font-mono tracking-widest font-bold bg-transparent text-[#172337] focus:outline-none tabular-nums"
                  />
                </div>
              </div>

              <div className="rounded-[9px] border border-[#e6ebf2] bg-[#f9fbfe] p-3.5 space-y-1">
                <div className="flex items-center justify-between text-[11.5px]">
                  <span className="font-semibold text-[#28364a] flex items-center gap-1.5">
                    <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600" />
                    Development Bypass
                  </span>
                  <button
                    type="button"
                    onClick={() => setMfaCode("123456")}
                    className="text-action"
                  >
                    Use Dev Code (123456)
                  </button>
                </div>
                <div className="text-[11px] text-[#748196]">
                  Dev bypass code <code className="font-mono font-bold text-[#172337]">123456</code>{" "}
                  is active for non-production environments.
                </div>
              </div>

              <button
                className="sign-in-button"
                type="submit"
                disabled={isSubmitting || mfaCode.length !== 6}
              >
                <span>{isSubmitting ? "Verifying Code..." : "Verify & enter portal"}</span>
                {!isSubmitting && <ArrowRight size={18} strokeWidth={2} aria-hidden="true" />}
              </button>

              <button
                type="button"
                onClick={() => {
                  setStep("credentials");
                  setMfaCode("");
                  setGenericError(null);
                }}
                className="w-full text-center text-xs font-medium text-[#748196] hover:text-[#172337] transition-colors"
              >
                ← Back to sign in
              </button>
            </form>
          )}

          <div className="audit-note">
            <div className="audit-icon">
              <ShieldCheck size={18} strokeWidth={1.8} aria-hidden="true" />
            </div>
            <p>
              <strong>Protected workspace</strong>
              <span>Session activity supports an ISO/IEC 17025-aligned audit trail.</span>
            </p>
          </div>

          <div className="license-row">
            <span>Have a new license?</span>
            <Link className="license-action" href="/lab/activate">
              <KeyRound size={16} strokeWidth={1.8} aria-hidden="true" />
              Activate license key
              <ArrowRight className="license-arrow" size={14} aria-hidden="true" />
            </Link>
          </div>
        </section>

        <footer className="page-footer">
          <span>© 2026 Imperium LIMS</span>
          <span className="footer-separator" />
          <span>For authorized personnel only</span>
          <Link className="footer-back-link" href="/">
            Back to home <ArrowRight size={13} aria-hidden="true" />
          </Link>
        </footer>
      </main>
    </div>
  );
}
