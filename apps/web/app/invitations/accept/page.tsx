"use client";

import { useEffect, useState, Suspense } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import {
  AlertCircle,
  Building2,
  CheckCircle2,
  Eye,
  EyeOff,
  Info,
  KeyRound,
  Lock,
  User,
  UserCheck,
} from "lucide-react";
import { PasswordStrengthMeter } from "@/components/lab/PasswordStrengthMeter";
import { getLabPortalHome } from "@/modules/lab/navigation";
import { api } from "@/services/api";
import type { InspectInvitationResponse } from "@lims/shared-types";

function AcceptInvitationContent() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const token = searchParams.get("token");

  const [invitation, setInvitation] = useState<InspectInvitationResponse | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // Form Fields
  const [fullName, setFullName] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [showConfirmPassword, setShowConfirmPassword] = useState(false);
  const [keepExistingPassword, setKeepExistingPassword] = useState(false);
  const [totpCode, setTotpCode] = useState("");
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [isAccepted, setIsAccepted] = useState(false);

  useEffect(() => {
    async function loadToken() {
      if (!token) {
        setError("Missing invitation token. Please check your invitation email link.");
        setIsLoading(false);
        return;
      }

      try {
        setIsLoading(true);
        const data = await api.inspectInvitation(token);
        setInvitation(data);
        if (data.full_name) {
          setFullName(data.full_name);
        }
      } catch (err: any) {
        setError(err.message || "Invitation link is invalid, expired, or has already been used.");
      } finally {
        setIsLoading(false);
      }
    }
    loadToken();
  }, [token]);

  const shouldSetPassword = !invitation?.is_existing_user || !keepExistingPassword;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!token) return;

    if (!fullName.trim()) {
      setError("Please enter your full legal name.");
      return;
    }

    if (shouldSetPassword) {
      if (!password) {
        setError("Please enter a password for your account.");
        return;
      }
      if (password.length < 12) {
        setError("Password must be at least 12 characters long.");
        return;
      }
      if (password !== confirmPassword) {
        setError("Passwords do not match. Please verify your confirmation password.");
        return;
      }
    }

    try {
      setIsSubmitting(true);
      setError(null);
      const acceptRes = (await api.acceptInvitation({
        token,
        full_name: fullName.trim() || undefined,
        password: shouldSetPassword ? password : undefined,
        totp_code: totpCode.trim() || undefined,
      })) as any;

      if (acceptRes?.access_token && typeof window !== "undefined") {
        api.setAccessToken(acceptRes.access_token);
        sessionStorage.setItem("lims_lab_access_token", acceptRes.access_token);
        localStorage.setItem("lims_lab_access_token", acceptRes.access_token);
        if (acceptRes.refresh_token) {
          sessionStorage.setItem("lims_lab_refresh_token", acceptRes.refresh_token);
          localStorage.setItem("lims_lab_refresh_token", acceptRes.refresh_token);
        }
        try {
          const me = await api.labGetMe();
          const portalHome = getLabPortalHome(me?.user?.role, me?.user?.roleName);
          setIsAccepted(true);
          setTimeout(() => {
            router.push(portalHome);
          }, 1500);
          return;
        } catch {
          // Fall through to sign-in prompt if profile resolution failed
        }
      }

      setIsAccepted(true);
      setTimeout(() => {
        router.push("/login");
      }, 2500);
    } catch (err: any) {
      setError(err.message || "Failed to accept invitation. Please try again.");
    } finally {
      setIsSubmitting(false);
    }
  };

  if (isLoading) {
    return (
      <div className="min-h-screen bg-slate-50 flex flex-col justify-center py-12 sm:px-6 lg:px-8">
        <div className="sm:mx-auto sm:w-full sm:max-w-md text-center">
          <div className="w-10 h-10 border-4 border-indigo-600 border-t-transparent rounded-full animate-spin mx-auto mb-4" />
          <h2 className="text-base font-semibold text-slate-900">Validating Invitation...</h2>
          <p className="text-xs text-slate-500 mt-1">
            Checking your membership credentials with the facility.
          </p>
        </div>
      </div>
    );
  }

  if (error && !invitation) {
    return (
      <div className="min-h-screen bg-slate-50 flex flex-col justify-center py-12 sm:px-6 lg:px-8">
        <div className="sm:mx-auto sm:w-full sm:max-w-md">
          <div className="bg-white py-8 px-6 shadow-sm border border-slate-200 rounded-xl text-center space-y-4">
            <div className="w-12 h-12 bg-rose-50 text-rose-600 rounded-full flex items-center justify-center mx-auto">
              <AlertCircle className="w-6 h-6" />
            </div>
            <h2 className="text-lg font-bold text-slate-900">Invalid or Expired Link</h2>
            <p className="text-sm text-slate-600">{error}</p>
            <p className="text-xs text-slate-500 bg-slate-50 border border-slate-200 rounded-lg p-3 text-left">
              <strong>Tip:</strong> If multiple invitations were sent, only the latest link remains
              valid. You can ask your Laboratory Administrator to click <strong>Resend</strong>{" "}
              under <strong>Employees</strong> in the Lab Portal to receive a fresh single-use
              activation link.
            </p>
            <div className="pt-2 flex flex-col gap-2">
              <Link
                href="/login"
                className="inline-flex justify-center w-full px-4 py-2 text-sm font-medium text-white bg-indigo-600 rounded-lg hover:bg-indigo-700 transition"
              >
                Go to Sign In
              </Link>
            </div>
          </div>
        </div>
      </div>
    );
  }

  if (isAccepted) {
    return (
      <div className="min-h-screen bg-slate-50 flex flex-col justify-center py-12 sm:px-6 lg:px-8">
        <div className="sm:mx-auto sm:w-full sm:max-w-md">
          <div className="bg-white py-8 px-6 shadow-sm border border-slate-200 rounded-xl text-center space-y-4">
            <div className="w-12 h-12 bg-emerald-50 text-emerald-600 rounded-full flex items-center justify-center mx-auto">
              <CheckCircle2 className="w-6 h-6" />
            </div>
            <h2 className="text-xl font-bold text-slate-900">Account Activated!</h2>
            <p className="text-sm text-slate-600">
              Welcome to <span className="font-semibold">{invitation?.laboratory_name}</span>. Your
              laboratory account and login password have been successfully configured. Redirecting
              you to sign in...
            </p>
            <div className="pt-4">
              <Link
                href="/login"
                className="inline-flex justify-center w-full px-4 py-2 text-sm font-medium text-white bg-indigo-600 rounded-lg hover:bg-indigo-700"
              >
                Sign In Now
              </Link>
            </div>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-slate-50 flex flex-col justify-center py-12 sm:px-6 lg:px-8">
      <div className="sm:mx-auto sm:w-full sm:max-w-md">
        <div className="text-center">
          <div className="w-12 h-12 bg-indigo-600 text-white rounded-xl flex items-center justify-center mx-auto mb-3 shadow-md">
            <Building2 className="w-6 h-6" />
          </div>
          <h2 className="text-2xl font-bold text-slate-900">Join Laboratory Facility</h2>
          <p className="text-sm text-slate-600 mt-1">
            You have been invited to join{" "}
            <span className="font-semibold text-slate-900">{invitation?.laboratory_name}</span>
          </p>
        </div>

        <div className="mt-8 bg-white py-8 px-6 shadow-sm border border-slate-200 rounded-xl sm:px-8">
          {/* Invitation Details Banner */}
          <div className="bg-slate-50 rounded-lg p-4 border border-slate-200 mb-6 space-y-2 text-xs">
            <div className="flex justify-between">
              <span className="text-slate-500">Official Email:</span>
              <span className="font-mono font-medium text-slate-900">{invitation?.email}</span>
            </div>
            {invitation?.designation && (
              <div className="flex justify-between">
                <span className="text-slate-500">Designation:</span>
                <span className="font-medium text-slate-900">{invitation.designation}</span>
              </div>
            )}
            <div className="flex justify-between">
              <span className="text-slate-500">Assigned Roles:</span>
              <span className="font-medium text-indigo-600">
                {invitation?.role_names.join(", ") || "Staff Member"}
              </span>
            </div>
            {invitation?.section_names && invitation.section_names.length > 0 && (
              <div className="flex justify-between">
                <span className="text-slate-500">Testing Sections:</span>
                <span className="font-medium text-slate-900">
                  {invitation.section_names.join(", ")}
                </span>
              </div>
            )}
          </div>

          {error && (
            <div className="mb-4 p-3 bg-rose-50 border border-rose-200 rounded-lg text-xs text-rose-700 flex items-center gap-2">
              <AlertCircle className="w-4 h-4 shrink-0" />
              <span>{error}</span>
            </div>
          )}

          <form onSubmit={handleSubmit} className="space-y-4">
            {/* Full Legal Name */}
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">
                Your Full Legal Name <span className="text-rose-500">*</span>
              </label>
              <div className="relative">
                <User className="w-4 h-4 text-slate-400 absolute left-3 top-3" />
                <input
                  type="text"
                  required
                  placeholder="e.g. Dr. Alex Johnson"
                  value={fullName}
                  onChange={(e) => setFullName(e.target.value)}
                  className="w-full pl-9 pr-3 py-2 text-sm border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-indigo-500"
                />
              </div>
            </div>

            {/* Existing User Hint & Option */}
            {invitation?.is_existing_user && (
              <div className="p-3 bg-indigo-50/70 border border-indigo-100 rounded-lg text-xs text-indigo-900 space-y-2">
                <div className="flex items-start gap-2">
                  <Info className="w-4 h-4 text-indigo-600 shrink-0 mt-0.5" />
                  <div>
                    <span className="font-semibold">Registered User Identity:</span> This email
                    already exists in the platform. You can set a password below to configure your
                    login credentials, or keep your existing password.
                  </div>
                </div>
                <label className="flex items-center gap-2 pt-1 font-medium text-indigo-800 cursor-pointer select-none">
                  <input
                    type="checkbox"
                    checked={keepExistingPassword}
                    onChange={(e) => setKeepExistingPassword(e.target.checked)}
                    className="w-4 h-4 rounded text-indigo-600 border-indigo-300 focus:ring-indigo-500"
                  />
                  <span>I know my existing password and want to keep it</span>
                </label>
              </div>
            )}

            {/* Password Creation Step */}
            {shouldSetPassword && (
              <>
                <div>
                  <div className="flex items-center justify-between mb-1">
                    <label className="block text-xs font-medium text-slate-700">
                      Create Login Password <span className="text-rose-500">*</span>
                    </label>
                    <span className="text-[11px] text-slate-400">Min. 12 characters</span>
                  </div>
                  <div className="relative">
                    <Lock className="w-4 h-4 text-slate-400 absolute left-3 top-3" />
                    <input
                      type={showPassword ? "text" : "password"}
                      required
                      placeholder="Enter a secure password"
                      value={password}
                      onChange={(e) => setPassword(e.target.value)}
                      className="w-full pl-9 pr-10 py-2 text-sm border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-indigo-500"
                    />
                    <button
                      type="button"
                      onClick={() => setShowPassword(!showPassword)}
                      className="absolute right-3 top-2.5 text-slate-400 hover:text-slate-600 focus:outline-none"
                    >
                      {showPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                    </button>
                  </div>
                  <PasswordStrengthMeter
                    password={password}
                    confirmPassword={confirmPassword}
                    showConfirmCheck={true}
                  />
                </div>

                <div>
                  <label className="block text-xs font-medium text-slate-700 mb-1">
                    Confirm Password <span className="text-rose-500">*</span>
                  </label>
                  <div className="relative">
                    <Lock className="w-4 h-4 text-slate-400 absolute left-3 top-3" />
                    <input
                      type={showConfirmPassword ? "text" : "password"}
                      required
                      placeholder="Re-enter your password"
                      value={confirmPassword}
                      onChange={(e) => setConfirmPassword(e.target.value)}
                      className="w-full pl-9 pr-10 py-2 text-sm border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-indigo-500"
                    />
                    <button
                      type="button"
                      onClick={() => setShowConfirmPassword(!showConfirmPassword)}
                      className="absolute right-3 top-2.5 text-slate-400 hover:text-slate-600 focus:outline-none"
                    >
                      {showConfirmPassword ? (
                        <EyeOff className="w-4 h-4" />
                      ) : (
                        <Eye className="w-4 h-4" />
                      )}
                    </button>
                  </div>
                  {confirmPassword && password !== confirmPassword && (
                    <p className="text-[11px] text-rose-500 mt-1">Passwords do not match</p>
                  )}
                </div>
              </>
            )}

            {invitation?.mfa_required && (
              <div>
                <label className="block text-xs font-medium text-slate-700 mb-1">
                  TOTP Authenticator Code (MFA Enforced)
                </label>
                <div className="relative">
                  <KeyRound className="w-4 h-4 text-slate-400 absolute left-3 top-3" />
                  <input
                    type="text"
                    maxLength={6}
                    placeholder="6-digit authenticator code"
                    value={totpCode}
                    onChange={(e) => setTotpCode(e.target.value)}
                    className="w-full pl-9 pr-3 py-2 text-sm font-mono border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-indigo-500"
                  />
                </div>
                <p className="text-[11px] text-slate-500 mt-1">
                  This facility enforces multi-factor authentication.
                </p>
              </div>
            )}

            <button
              type="submit"
              disabled={isSubmitting}
              className="w-full flex justify-center items-center gap-2 py-2.5 px-4 border border-transparent rounded-lg shadow-sm text-sm font-medium text-white bg-indigo-600 hover:bg-indigo-700 focus:outline-none focus:ring-2 focus:ring-offset-2 focus:ring-indigo-500 disabled:opacity-50 transition-colors"
            >
              {isSubmitting ? (
                <>
                  <span className="w-4 h-4 border-2 border-white/20 border-t-white rounded-full animate-spin" />
                  Activating Account...
                </>
              ) : (
                <>
                  <UserCheck className="w-4 h-4" />
                  {shouldSetPassword
                    ? "Set Password & Activate Account"
                    : "Accept Invitation & Activate"}
                </>
              )}
            </button>
          </form>
        </div>
      </div>
    </div>
  );
}

export default function AcceptInvitationPage() {
  return (
    <Suspense
      fallback={
        <div className="min-h-screen bg-slate-50 flex items-center justify-center">
          <div className="w-8 h-8 border-3 border-indigo-600 border-t-transparent rounded-full animate-spin" />
        </div>
      }
    >
      <AcceptInvitationContent />
    </Suspense>
  );
}
