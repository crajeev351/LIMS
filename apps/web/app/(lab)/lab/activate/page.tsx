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
    <div className="min-h-screen flex items-center justify-center p-4 bg-[#EDF0F3]/40 font-sans">
      <div className="max-w-lg w-full space-y-4">
        {/* Back Link to Gateway */}
        <div>
          <Link
            href="/lab/login"
            className="inline-flex items-center gap-1.5 text-xs font-semibold text-[#8794A2] hover:text-[#0E0E0F] transition"
          >
            <ArrowLeft className="w-3.5 h-3.5" />
            <span>Back to Laboratory Login</span>
          </Link>
        </div>

        <div className="rounded-2xl border border-[#EDF0F3] bg-white p-8 shadow-xl space-y-6">
          {/* Brand Header */}
          <div className="text-center space-y-2">
            <div className="mx-auto w-12 h-12 rounded-2xl bg-[#003EED] text-white flex items-center justify-center shadow-xs">
              <FlaskConical className="w-6 h-6" />
            </div>
            <span className="inline-block px-2.5 py-0.5 rounded-full text-2xs font-bold bg-[#EDF0F3] text-[#003EED] border border-[#EDF0F3] uppercase tracking-wider">
              Laboratory Portal
            </span>
            <h2 className="text-2xl font-bold tracking-tight text-[#0E0E0F]">
              Activate Your Laboratory
            </h2>
            <p className="text-xs text-[#8794A2]">
              Secure single-use license verification and account setup
            </p>
          </div>

          {/* Progress Step Indicator */}
          {currentStep !== "SUCCESS" && (
            <div className="flex items-center justify-center gap-2 pt-1 pb-2 text-2xs font-semibold text-[#8794A2]">
              <span
                className={`px-2.5 py-1 rounded-full border transition ${
                  currentStep === "CREDENTIALS"
                    ? "bg-[#003EED]/10 text-[#003EED] border-[#003EED]/30 shadow-2xs font-bold"
                    : "bg-[#EDF0F3] text-[#8794A2] border-[#EDF0F3]"
                }`}
              >
                1. License Key
              </span>
              <ChevronRight className="w-3.5 h-3.5 text-[#8794A2]/50" />
              <span
                className={`px-2.5 py-1 rounded-full border transition ${
                  currentStep === "VERIFY_OTP"
                    ? "bg-[#003EED]/10 text-[#003EED] border-[#003EED]/30 shadow-2xs font-bold"
                    : "bg-[#EDF0F3] text-[#8794A2] border-[#EDF0F3]"
                }`}
              >
                2. Email OTP
              </span>
              <ChevronRight className="w-3.5 h-3.5 text-[#8794A2]/50" />
              <span
                className={`px-2.5 py-1 rounded-full border transition ${
                  currentStep === "CREATE_PASSWORD"
                    ? "bg-[#003EED]/10 text-[#003EED] border-[#003EED]/30 shadow-2xs font-bold"
                    : "bg-[#EDF0F3] text-[#8794A2] border-[#EDF0F3]"
                }`}
              >
                3. Set Password
              </span>
            </div>
          )}

          {/* Generic Error Alert */}
          {genericError && (
            <div className="rounded-xl border border-[#EF4444]/30 bg-[#EF4444]/10 p-3.5 flex items-start gap-2.5 text-xs text-[#EF4444]">
              <ShieldAlert className="w-4 h-4 text-[#EF4444] shrink-0 mt-0.5" />
              <span className="leading-relaxed">{genericError}</span>
            </div>
          )}

          {/* STEP 1: License Credentials Form */}
          {currentStep === "CREDENTIALS" && (
            <form onSubmit={handleValidateCredentials} className="space-y-4">
              <div className="space-y-1.5">
                <label
                  htmlFor="registered_admin_email"
                  className="block text-xs font-semibold text-[#0E0E0F] tracking-wide"
                >
                  Registered Administrator Email
                </label>
                <div className="relative rounded-xl shadow-2xs">
                  <div className="absolute inset-y-0 left-0 pl-3.5 flex items-center pointer-events-none text-[#8794A2]">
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
                    className="w-full pl-10 pr-4 py-2.5 bg-white border border-[#EDF0F3] rounded-xl text-sm text-[#0E0E0F] placeholder:text-[#8794A2] focus:outline-hidden focus:border-[#003EED] focus:ring-2 focus:ring-[#003EED]/10 transition disabled:bg-[#EDF0F3]/40"
                  />
                </div>
                <p className="text-2xs text-[#8794A2]">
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
                className="w-full mt-2 inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-xl font-semibold text-sm text-white bg-[#003EED] hover:bg-[#0033C7] shadow-sm transition disabled:opacity-50"
              >
                {isSubmitting ? "Validating License..." : "Validate & Proceed"}
              </button>
            </form>
          )}

          {/* STEP 2: Verify OTP Form */}
          {currentStep === "VERIFY_OTP" && (
            <form onSubmit={handleVerifyOtp} className="space-y-4">
              <div className="p-3 rounded-xl border border-teal-100 bg-teal-50/60 text-xs text-teal-900 space-y-1">
                <div className="font-semibold text-teal-950">
                  {laboratoryName || "Diagnostic Laboratory"}
                </div>
                <div className="text-2xs text-[#003EED]">
                  A verification code has been dispatched to{" "}
                  <span className="font-mono font-bold text-teal-900">
                    {maskEmail(registeredEmail)}
                  </span>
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
                  className="w-1/3 px-4 py-2.5 rounded-xl font-semibold text-sm text-[#8794A2] bg-[#EDF0F3] hover:bg-slate-200 transition text-center"
                >
                  Back
                </button>
                <button
                  type="submit"
                  disabled={isSubmitting || otpCode.length !== 6}
                  className="w-2/3 inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-xl font-semibold text-sm text-white bg-[#003EED] hover:bg-[#0033C7] shadow-sm transition disabled:opacity-50"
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
                  className="block text-xs font-semibold text-[#0E0E0F] tracking-wide"
                >
                  Create Administrator Password
                </label>
                <div className="relative rounded-xl shadow-2xs">
                  <div className="absolute inset-y-0 left-0 pl-3.5 flex items-center pointer-events-none text-[#8794A2]">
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
                    className="w-full pl-10 pr-4 py-2.5 bg-white border border-[#EDF0F3] rounded-xl text-sm text-[#0E0E0F] placeholder:text-[#8794A2] focus:outline-hidden focus:border-[#003EED] focus:ring-2 focus:ring-[#003EED]/10 transition disabled:bg-[#EDF0F3]/40"
                  />
                </div>
              </div>

              <div className="space-y-1.5">
                <label
                  htmlFor="confirm_admin_password"
                  className="block text-xs font-semibold text-[#0E0E0F] tracking-wide"
                >
                  Confirm Administrator Password
                </label>
                <div className="relative rounded-xl shadow-2xs">
                  <div className="absolute inset-y-0 left-0 pl-3.5 flex items-center pointer-events-none text-[#8794A2]">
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
                    className="w-full pl-10 pr-4 py-2.5 bg-white border border-[#EDF0F3] rounded-xl text-sm text-[#0E0E0F] placeholder:text-[#8794A2] focus:outline-hidden focus:border-[#003EED] focus:ring-2 focus:ring-[#003EED]/10 transition disabled:bg-[#EDF0F3]/40"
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
                className="w-full mt-2 inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-xl font-semibold text-sm text-white bg-[#003EED] hover:bg-[#0033C7] shadow-sm transition disabled:opacity-50"
              >
                {isSubmitting ? "Finalizing Activation..." : "Complete Activation & Launch"}
              </button>
            </form>
          )}

          {/* STEP 4: Success Screen */}
          {currentStep === "SUCCESS" && (
            <div className="text-center space-y-5 py-4">
              <div className="mx-auto w-16 h-16 rounded-2xl bg-[#10B981]/10 border border-[#10B981]/30 flex items-center justify-center text-[#10B981] shadow-sm">
                <CheckCircle2 className="w-9 h-9" />
              </div>

              <div className="space-y-2">
                <span className="inline-block px-2.5 py-0.5 rounded-full text-2xs font-bold bg-[#10B981]/15/80 text-[#047857] border border-[#10B981]/30 uppercase tracking-wider">
                  Activation Complete
                </span>
                <h3 className="text-2xl font-bold text-[#0E0E0F] tracking-tight">
                  {laboratoryName || "Diagnostic Facility Activated"}
                </h3>
                <p className="text-xs text-[#8794A2] max-w-sm mx-auto leading-relaxed">
                  Your primary administrator credentials have been successfully established. Your
                  activation license is now redeemed and your diagnostic environment is active.
                </p>
              </div>

              <div className="pt-2">
                <button
                  type="button"
                  onClick={() => router.push("/lab/login")}
                  className="w-full inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-xl font-semibold text-sm text-white bg-[#003EED] hover:bg-[#0033C7] shadow-sm transition"
                >
                  Proceed to Laboratory Login
                </button>
              </div>
            </div>
          )}

          {/* Footer Navigation */}
          <div className="pt-2 text-center text-2xs text-[#8794A2] border-t border-[#EDF0F3] flex items-center justify-between">
            <Link
              href="/lab/login"
              className="text-[#003EED] hover:text-[#0033C7] font-semibold transition"
            >
              Already activated? Sign In
            </Link>
            <span className="text-slate-300">|</span>
            <Link
              href="/lab/forgot-password"
              className="text-[#8794A2] hover:text-[#0E0E0F] transition"
            >
              Forgot Password?
            </Link>
          </div>
        </div>
      </div>
    </div>
  );
}
