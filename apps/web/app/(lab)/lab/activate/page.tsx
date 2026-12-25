"use client";

import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  ArrowLeft,
  CheckCircle2,
  ChevronRight,
  FlaskConical,
  Lock,
  Mail,
  ShieldAlert,
} from "lucide-react";
import { api } from "@/services/api";
import { useToast } from "@/components/ui/Toast";
import { LicenseKeyInput } from "@/components/lab/LicenseKeyInput";
import { OtpInput } from "@/components/lab/OtpInput";
import {
  PasswordStrengthMeter,
  evaluatePasswordCriteria,
} from "@/components/lab/PasswordStrengthMeter";

type ActivationStep = "CREDENTIALS" | "VERIFY_OTP" | "CREATE_PASSWORD" | "SUCCESS";

export default function LabActivationPage() {
  const router = useRouter();
  const { error: toastError, success: toastSuccess } = useToast();

  const [currentStep, setCurrentStep] = useState<ActivationStep>("CREDENTIALS");
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [genericError, setGenericError] = useState<string | null>(null);

  // Step 1: Credentials (Key is strictly held in memory during Step 1 and purged upon validation)
  const [email, setEmail] = useState("");
  const [licenseKey, setLicenseKey] = useState("");

  // In-memory activation session state (short-lived, non-persisted in storage)
  const [activationToken, setActivationToken] = useState<string | null>(null);
  const [registeredEmail, setRegisteredEmail] = useState<string>("");
  const [laboratoryName, setLaboratoryName] = useState<string>("");

  // Step 2: OTP
  const [otpCode, setOtpCode] = useState("");

  // Step 3: Password
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");

  // Helper to mask email for security display
  const maskEmail = (str: string) => {
    if (!str || !str.includes("@")) return str;
    const parts = str.split("@");
    const local = parts[0] || "";
    const domain = parts[1] || "";
    if (local.length <= 2) return `${local.slice(0, 1)}***@${domain}`;
    return `${local.slice(0, 1)}***${local.slice(-1)}@${domain}`;
  };

  // ---------------------------------------------------------------------------
  // Step 1: Validate Email + License Key
  // ---------------------------------------------------------------------------
  const handleValidateCredentials = async (e: React.FormEvent) => {
    e.preventDefault();
    setGenericError(null);

    const cleanEmail = email.trim().toLowerCase();
    const cleanKey = licenseKey.replace(/\D/g, "");

    if (!cleanEmail || !cleanEmail.includes("@")) {
      setGenericError("Please enter a valid registered administrator email address.");
      return;
    }

    if (cleanKey.length !== 16) {
      setGenericError("Please enter the complete 16-digit license activation key.");
      return;
    }

    setIsSubmitting(true);
    try {
      const res = await api.validateActivationLicense({
        email: cleanEmail,
        license_key: cleanKey,
      });

      // Save short-lived session token and details in memory
      setActivationToken(res.activation_token);
      setRegisteredEmail(res.registered_email || cleanEmail);
      setLaboratoryName(res.laboratory_name);

      // SECURITY MANDATE: Purge raw key from state immediately after submission
      setLicenseKey("");

      // Automatically dispatch initial OTP
      try {
        await api.sendActivationOtp({ activation_token: res.activation_token });
      } catch {
        // Fallback: worker will process or user can click resend
      }

      toastSuccess(
        "License Validated",
        "Verification code has been dispatched to your registered email."
      );
      setCurrentStep("VERIFY_OTP");
    } catch {
      // SECURITY MANDATE: Generic error only; never reveal whether email or key was wrong
      setGenericError("Invalid activation credentials or license is ineligible for redemption.");
      toastError(
        "Activation Rejected",
        "Invalid activation credentials or license is ineligible for redemption."
      );
    } finally {
      setIsSubmitting(false);
    }
  };

  // ---------------------------------------------------------------------------
  // Step 2: Verify OTP
  // ---------------------------------------------------------------------------
  const handleVerifyOtp = async (e: React.FormEvent) => {
    e.preventDefault();
    setGenericError(null);

    if (!activationToken) {
      setGenericError("Activation session expired. Please restart the activation process.");
      setCurrentStep("CREDENTIALS");
      return;
    }

    if (otpCode.length !== 6) {
      setGenericError("Please enter the complete 6-digit verification code.");
      return;
    }

    setIsSubmitting(true);
    try {
      await api.verifyActivationOtp({
        activation_token: activationToken,
        otp_code: otpCode,
      });

      toastSuccess(
        "Email Verified",
        "Please establish a secure password for your administrator account."
      );
      setCurrentStep("CREATE_PASSWORD");
    } catch {
      setGenericError(
        "Invalid or expired verification code. Please check your email and try again."
      );
      toastError("Verification Failed", "Invalid or expired verification code.");
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleResendOtp = async () => {
    if (!activationToken) return;
    try {
      await api.sendActivationOtp({ activation_token: activationToken });
      toastSuccess("Code Resent", "A new verification code has been dispatched to your email.");
    } catch {
      toastError("Delivery Error", "Unable to resend verification code. Please try again shortly.");
    }
  };

  // ---------------------------------------------------------------------------
  // Step 3: Create Password & Redeem License
  // ---------------------------------------------------------------------------
  const handleCompleteActivation = async (e: React.FormEvent) => {
    e.preventDefault();
    setGenericError(null);

    if (!activationToken) {
      setGenericError("Activation session expired. Please restart the activation process.");
      setCurrentStep("CREDENTIALS");
      return;
    }

    const criteria = evaluatePasswordCriteria(password);
    if (!criteria.isValid) {
      setGenericError("Password does not satisfy the platform complexity requirements.");
      return;
    }

    if (password !== confirmPassword) {
      setGenericError("Confirmation password does not match.");
      return;
    }

    setIsSubmitting(true);
    try {
      await api.completeActivation({
        activation_token: activationToken,
        password,
        confirm_password: confirmPassword,
      });

      // Clear memory token
      setActivationToken(null);
      setPassword("");
      setConfirmPassword("");

      toastSuccess("Activation Complete", "Your laboratory account is now active!");
      setCurrentStep("SUCCESS");
    } catch (err: any) {
      setGenericError(err?.message || "Failed to complete laboratory activation.");
      toastError("Activation Failed", err?.message || "Failed to redeem license.");
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <div className="min-h-screen flex items-center justify-center p-4 bg-surface-muted/40 font-sans">
      <div className="max-w-lg w-full space-y-4">
        {/* Back Link to Gateway */}
        <div>
          <Link
            href="/lab/login"
            className="inline-flex items-center gap-1.5 text-xs font-semibold text-ink-subtle hover:text-ink transition"
          >
            <ArrowLeft className="w-3.5 h-3.5" />
            <span>Back to Laboratory Login</span>
          </Link>
        </div>

        <div className="rounded-2xl border border-line bg-white p-8 shadow-xl space-y-6">
          {/* Brand Header */}
          <div className="text-center space-y-2">
            <div className="mx-auto w-12 h-12 rounded-2xl bg-primary text-white flex items-center justify-center ">
              <FlaskConical className="w-6 h-6" />
            </div>
            <span className="inline-block px-2.5 py-0.5 rounded-full text-2xs font-bold bg-surface-muted text-primary border border-line uppercase tracking-wider">
              Laboratory Portal
            </span>
            <h2 className="text-2xl font-bold tracking-tight text-ink">Activate Your Laboratory</h2>
            <p className="text-xs text-ink-subtle">
              Secure single-use license verification and account setup
            </p>
          </div>

          {/* Progress Step Indicator */}
          {currentStep !== "SUCCESS" && (
            <div className="flex items-center justify-center gap-2 pt-1 pb-2 text-2xs font-semibold text-ink-subtle">
              <span
                className={`px-2.5 py-1 rounded-full border transition ${
                  currentStep === "CREDENTIALS"
                    ? "bg-primary/10 text-primary border-primary/30  font-bold"
                    : "bg-surface-muted text-ink-subtle border-line"
                }`}
              >
                1. License Key
              </span>
              <ChevronRight className="w-3.5 h-3.5 text-ink-subtle/50" />
              <span
                className={`px-2.5 py-1 rounded-full border transition ${
                  currentStep === "VERIFY_OTP"
                    ? "bg-primary/10 text-primary border-primary/30  font-bold"
                    : "bg-surface-muted text-ink-subtle border-line"
                }`}
              >
                2. Email OTP
              </span>
              <ChevronRight className="w-3.5 h-3.5 text-ink-subtle/50" />
              <span
                className={`px-2.5 py-1 rounded-full border transition ${
                  currentStep === "CREATE_PASSWORD"
                    ? "bg-primary/10 text-primary border-primary/30  font-bold"
                    : "bg-surface-muted text-ink-subtle border-line"
                }`}
              >
                3. Set Password
              </span>
            </div>
          )}

          {/* Generic Error Alert */}
          {genericError && (
            <div className="rounded-xl border border-status-error/30 bg-status-error/10 p-3.5 flex items-start gap-2.5 text-xs text-status-error">
              <ShieldAlert className="w-4 h-4 text-status-error shrink-0 mt-0.5" />
              <span className="leading-relaxed">{genericError}</span>
            </div>
          )}

          {/* STEP 1: License Credentials Form */}
          {currentStep === "CREDENTIALS" && (
            <form onSubmit={handleValidateCredentials} className="space-y-4">
              <div className="space-y-1.5">
                <label
                  htmlFor="registered_admin_email"
                  className="block text-xs font-semibold text-ink tracking-wide"
                >
                  Registered Administrator Email
                </label>
                <div className="relative rounded-xl ">
                  <div className="absolute inset-y-0 left-0 pl-3.5 flex items-center pointer-events-none text-ink-subtle">
                    <Mail className="w-4 h-4" />
                  </div>
                  <input
                    id="registered_admin_email"
                    type="email"
                    required
                    placeholder="director@pathologylab.in"
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    disabled={isSubmitting}
                    className="w-full pl-10 pr-4 py-2.5 bg-white border border-line rounded-xl text-sm text-ink placeholder:text-ink-subtle focus:outline-hidden focus:border-primary focus:ring-2 focus:ring-primary/10 transition disabled:bg-surface-muted/40"
                  />
                </div>
                <p className="text-2xs text-ink-subtle">
                  Must match the official registered email on file for your laboratory
                </p>
              </div>

              <LicenseKeyInput
                value={licenseKey}
                onChange={setLicenseKey}
                disabled={isSubmitting}
              />

              <button
                type="submit"
                disabled={isSubmitting}
                className="w-full mt-2 inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-xl font-semibold text-sm text-white bg-primary hover:bg-primary-700 transition disabled:opacity-50"
              >
                {isSubmitting ? "Validating License..." : "Validate & Proceed"}
              </button>
            </form>
          )}

          {/* STEP 2: Verify OTP Form */}
          {currentStep === "VERIFY_OTP" && (
            <form onSubmit={handleVerifyOtp} className="space-y-4">
              <div className="p-3 rounded-xl border border-status-info-tint bg-status-info-tint/60 text-xs text-ink space-y-1">
                <div className="font-semibold text-ink">
                  {laboratoryName || "Diagnostic Laboratory"}
                </div>
                <div className="text-2xs text-primary">
                  A verification code has been dispatched to{" "}
                  <span className="font-mono font-bold text-ink">{maskEmail(registeredEmail)}</span>
                  . The registered email address is locked for this session.
                </div>
              </div>

              <OtpInput
                value={otpCode}
                onChange={setOtpCode}
                onResendOtp={handleResendOtp}
                disabled={isSubmitting}
              />

              <div className="flex gap-3 pt-2">
                <button
                  type="button"
                  onClick={() => {
                    setCurrentStep("CREDENTIALS");
                    setActivationToken(null);
                    setOtpCode("");
                  }}
                  disabled={isSubmitting}
                  className="w-1/3 px-4 py-2.5 rounded-xl font-semibold text-sm text-ink-subtle bg-surface-muted hover:bg-surface-muted transition text-center"
                >
                  Back
                </button>
                <button
                  type="submit"
                  disabled={isSubmitting || otpCode.length !== 6}
                  className="w-2/3 inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-xl font-semibold text-sm text-white bg-primary hover:bg-primary-700 transition disabled:opacity-50"
                >
                  {isSubmitting ? "Verifying Code..." : "Verify & Continue"}
                </button>
              </div>
            </form>
          )}

          {/* STEP 3: Create Password Form */}
          {currentStep === "CREATE_PASSWORD" && (
            <form onSubmit={handleCompleteActivation} className="space-y-4">
              <div className="space-y-1.5">
                <label
                  htmlFor="new_admin_password"
                  className="block text-xs font-semibold text-ink tracking-wide"
                >
                  Create Administrator Password
                </label>
                <div className="relative rounded-xl ">
                  <div className="absolute inset-y-0 left-0 pl-3.5 flex items-center pointer-events-none text-ink-subtle">
                    <Lock className="w-4 h-4" />
                  </div>
                  <input
                    id="new_admin_password"
                    type="password"
                    required
                    placeholder="••••••••••••"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    disabled={isSubmitting}
                    className="w-full pl-10 pr-4 py-2.5 bg-white border border-line rounded-xl text-sm text-ink placeholder:text-ink-subtle focus:outline-hidden focus:border-primary focus:ring-2 focus:ring-primary/10 transition disabled:bg-surface-muted/40"
                  />
                </div>
              </div>

              <div className="space-y-1.5">
                <label
                  htmlFor="confirm_admin_password"
                  className="block text-xs font-semibold text-ink tracking-wide"
                >
                  Confirm Administrator Password
                </label>
                <div className="relative rounded-xl ">
                  <div className="absolute inset-y-0 left-0 pl-3.5 flex items-center pointer-events-none text-ink-subtle">
                    <Lock className="w-4 h-4" />
                  </div>
                  <input
                    id="confirm_admin_password"
                    type="password"
                    required
                    placeholder="••••••••••••"
                    value={confirmPassword}
                    onChange={(e) => setConfirmPassword(e.target.value)}
                    disabled={isSubmitting}
                    className="w-full pl-10 pr-4 py-2.5 bg-white border border-line rounded-xl text-sm text-ink placeholder:text-ink-subtle focus:outline-hidden focus:border-primary focus:ring-2 focus:ring-primary/10 transition disabled:bg-surface-muted/40"
                  />
                </div>
              </div>

              <PasswordStrengthMeter
                password={password}
                confirmPassword={confirmPassword}
                showConfirmCheck={true}
              />

              <button
                type="submit"
                disabled={
                  isSubmitting ||
                  !evaluatePasswordCriteria(password).isValid ||
                  password !== confirmPassword
                }
                className="w-full mt-2 inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-xl font-semibold text-sm text-white bg-primary hover:bg-primary-700 transition disabled:opacity-50"
              >
                {isSubmitting ? "Finalizing Activation..." : "Complete Activation & Launch"}
              </button>
            </form>
          )}

          {/* STEP 4: Success Screen */}
          {currentStep === "SUCCESS" && (
            <div className="text-center space-y-5 py-4">
              <div className="mx-auto w-16 h-16 rounded-2xl bg-status-success/10 border border-status-success/30 flex items-center justify-center text-status-success">
                <CheckCircle2 className="w-9 h-9" />
              </div>

              <div className="space-y-2">
                <span className="inline-block px-2.5 py-0.5 rounded-full text-2xs font-bold bg-status-success/80 text-status-success-ink border border-status-success/30 uppercase tracking-wider">
                  Activation Complete
                </span>
                <h3 className="text-2xl font-bold text-ink tracking-tight">
                  {laboratoryName || "Diagnostic Facility Activated"}
                </h3>
                <p className="text-xs text-ink-subtle max-w-sm mx-auto leading-relaxed">
                  Your primary administrator credentials have been successfully established. Your
                  activation license is now redeemed and your diagnostic environment is active.
                </p>
              </div>

              <div className="pt-2">
                <button
                  type="button"
                  onClick={() => router.push("/lab/login")}
                  className="w-full inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-xl font-semibold text-sm text-white bg-primary hover:bg-primary-700 transition"
                >
                  Proceed to Laboratory Login
                </button>
              </div>
            </div>
          )}

          {/* Footer Navigation */}
          <div className="pt-2 text-center text-2xs text-ink-subtle border-t border-line flex items-center justify-between">
            <Link
              href="/lab/login"
              className="text-primary hover:text-primary-700 font-semibold transition"
            >
              Already activated? Sign In
            </Link>
            <span className="text-line-strong">|</span>
            <Link href="/lab/forgot-password" className="text-ink-subtle hover:text-ink transition">
              Forgot Password?
            </Link>
          </div>
        </div>
      </div>
    </div>
  );
}
