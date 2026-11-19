"use client";

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { AlertCircle, Eye, EyeOff, ShieldCheck, UserPlus, X } from "lucide-react";
import { api } from "@/services/api";
import { useToast } from "@/components/ui/Toast";

export interface InvitePlatformUserModalProps {
  isOpen: boolean;
  onClose: () => void;
  onSuccess?: () => void;
}

export function InvitePlatformUserModal({
  isOpen,
  onClose,
  onSuccess,
}: InvitePlatformUserModalProps) {
  const { success: toastSuccess, error: toastError } = useToast();

  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [phone, setPhone] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [roleId, setRoleId] = useState("");
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);

  const { data: roles = [] } = useQuery({
    queryKey: ["super-admin", "roles"],
    queryFn: () => api.getPlatformRoles(),
    enabled: isOpen,
  });

  // Filter out automated test-generated roles (e.g. NO_PERM_*, TEST_*, READ_ONLY_*) to display a clean, human-friendly list
  const filteredRoles = roles.filter(
    (r) =>
      r.is_system ||
      (!r.name.startsWith("NO_PERM_") &&
        !r.name.startsWith("TEST_") &&
        !r.name.startsWith("READ_ONLY_") &&
        !r.code.startsWith("NO_PERM_") &&
        !r.code.startsWith("TEST_") &&
        !r.code.startsWith("READ_ONLY_"))
  );
  const availableRoles = filteredRoles.length > 0 ? filteredRoles : roles;

  if (!isOpen) return null;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setFormError(null);

    if (!fullName.trim() || !email.trim()) {
      setFormError("Full name and official email are required.");
      return;
    }

    if (!roleId && availableRoles.length > 0) {
      setFormError("Please select a platform role for this administrator.");
      return;
    }

    try {
      setIsSubmitting(true);
      await api.createPlatformUser({
        full_name: fullName.trim(),
        email: email.trim().toLowerCase(),
        phone: phone.trim() || undefined,
        role_id: roleId || (availableRoles[0]?.id ?? ""),
        password: password.trim() || undefined,
      });

      toastSuccess(
        "Platform Admin Invited",
        `An invitation and enrollment email has been queued for ${email}.`
      );
      onSuccess?.();
      onClose();
    } catch (err: any) {
      setFormError(err?.message || "Failed to create user");
      toastError("Invitation Failed", err?.message || "Operation failed");
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-[#0E0E0F]/40 backdrop-blur-sm animate-in fade-in">
      <div className="glass-modal max-w-md w-full p-6 space-y-5 rounded-2xl shadow-xl border border-[#EDF0F3] bg-white">
        <div className="flex items-start justify-between gap-3 border-b border-[#EDF0F3] pb-4">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-xl bg-[#003EED]/10 text-[#003EED] border border-[#003EED]/20 flex items-center justify-center shrink-0">
              <UserPlus className="w-5 h-5 text-[#003EED]" />
            </div>
            <div>
              <h3 className="text-base font-bold text-[#0E0E0F]">Invite Super Admin User</h3>
              <p className="text-xs text-[#8794A2] mt-0.5">
                Grant elevated governance credentials with mandatory MFA enrollment.
              </p>
            </div>
          </div>
          <button
            onClick={onClose}
            className="p-1 rounded-lg text-[#8794A2] hover:text-[#0E0E0F] hover:bg-[#EDF0F3] transition"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        {formError && (
          <div className="p-3 rounded-xl bg-[#EF4444]/10 border border-[#EF4444]/30 text-xs text-[#B91C1C] flex items-start gap-2.5">
            <AlertCircle className="w-4 h-4 text-[#EF4444] shrink-0 mt-0.5" />
            <span>{formError}</span>
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-4 text-xs">
          <div>
            <label className="block font-semibold text-[#0E0E0F] mb-1">Full Name *</label>
            <input
              type="text"
              placeholder="e.g. Dr. Rajesh Sharma"
              value={fullName}
              onChange={(e) => setFullName(e.target.value)}
              className="w-full px-3 py-2 rounded-xl border border-[#EDF0F3] bg-white text-[#0E0E0F] placeholder:text-[#8794A2] focus:outline-none focus:ring-2 focus:ring-[#003EED]/10 focus:border-[#003EED]"
            />
          </div>

          <div>
            <label className="block font-semibold text-[#0E0E0F] mb-1">
              Official Email Address *
            </label>
            <input
              type="email"
              placeholder="admin@imperiumlims.internal"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              className="w-full px-3 py-2 rounded-xl border border-[#EDF0F3] bg-white text-[#0E0E0F] placeholder:text-[#8794A2] focus:outline-none focus:ring-2 focus:ring-[#003EED]/10 focus:border-[#003EED]"
            />
          </div>

          <div>
            <label className="block font-semibold text-[#0E0E0F] mb-1">
              Phone Number (Optional)
            </label>
            <input
              type="tel"
              placeholder="+91 98765 43210"
              value={phone}
              onChange={(e) => setPhone(e.target.value)}
              className="w-full px-3 py-2 rounded-xl border border-[#EDF0F3] bg-white text-[#0E0E0F] placeholder:text-[#8794A2] focus:outline-none focus:ring-2 focus:ring-[#003EED]/10 focus:border-[#003EED]"
            />
          </div>

          <div>
            <div className="flex items-center justify-between mb-1">
              <label className="block font-semibold text-[#0E0E0F]">
                Initial Password (Optional)
              </label>
              <span className="text-[10px] text-[#8794A2]">Min 8 chars, 1 uppercase, 1 symbol</span>
            </div>
            <div className="relative">
              <input
                type={showPassword ? "text" : "password"}
                placeholder="Leave blank to auto-generate"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                className="w-full pl-3 pr-10 py-2 rounded-xl border border-[#EDF0F3] bg-white text-[#0E0E0F] placeholder:text-[#8794A2] focus:outline-none focus:ring-2 focus:ring-[#003EED]/10 focus:border-[#003EED]"
              />
              <button
                type="button"
                onClick={() => setShowPassword(!showPassword)}
                className="absolute right-3 top-1/2 -translate-y-1/2 text-[#8794A2] hover:text-[#0E0E0F] transition"
              >
                {showPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
              </button>
            </div>
            <p className="text-[11px] text-[#8794A2] mt-1">
              If left blank, a secure temporary password will be generated automatically.
            </p>
          </div>

          <div>
            <label className="block font-semibold text-[#0E0E0F] mb-1">
              Platform Role Assignment *
            </label>
            <select
              value={roleId}
              onChange={(e) => setRoleId(e.target.value)}
              className="w-full px-3 py-2 rounded-xl border border-[#EDF0F3] bg-white text-[#0E0E0F] focus:outline-none focus:ring-2 focus:ring-[#003EED]/10 focus:border-[#003EED]"
            >
              <option value="">Select a role...</option>
              {availableRoles.map((r) => (
                <option key={r.id} value={r.id}>
                  {r.name} ({r.code})
                </option>
              ))}
            </select>
          </div>

          <div className="p-3 rounded-xl bg-[#EDF0F3]/40 border border-[#EDF0F3] flex items-center gap-2 text-[#0E0E0F]">
            <ShieldCheck className="w-4 h-4 text-[#003EED] shrink-0" />
            <span className="text-[11px] leading-relaxed">
              Upon account creation, the user will be forced to complete 2FA TOTP setup on their
              initial sign-in.
            </span>
          </div>

          <div className="flex items-center justify-end gap-3 pt-3 border-t border-[#EDF0F3]">
            <button
              type="button"
              onClick={onClose}
              disabled={isSubmitting}
              className="px-4 py-2 rounded-xl text-xs font-semibold text-[#0E0E0F] hover:bg-[#EDF0F3] transition"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={isSubmitting}
              className="px-5 py-2 rounded-xl text-xs font-semibold text-white bg-[#003EED] hover:bg-[#0033C7] shadow-xs transition disabled:opacity-50"
            >
              {isSubmitting ? "Inviting..." : "Send Invitation"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
