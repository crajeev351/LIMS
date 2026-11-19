"use client";

import { useEffect, useState } from "react";
import { CheckCircle2, Sparkles, X } from "lucide-react";
import { api } from "@/services/api";
import { useToast } from "@/components/ui/Toast";

interface BookLiveDemoModalProps {
  isOpen: boolean;
  onClose: () => void;
}

export function BookLiveDemoModal({ isOpen, onClose }: BookLiveDemoModalProps) {
  const { success: toastSuccess, error: toastError } = useToast();

  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [phone, setPhone] = useState("");
  const [labName, setLabName] = useState("");
  const [roleDesignation, setRoleDesignation] = useState("");
  const [dailyTestVolume, setDailyTestVolume] = useState("");
  const [preferredDate, setPreferredDate] = useState("");
  const [preferredTimeSlot, setPreferredTimeSlot] = useState("Any convenient time");
  const [specificNeeds, setSpecificNeeds] = useState("");

  const [isSubmitting, setIsSubmitting] = useState(false);
  const [isSubmitted, setIsSubmitted] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);

  const [roleOptions, setRoleOptions] = useState<string[]>([
    "Laboratory Director / Owner",
    "Consultant Pathologist",
    "Chief Biochemist / Microbiologist",
    "Laboratory Operations Manager",
    "Quality Manager (NABL/CAP)",
    "Senior Medical Technologist",
    "Healthcare IT / Administrator",
    "Other",
  ]);

  const [volumeOptions, setVolumeOptions] = useState<string[]>([
    "< 100 tests / day (Small Lab / Collection Center)",
    "100 - 500 tests / day (Medium Diagnostic Lab)",
    "500 - 2,000 tests / day (Large Pathology Center)",
    "2,000+ tests / day (Multi-branch / Hospital Chain)",
  ]);

  useEffect(() => {
    async function loadOptions() {
      try {
        const res = await api.getPublicDemoOptions();
        if (res.roles?.length) setRoleOptions(res.roles);
        if (res.volumes?.length) setVolumeOptions(res.volumes);
      } catch {
        // Fallback to default presets
      }
    }
    if (isOpen) {
      loadOptions();
    }
  }, [isOpen]);

  const handleClose = () => {
    setIsSubmitted(false);
    setFormError(null);
    onClose();
  };

  useEffect(() => {
    if (!isOpen) return;
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") handleClose();
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [isOpen]);

  if (!isOpen) return null;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setFormError(null);

    if (
      !fullName.trim() ||
      !email.trim() ||
      !phone.trim() ||
      !labName.trim() ||
      !roleDesignation ||
      !dailyTestVolume
    ) {
      setFormError("Please fill in all mandatory fields marked with an asterisk (*).");
      return;
    }

    try {
      setIsSubmitting(true);

      // Collect screen resolution & device category
      const width = typeof window !== "undefined" ? window.screen?.width : 0;
      const height = typeof window !== "undefined" ? window.screen?.height : 0;
      const screen_resolution = width && height ? `${width} × ${height}` : undefined;

      const ua = typeof navigator !== "undefined" ? navigator.userAgent.toLowerCase() : "";
      let device_type = "PC / Desktop";
      if (/mobile|android|iphone|ipod/i.test(ua) || (width > 0 && width <= 640)) {
        device_type = "Mobile Phone";
      } else if (/ipad|tablet/i.test(ua) || (width > 640 && width <= 1024)) {
        device_type = "Tablet";
      } else if (width > 1024 && width <= 1536) {
        device_type = "Laptop";
      } else if (width > 1536) {
        device_type = "PC / Desktop";
      }

      await api.submitDemoBooking({
        full_name: fullName.trim(),
        email: email.trim().toLowerCase(),
        phone: phone.trim(),
        lab_name: labName.trim(),
        role_designation: roleDesignation,
        daily_test_volume: dailyTestVolume,
        preferred_date: preferredDate || null,
        preferred_time_slot: preferredTimeSlot || null,
        specific_needs: specificNeeds.trim() || null,
        screen_resolution,
        device_type,
      });

      setIsSubmitted(true);
      toastSuccess(
        "Demo Request Confirmed",
        "Our clinical diagnostics team will connect with you shortly."
      );
    } catch (err: any) {
      setFormError(err?.message || "Failed to submit demo request. Please try again.");
      toastError("Submission Error", err?.message || "Could not record inquiry.");
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <div
      onClick={(e) => {
        if (e.target === e.currentTarget) handleClose();
      }}
      className="fixed inset-0 z-50 flex items-center justify-center p-3 sm:p-4 bg-[#0E0E0F]/50 backdrop-blur-sm animate-in fade-in overflow-y-auto"
    >
      <div className="glass-modal max-w-lg w-full my-auto p-5 sm:p-6 space-y-3.5 rounded-2xl shadow-2xl border border-[#EDF0F3] bg-white relative max-h-[94vh] overflow-y-auto">
        {/* Close Button (Cross) */}
        <button
          type="button"
          onClick={handleClose}
          aria-label="Close modal"
          className="absolute top-3.5 right-3.5 z-20 w-7 h-7 rounded-full bg-[#EDF0F3] hover:bg-[#0E0E0F] text-[#0E0E0F] hover:text-white flex items-center justify-center transition shadow-xs cursor-pointer"
          title="Close (Esc)"
        >
          <X className="w-3.5 h-3.5 stroke-[2.5]" />
        </button>

        {isSubmitted ? (
          <div className="py-6 text-center space-y-3">
            <div className="w-12 h-12 rounded-xl bg-[#10B981]/10 text-[#10B981] border border-[#10B981]/20 mx-auto flex items-center justify-center shadow-xs">
              <CheckCircle2 className="w-6 h-6" />
            </div>
            <div className="space-y-1">
              <h3 className="text-xl font-bold text-[#0E0E0F] tracking-tight">
                Demo Request Confirmed!
              </h3>
              <p className="text-xs text-[#8794A2] max-w-sm mx-auto leading-relaxed">
                Thank you, <strong className="text-[#0E0E0F]">{fullName}</strong>. Our clinical
                solutions team has received the request for{" "}
                <strong className="text-[#0E0E0F]">{labName}</strong> and will reach out to schedule
                your 1-on-1 walkthrough.
              </p>
            </div>
            <div className="pt-2">
              <button
                type="button"
                onClick={handleClose}
                className="px-5 py-2 rounded-xl text-xs font-semibold text-white bg-[#003EED] hover:bg-[#0033C7] shadow-xs transition"
              >
                Close & Return to Home
              </button>
            </div>
          </div>
        ) : (
          <>
            {/* Compact Header */}
            <div className="text-center space-y-1 pr-6">
              <div className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-[10px] font-bold uppercase tracking-wider bg-[#EDF0F3] text-[#003EED] border border-[#EDF0F3]">
                <Sparkles className="w-3 h-3 text-[#003EED]" />
                <span>Personalized Diagnostic Walkthrough</span>
              </div>
              <h2 className="text-xl sm:text-2xl font-black text-[#0E0E0F] tracking-tight">
                Experience Imperium LIMS in Action
              </h2>
              <p className="text-xs text-[#8794A2] max-w-sm mx-auto leading-normal">
                Get a personalized 1-on-1 walkthrough customized for your laboratory scale and
                diagnostic workflow.
              </p>
            </div>

            {formError && (
              <div className="p-2.5 rounded-lg border border-[#EF4444]/30 bg-[#EF4444]/10 text-[11px] text-[#EF4444] font-medium leading-relaxed">
                {formError}
              </div>
            )}

            {/* Compact Form */}
            <form onSubmit={handleSubmit} className="space-y-2.5 text-xs">
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                <div>
                  <label className="block text-[11px] font-semibold text-[#0E0E0F] mb-0.5">
                    Full Name *
                  </label>
                  <input
                    type="text"
                    required
                    placeholder="e.g. Dr. Rajesh Sharma"
                    value={fullName}
                    onChange={(e) => setFullName(e.target.value)}
                    className="w-full px-3 py-1.5 rounded-lg border border-[#EDF0F3] bg-white text-xs text-[#0E0E0F] placeholder:text-[#8794A2] focus:outline-none focus:ring-2 focus:ring-[#003EED]/10 focus:border-[#003EED]"
                  />
                </div>

                <div>
                  <label className="block text-[11px] font-semibold text-[#0E0E0F] mb-0.5">
                    Official / Work Email *
                  </label>
                  <input
                    type="email"
                    required
                    placeholder="e.g. director@apexdiagnostics.in"
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    className="w-full px-3 py-1.5 rounded-lg border border-[#EDF0F3] bg-white text-xs text-[#0E0E0F] placeholder:text-[#8794A2] focus:outline-none focus:ring-2 focus:ring-[#003EED]/10 focus:border-[#003EED]"
                  />
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                <div>
                  <label className="block text-[11px] font-semibold text-[#0E0E0F] mb-0.5">
                    Phone / WhatsApp Number *
                  </label>
                  <input
                    type="tel"
                    required
                    placeholder="e.g. +91 98765 43210"
                    value={phone}
                    onChange={(e) => setPhone(e.target.value)}
                    className="w-full px-3 py-1.5 rounded-lg border border-[#EDF0F3] bg-white text-xs text-[#0E0E0F] placeholder:text-[#8794A2] focus:outline-none focus:ring-2 focus:ring-[#003EED]/10 focus:border-[#003EED]"
                  />
                </div>

                <div>
                  <label className="block text-[11px] font-semibold text-[#0E0E0F] mb-0.5">
                    Laboratory / Diagnostic Center *
                  </label>
                  <input
                    type="text"
                    required
                    placeholder="e.g. Apex Reference Lab"
                    value={labName}
                    onChange={(e) => setLabName(e.target.value)}
                    className="w-full px-3 py-1.5 rounded-lg border border-[#EDF0F3] bg-white text-xs text-[#0E0E0F] placeholder:text-[#8794A2] focus:outline-none focus:ring-2 focus:ring-[#003EED]/10 focus:border-[#003EED]"
                  />
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                <div>
                  <label className="block text-[11px] font-semibold text-[#0E0E0F] mb-0.5">
                    Your Role / Designation *
                  </label>
                  <select
                    required
                    value={roleDesignation}
                    onChange={(e) => setRoleDesignation(e.target.value)}
                    className="w-full px-3 py-1.5 rounded-lg border border-[#EDF0F3] bg-white text-xs text-[#0E0E0F] focus:outline-none focus:ring-2 focus:ring-[#003EED]/10 focus:border-[#003EED]"
                  >
                    <option value="">Select your designation...</option>
                    {roleOptions.map((opt) => (
                      <option key={opt} value={opt}>
                        {opt}
                      </option>
                    ))}
                  </select>
                </div>

                <div>
                  <label className="block text-[11px] font-semibold text-[#0E0E0F] mb-0.5">
                    Estimated Daily Test Volume *
                  </label>
                  <select
                    required
                    value={dailyTestVolume}
                    onChange={(e) => setDailyTestVolume(e.target.value)}
                    className="w-full px-3 py-1.5 rounded-lg border border-[#EDF0F3] bg-white text-xs text-[#0E0E0F] focus:outline-none focus:ring-2 focus:ring-[#003EED]/10 focus:border-[#003EED]"
                  >
                    <option value="">Select laboratory workload...</option>
                    {volumeOptions.map((opt) => (
                      <option key={opt} value={opt}>
                        {opt}
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                <div>
                  <label className="block text-[11px] font-semibold text-[#0E0E0F] mb-0.5">
                    Preferred Date (Optional)
                  </label>
                  <input
                    type="date"
                    value={preferredDate}
                    onChange={(e) => setPreferredDate(e.target.value)}
                    className="w-full px-3 py-1.5 rounded-lg border border-[#EDF0F3] bg-white text-xs text-[#0E0E0F] focus:outline-none focus:ring-2 focus:ring-[#003EED]/10 focus:border-[#003EED]"
                  />
                </div>

                <div>
                  <label className="block text-[11px] font-semibold text-[#0E0E0F] mb-0.5">
                    Preferred Time Slot
                  </label>
                  <select
                    value={preferredTimeSlot}
                    onChange={(e) => setPreferredTimeSlot(e.target.value)}
                    className="w-full px-3 py-1.5 rounded-lg border border-[#EDF0F3] bg-white text-xs text-[#0E0E0F] focus:outline-none focus:ring-2 focus:ring-[#003EED]/10 focus:border-[#003EED]"
                  >
                    <option value="Any convenient time">Any convenient time</option>
                    <option value="Morning (10:00 AM – 01:00 PM)">
                      Morning (10:00 AM – 01:00 PM)
                    </option>
                    <option value="Afternoon (01:00 PM – 04:00 PM)">
                      Afternoon (01:00 PM – 04:00 PM)
                    </option>
                    <option value="Evening (04:00 PM – 07:00 PM)">
                      Evening (04:00 PM – 07:00 PM)
                    </option>
                  </select>
                </div>
              </div>

              <div>
                <label className="block text-[11px] font-semibold text-[#0E0E0F] mb-0.5">
                  Specific Needs / Questions (Optional)
                </label>
                <textarea
                  rows={2}
                  placeholder="e.g. ASTM analyzer interfacing, automated barcode accessioning, multi-branch syncing..."
                  value={specificNeeds}
                  onChange={(e) => setSpecificNeeds(e.target.value)}
                  className="w-full px-3 py-1.5 rounded-lg border border-[#EDF0F3] bg-white text-xs text-[#0E0E0F] placeholder:text-[#8794A2] focus:outline-none focus:ring-2 focus:ring-[#003EED]/10 focus:border-[#003EED]"
                />
              </div>

              <div className="pt-1">
                <button
                  type="submit"
                  disabled={isSubmitting}
                  className="w-full py-2.5 px-5 rounded-xl text-xs font-bold text-white bg-[#003EED] hover:bg-[#0033C7] shadow-sm hover:shadow-md transition-all duration-200 disabled:opacity-50 flex items-center justify-center gap-2 cursor-pointer"
                >
                  <span>{isSubmitting ? "Submitting Inquiry..." : "Confirm Demo Request →"}</span>
                </button>
              </div>
            </form>
          </>
        )}
      </div>
    </div>
  );
}
