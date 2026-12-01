"use client";

import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { AlertCircle, ArrowLeft, Building2, Eye, EyeOff, Lock, Mail } from "lucide-react";
import { api } from "@/services/api";
import { useToast } from "@/components/ui/Toast";

export default function CustomerPortalLoginPage() {
  const router = useRouter();
  const { error: toastError, success: toastSuccess } = useToast();

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setIsSubmitting(true);
    setErrorMsg(null);
    api.setAccessToken(null);

    try {
      const res = (await api.post("/api/v1/customer-portal/auth/login", {
        email: email.trim().toLowerCase(),
        password,
      })) as any;

      if (res?.access_token) {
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

      toastSuccess("Signed In", "Welcome to the Imperium LIMS Customer Portal.");
      router.push("/customer/dashboard");
    } catch (err: any) {
      const msg = err?.message || "Invalid email or password.";
      setErrorMsg(msg);
      toastError("Sign In Failed", msg);
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <div className="min-h-screen flex items-center justify-center p-4 bg-[#EDF0F3]/40">
      <div className="max-w-md w-full space-y-5">
        <div className="text-center space-y-1.5">
          <div className="w-11 h-11 rounded-2xl bg-[#003EED] text-white flex items-center justify-center mx-auto shadow-sm">
            <Building2 className="w-6 h-6" />
          </div>
          <h1 className="text-xl font-bold text-[#0E0E0F] tracking-tight">
            Customer Portal Sign In
          </h1>
          <p className="text-xs text-[#8794A2]">
            Track sample consignments, testing stages, and results with your client credentials.
          </p>
        </div>

        <div className="bg-white rounded-2xl border border-[#EDF0F3] shadow-sm p-6 space-y-4">
          {errorMsg && (
            <div className="bg-rose-50 border border-rose-200 text-rose-700 px-3.5 py-2.5 rounded-xl text-xs font-medium flex items-start gap-2">
              <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />
              <span>{errorMsg}</span>
            </div>
          )}

          <form onSubmit={handleSubmit} className="space-y-4">
            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">
                Registered Customer Email
              </label>
              <div className="relative">
                <Mail className="w-4 h-4 text-slate-400 absolute left-3 top-3" />
                <input
                  type="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="billing@company.com"
                  className="w-full pl-9 pr-3 py-2.5 text-sm border border-slate-300 rounded-xl focus:outline-none focus:ring-2 focus:ring-[#003EED]/25 focus:border-[#003EED]"
                />
              </div>
            </div>

            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">Password</label>
              <div className="relative">
                <Lock className="w-4 h-4 text-slate-400 absolute left-3 top-3" />
                <input
                  type={showPassword ? "text" : "password"}
                  required
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="Enter your password"
                  className="w-full pl-9 pr-10 py-2.5 text-sm border border-slate-300 rounded-xl focus:outline-none focus:ring-2 focus:ring-[#003EED]/25 focus:border-[#003EED]"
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

            <button
              type="submit"
              disabled={isSubmitting}
              className="w-full py-2.5 px-4 rounded-xl bg-[#003EED] text-white text-xs font-bold hover:bg-[#0032C2] transition-colors shadow-sm disabled:opacity-60"
            >
              {isSubmitting ? "Signing In..." : "Sign In to Customer Portal"}
            </button>
          </form>

          <div className="pt-2 border-t border-slate-100 flex items-center justify-between text-xs">
            <Link
              href="/login"
              className="inline-flex items-center gap-1 text-[#8794A2] hover:text-[#0E0E0F] font-medium"
            >
              <ArrowLeft className="w-3.5 h-3.5" />
              Unified Portal Login
            </Link>
            <span className="text-[11px] text-[#8794A2]">Need access? Ask your Lab Admin</span>
          </div>
        </div>
      </div>
    </div>
  );
}
