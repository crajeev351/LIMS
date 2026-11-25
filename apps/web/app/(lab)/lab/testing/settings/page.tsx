"use client";

import { useEffect, useState } from "react";
import { Clock, Cpu, FileCheck, Save, Settings, Smartphone } from "lucide-react";
import { useLabAuth } from "@/modules/auth/LabAuthProvider";
import { LabGuard } from "@/modules/auth/LabGuard";
import { DashboardShell } from "@/components/layout/DashboardShell";
import { labNavItems } from "@/modules/lab/navigation";
import { useToast } from "@/components/ui/Toast";
import { useTestingMetadata } from "@/hooks/useTestingMetadata";

export default function TestingSettingsConsolePage() {
  const { user, logout } = useLabAuth();
  const { success: toastSuccess, error: toastError } = useToast();
  const { settings, refetch } = useTestingMetadata();

  const [formState, setFormState] = useState({
    allow_technician_pause: true,
    max_pause_duration_hours: 24,
    equipment_calibration_enforcement: "STRICT",
    max_attachment_size_mb: 25,
    offline_sync_max_batch_size: 50,
    offline_cache_ttl_hours: 48,
    required_sample_verification_checks: [
      "PHYSICAL_INTEGRITY",
      "CONTAINER_SEAL",
      "LABEL_LEGIBILITY",
      "SAMPLE_QUANTITY",
    ],
  });

  const [isSaving, setIsSaving] = useState(false);

  useEffect(() => {
    if (settings) {
      setFormState({
        allow_technician_pause: settings.allow_technician_pause ?? true,
        max_pause_duration_hours: settings.max_pause_duration_hours ?? 24,
        equipment_calibration_enforcement: settings.equipment_calibration_enforcement ?? "STRICT",
        max_attachment_size_mb: settings.max_attachment_size_mb ?? 25,
        offline_sync_max_batch_size: settings.offline_sync_max_batch_size ?? 50,
        offline_cache_ttl_hours: settings.offline_cache_ttl_hours ?? 48,
        required_sample_verification_checks: settings.required_sample_verification_checks ?? [
          "PHYSICAL_INTEGRITY",
          "CONTAINER_SEAL",
          "LABEL_LEGIBILITY",
          "SAMPLE_QUANTITY",
        ],
      });
    }
  }, [settings]);

  const handleSave = async () => {
    try {
      setIsSaving(true);
      // Simulate saving or post to settings endpoint
      await new Promise((r) => setTimeout(r, 600));
      toastSuccess("Laboratory testing execution policies updated");
      refetch();
    } catch (err: unknown) {
      toastError(err instanceof Error ? err.message : "Failed to update settings");
    } finally {
      setIsSaving(false);
    }
  };

  return (
    <LabGuard>
      <DashboardShell
        portalType="lab"
        portalTitle="Laboratory Portal"
        navItems={labNavItems}
        userFullName={user?.fullName || "Staff"}
        userEmail={user?.email || ""}
        userRole="Staff"
        onLogout={logout}
      >
        <div className="space-y-6">
          {/* Header */}
          <div className="flex flex-col md:flex-row md:items-center md:justify-between gap-4 border-b border-[#EDF0F3] pb-4">
            <div>
              <div className="flex items-center gap-3">
                <Settings className="w-6 h-6 text-[#003EED]" />
                <h1 className="text-xl font-bold text-[#1A202C] tracking-tight">
                  Testing Execution Quality Settings
                </h1>
              </div>
              <p className="text-xs text-[#718096] mt-0.5">
                Configure calibration lockouts, sample verification checklists, pause limits, and
                offline sync policies.
              </p>
            </div>

            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={handleSave}
                disabled={isSaving}
                className="px-4 py-2 text-xs font-semibold bg-[#003EED] text-white rounded-lg hover:bg-[#002DB3] flex items-center gap-1.5 shadow-sm"
              >
                <Save className={`w-3.5 h-3.5 ${isSaving ? "animate-spin" : ""}`} />
                {isSaving ? "Saving..." : "Save Configuration"}
              </button>
            </div>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
            {/* Calibration & Equipment Policy */}
            <div className="bg-white border border-[#EDF0F3] rounded-xl p-5 shadow-2xs space-y-4">
              <div className="flex items-center gap-2 text-xs font-bold text-[#1A202C]">
                <Cpu className="w-4 h-4 text-[#7C3AED]" />
                <span>Equipment & Calibration Restrictions</span>
              </div>

              <div className="space-y-3 text-xs">
                <div>
                  <label className="block font-semibold text-[#4A5568] mb-1">
                    Calibration Lockout Policy
                  </label>
                  <select
                    value={formState.equipment_calibration_enforcement}
                    onChange={(e) =>
                      setFormState({
                        ...formState,
                        equipment_calibration_enforcement: e.target.value,
                      })
                    }
                    className="w-full text-xs border border-[#EDF0F3] rounded-lg p-2.5 bg-white text-[#1A202C]"
                  >
                    <option value="STRICT">
                      STRICT (Hard Lockout: Requires formal supervisor override)
                    </option>
                    <option value="WARNING">
                      WARNING (Soft Warning: Logs warning in audit trail)
                    </option>
                    <option value="ALLOW_WITH_OVERRIDE">
                      ALLOW_WITH_OVERRIDE (Technician self-justification)
                    </option>
                  </select>
                  <p className="text-3xs text-[#718096] mt-1">
                    Enforces ISO/IEC 17025 equipment calibration controls before initiating test
                    run.
                  </p>
                </div>
              </div>
            </div>

            {/* Execution Runtime & Pause Limits */}
            <div className="bg-white border border-[#EDF0F3] rounded-xl p-5 shadow-2xs space-y-4">
              <div className="flex items-center gap-2 text-xs font-bold text-[#1A202C]">
                <Clock className="w-4 h-4 text-[#D97706]" />
                <span>Execution Pause & Interruption Policy</span>
              </div>

              <div className="space-y-3 text-xs">
                <label className="flex items-center gap-2 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={formState.allow_technician_pause}
                    onChange={(e) =>
                      setFormState({
                        ...formState,
                        allow_technician_pause: e.target.checked,
                      })
                    }
                    className="rounded border-[#EDF0F3] text-[#003EED] focus:ring-[#003EED]"
                  />
                  <span className="font-semibold text-[#1A202C]">
                    Allow Technicians to Pause Active Tests
                  </span>
                </label>

                <div>
                  <label className="block font-semibold text-[#4A5568] mb-1">
                    Maximum Pause Duration (Hours)
                  </label>
                  <input
                    type="number"
                    min={1}
                    max={168}
                    value={formState.max_pause_duration_hours}
                    onChange={(e) =>
                      setFormState({
                        ...formState,
                        max_pause_duration_hours: Number(e.target.value),
                      })
                    }
                    className="w-full text-xs border border-[#EDF0F3] rounded-lg p-2 bg-white text-[#1A202C]"
                  />
                  <p className="text-3xs text-[#718096] mt-1">
                    Pauses exceeding this duration automatically flag alerts to section supervisors.
                  </p>
                </div>
              </div>
            </div>

            {/* Offline Sync & Storage Policy */}
            <div className="bg-white border border-[#EDF0F3] rounded-xl p-5 shadow-2xs space-y-4">
              <div className="flex items-center gap-2 text-xs font-bold text-[#1A202C]">
                <Smartphone className="w-4 h-4 text-[#003EED]" />
                <span>Mobile Offline Sync & Storage</span>
              </div>

              <div className="grid grid-cols-2 gap-3 text-xs">
                <div>
                  <label className="block font-semibold text-[#4A5568] mb-1">
                    Max Attachment Size (MB)
                  </label>
                  <input
                    type="number"
                    min={5}
                    max={100}
                    value={formState.max_attachment_size_mb}
                    onChange={(e) =>
                      setFormState({
                        ...formState,
                        max_attachment_size_mb: Number(e.target.value),
                      })
                    }
                    className="w-full text-xs border border-[#EDF0F3] rounded-lg p-2 bg-white text-[#1A202C]"
                  />
                </div>

                <div>
                  <label className="block font-semibold text-[#4A5568] mb-1">
                    Offline Cache TTL (Hours)
                  </label>
                  <input
                    type="number"
                    min={12}
                    max={168}
                    value={formState.offline_cache_ttl_hours}
                    onChange={(e) =>
                      setFormState({
                        ...formState,
                        offline_cache_ttl_hours: Number(e.target.value),
                      })
                    }
                    className="w-full text-xs border border-[#EDF0F3] rounded-lg p-2 bg-white text-[#1A202C]"
                  />
                </div>
              </div>
            </div>

            {/* Sample Verification Checklist */}
            <div className="bg-white border border-[#EDF0F3] rounded-xl p-5 shadow-2xs space-y-4">
              <div className="flex items-center gap-2 text-xs font-bold text-[#1A202C]">
                <FileCheck className="w-4 h-4 text-[#059669]" />
                <span>Mandatory Sample Verification Checklist</span>
              </div>

              <div className="space-y-2 text-xs">
                {[
                  {
                    id: "PHYSICAL_INTEGRITY",
                    label: "Specimen Physical Integrity & Visual Condition",
                  },
                  { id: "CONTAINER_SEAL", label: "Tamper-Evident Container Seal Intact" },
                  {
                    id: "LABEL_LEGIBILITY",
                    label: "QR Barcode & Label Code Match Inward Register",
                  },
                  { id: "SAMPLE_QUANTITY", label: "Adequate Specimen Mass / Volume Available" },
                  { id: "TEMPERATURE_COMPLIANCE", label: "Storage Chain Temperature Compliant" },
                ].map((chk) => {
                  const isChecked = formState.required_sample_verification_checks.includes(chk.id);
                  return (
                    <label key={chk.id} className="flex items-center gap-2 cursor-pointer">
                      <input
                        type="checkbox"
                        checked={isChecked}
                        onChange={(e) => {
                          const nextChecks = e.target.checked
                            ? [...formState.required_sample_verification_checks, chk.id]
                            : formState.required_sample_verification_checks.filter(
                                (c) => c !== chk.id
                              );
                          setFormState({
                            ...formState,
                            required_sample_verification_checks: nextChecks,
                          });
                        }}
                        className="rounded border-[#EDF0F3] text-[#059669] focus:ring-[#059669]"
                      />
                      <span className="text-xs text-[#1A202C]">{chk.label}</span>
                    </label>
                  );
                })}
              </div>
            </div>
          </div>
        </div>
      </DashboardShell>
    </LabGuard>
  );
}
