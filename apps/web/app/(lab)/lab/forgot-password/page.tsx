"use client";

import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  ArrowLeft,
  CheckCircle2,
  ChevronLeft,
  FlaskConical,
  Lock,
  Mail,
  ShieldAlert,
} from "lucide-react";
import { api } from "@/services/api";
import { useToast } from "@/components/ui/Toast";
import { OtpInput } from "@/components/lab/OtpInput";
import {
  PasswordStrengthMeter,
  evaluatePasswordCriteria,
} from "@/components/lab/PasswordStrengthMeter";

type ForgotStep = "REQUEST_OTP" | "RESET_PASSWORD" | "SUCCESS";

export default function LabForgotPasswordPage() {
  const router = useRouter();
  const { error: toastError, success: toastSuccess } = useToast();

  const [currentStep, setCurrentStep] = useState<ForgotStep>("REQUEST_OTP");
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  // Form State
  const [email, setEmail] = useState("");
  const [otpCode, setOtpCode] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");

  // Step 1: Request Password Reset OTP
  const handleRequestOtp = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMessage(null);

    const cleanEmail = email.trim().toLowerCase();
    if (!cleanEmail || !cleanEmail.includes("@")) {
      setErrorMessage("Please enter a valid registered administrator email address.");
      return;
    }

    setIsSubmitting(true);
    try {
      await api.labForgotPassword({ email: cleanEmail });
      toastSuccess(
        "Reset Code Dispatched",
        "If the email is registered, verification instructions have been sent."
      );
      setCurrentStep("RESET_PASSWORD");
    } catch {
      // Anti-enumeration: still advance or show generic success
      toastSuccess(
        "Reset Code Dispatched",
        "If the email is registered, verification instructions have been sent."
      );
      setCurrentStep("RESET_PASSWORD");
    } finally {
      setIsSubmitting(false);
    }
  };

  // Step 2: Verify OTP and Reset Password
  const handleResetPassword = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMessage(null);

    if (otpCode.length !== 6) {
      setErrorMessage("Please enter the complete 6-digit verification code.");
      return;
    }

    const criteria = evaluatePasswordCriteria(newPassword);
    if (!criteria.isValid) {
      setErrorMessage("Password does not meet platform complexity criteria.");
      return;
    }

    if (newPassword !== confirmPassword) {
      setErrorMessage("Confirmation password does not match.");
      return;
    }

    setIsSubmitting(true);
    try {
      await api.labResetPassword({
        email: email.trim().toLowerCase(),
        otp_code: otpCode,
        new_password: newPassword,
      });

      toastSuccess("Password Reset", "Your password has been successfully updated.");
      setCurrentStep("SUCCESS");
    } catch (err: any) {
      setErrorMessage(err?.message || "Invalid or expired reset code. Please try again.");
      toastError("Reset Failed", err?.message || "Invalid or expired verification code.");
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleResendOtp = async () => {
    try {
      await api.labForgotPassword({ email: email.trim().toLowerCase() });
      toastSuccess("Code Resent", "A fresh reset code has been sent to your email.");
    } catch {
      toastError("Delivery Error", "Unable to resend code. Please try again shortly.");
    }
  };

  return (
    <div className="min-h-screen flex items-center justify-center p-4 bg-[#EDF0F3]/40 font-sans">
      <div className="max-w-md w-full space-y-4">
        {/* Back Link to Laboratory Login */}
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
              Account Recovery
            </span>
            <h2 className="text-2xl font-bold tracking-tight text-[#0E0E0F]">Reset Password</h2>
            <p className="text-xs text-[#8794A2]">
              Recover access to your diagnostic laboratory workspace
            </p>
          </div>

          {/* Error Alert */}
          {errorMessage && (
            <div className="rounded-xl border border-[#EF4444]/30 bg-[#EF4444]/10 p-3.5 flex items-start gap-2.5 text-xs text-[#EF4444]">
              <ShieldAlert className="w-4 h-4 text-[#EF4444] shrink-0 mt-0.5" />
              <span className="leading-relaxed">{errorMessage}</span>
            </div>
          )}

          {/* STEP 1: Request OTP */}
          {currentStep === "REQUEST_OTP" && (
            <form onSubmit={handleRequestOtp} className="space-y-4">
              <div className="space-y-1.5">
                <label
                  htmlFor="reset_account_email"
                  className="block text-xs font-semibold text-[#0E0E0F] tracking-wide"
                >
                  Registered Account Email
                </label>
                <div className="relative rounded-xl shadow-2xs">
                  <div className="absolute inset-y-0 left-0 pl-3.5 flex items-center pointer-events-none text-[#8794A2]">
                    <Mail className="w-4 h-4" />
                  </div>
                  <input
                    id="reset_account_email"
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
                  A 6-digit verification code will be sent to this email address
                </p>
              </div>

              <button
                type="submit"
                disabled={isSubmitting}
                className="w-full mt-2 inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-xl font-semibold text-sm text-white bg-[#003EED] hover:bg-[#0033C7] shadow-sm transition disabled:opacity-50"
              >
                {isSubmitting ? "Sending Reset Code..." : "Send Verification Code"}
              </button>
            </form>
          )}

          {/* STEP 2: Reset Password */}
          {currentStep === "RESET_PASSWORD" && (
            <form onSubmit={handleResetPassword} className="space-y-4">
              <div className="p-3 rounded-xl border border-teal-100 bg-teal-50/60 text-xs text-teal-900">
                A 6-digit recovery code was dispatched to{" "}
                <span className="font-semibold text-teal-950">{email}</span>.
              </div>

              <OtpInput
                value={otpCode}
                onChange={setOtpCode}
                onResendOtp={handleResendOtp}
                disabled={isSubmitting}
              />

              <div className="space-y-1.5">
                <label
                  htmlFor="new_reset_password"
                  className="block text-xs font-semibold text-[#0E0E0F] tracking-wide"
                >
                  New Password
                </label>
                <div className="relative rounded-xl shadow-2xs">
                  <div className="absolute inset-y-0 left-0 pl-3.5 flex items-center pointer-events-none text-[#8794A2]">
                    <Lock className="w-4 h-4" />
                  </div>
                  <input
                    id="new_reset_password"
                    type="password"
                    required
                    placeholder="••••••••••••"
                    value={newPassword}
                    onChange={(e) => setNewPassword(e.target.value)}
                    disabled={isSubmitting}
                    className="w-full pl-10 pr-4 py-2.5 bg-white border border-[#EDF0F3] rounded-xl text-sm text-[#0E0E0F] placeholder:text-[#8794A2] focus:outline-hidden focus:border-[#003EED] focus:ring-2 focus:ring-[#003EED]/10 transition disabled:bg-[#EDF0F3]/40"
                  />
                </div>
              </div>

              <div className="space-y-1.5">
                <label
                  htmlFor="confirm_reset_password"
                  className="block text-xs font-semibold text-[#0E0E0F] tracking-wide"
                >
                  Confirm New Password
                </label>
                <div className="relative rounded-xl shadow-2xs">
                  <div className="absolute inset-y-0 left-0 pl-3.5 flex items-center pointer-events-none text-[#8794A2]">
                    <Lock className="w-4 h-4" />
                  </div>
                  <input
                    id="confirm_reset_password"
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
                password={newPassword}
                confirmPassword={confirmPassword}
                showConfirmCheck={true}
              />

              <div className="flex gap-3 pt-2">
                <button
                  type="button"
                  onClick={() => setCurrentStep("REQUEST_OTP")}
                  disabled={isSubmitting}
                  className="w-1/3 px-4 py-2.5 rounded-xl font-semibold text-sm text-[#8794A2] bg-[#EDF0F3] hover:bg-slate-200 transition text-center"
                >
                  Back
                </button>
                <button
                  type="submit"
                  disabled={
                    isSubmitting ||
                    otpCode.length !== 6 ||
                    !evaluatePasswordCriteria(newPassword).isValid ||
                    newPassword !== confirmPassword
                  }
                  className="w-2/3 inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-xl font-semibold text-sm text-white bg-[#003EED] hover:bg-[#0033C7] shadow-sm transition disabled:opacity-50"
                >
                  {isSubmitting ? "Updating..." : "Update Password"}
                </button>
              </div>
            </form>
          )}

          {/* STEP 3: Success Screen */}
          {currentStep === "SUCCESS" && (
            <div className="text-center space-y-5 py-4">
              <div className="mx-auto w-16 h-16 rounded-2xl bg-[#10B981]/10 border border-[#10B981]/30 flex items-center justify-center text-[#10B981] shadow-sm">
                <CheckCircle2 className="w-9 h-9" />
              </div>

              <div className="space-y-2">
                <h3 className="text-2xl font-bold text-[#0E0E0F] tracking-tight">
                  Password Updated
                </h3>
                <p className="text-xs text-[#8794A2] max-w-sm mx-auto leading-relaxed">
                  Your account password has been changed. You may now log in to your laboratory
                  workspace.
                </p>
              </div>

              <div className="pt-2">
                <button
                  type="button"
                  onClick={() => router.push("/lab/login")}
                  className="w-full inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-xl font-semibold text-sm text-white bg-[#003EED] hover:bg-[#0033C7] shadow-sm transition"
                >
                  Proceed to Sign In
                </button>
              </div>
            </div>
          )}

          {/* Back to Login Link */}
          <div className="pt-2 text-center text-2xs text-[#8794A2] border-t border-[#EDF0F3]">
            <Link
              href="/lab/login"
              className="inline-flex items-center gap-1 text-[#003EED] hover:text-[#0033C7] font-semibold transition"
            >
              <ChevronLeft className="w-3.5 h-3.5" />
              <span>Return to Laboratory Login</span>
            </Link>
          </div>
        </div>
      </div>
    </div>
  );
}
