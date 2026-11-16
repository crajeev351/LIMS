"use client";

import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  Award,
  Building2,
  Code2,
  FileDigit,
  RefreshCw,
  Save,
  Settings,
  Sparkles,
} from "lucide-react";
import { api } from "@/services/api";
import { useLabAuth } from "@/modules/auth/LabAuthProvider";
import { LabGuard } from "@/modules/auth/LabGuard";
import { DashboardShell } from "@/components/layout/DashboardShell";
import { labNavItems } from "@/modules/lab/navigation";
import { useToast } from "@/components/ui/Toast";
import type { NumberPreviewResponse } from "@lims/shared-types";

export default function LabSettingsPage() {
  const { laboratory, user, logout } = useLabAuth();
  const { success: toastSuccess, error: toastError } = useToast();

  const [activeTab, setActiveTab] = useState<"profile" | "operations" | "numbering">("profile");
  const [isSaving, setIsSaving] = useState(false);

  // Profile Form State
  const [profileForm, setProfileForm] = useState({
    name: "",
    legal_name: "",
    gst_number: "",
    pan_number: "",
    contact_number: "",
    official_email: "",
    website: "",
    address_line1: "",
    address_line2: "",
    city: "",
    state: "",
    pincode: "",
    country: "India",
  });

  // Operational Settings Form State
  const [opsForm, setOpsForm] = useState({
    timezone: "Asia/Kolkata",
    date_format: "DD/MM/YYYY",
    time_format: "24H",
    currency_code: "INR",
    financial_year_start_month: 4,
    nabl_accreditation_number: "",
    nabl_valid_until: "",
    digital_signature_enabled: true,
    qr_code_verification_enabled: true,
  });

  // Numbering Sequence Builder State
  const [selectedEntity, setSelectedEntity] = useState<string>("SAMPLE");
  const [seqForm, setSeqForm] = useState({
    prefix: "IMP/SMP/{FY}/",
    suffix: "",
    padding_length: 5,
    reset_frequency: "FINANCIAL_YEAR",
  });
  const [previewData, setPreviewData] = useState<NumberPreviewResponse | null>(null);
  const [isPreviewLoading, setIsPreviewLoading] = useState(false);

  // Query Settings
  const {
    data: settingsData,
    refetch: refetchSettings,
    isFetching: isSettingsFetching,
  } = useQuery({
    queryKey: ["lab", "settings"],
    queryFn: () => api.getFullLabSettings(),
  });

  // Query Numbering Sequences
  const { data: sequencesData, refetch: refetchSequences } = useQuery({
    queryKey: ["lab", "numbering", "sequences"],
    queryFn: () => api.getNumberingSequences(),
  });

  // Populate form from fetched settings
  useEffect(() => {
    if (settingsData) {
      const p = settingsData.profile;
      setProfileForm({
        name: p.name || "",
        legal_name: p.legal_name || "",
        gst_number: p.gst_number || "",
        pan_number: p.pan_number || "",
        contact_number: p.contact_number || "",
        official_email: p.official_email || "",
        website: p.website || "",
        address_line1: p.address_line1 || "",
        address_line2: p.address_line2 || "",
        city: p.city || "",
        state: p.state || "",
        pincode: p.pincode || "",
        country: p.country || "India",
      });

      const ops = settingsData.operational_settings;
      setOpsForm({
        timezone: ops.timezone || "Asia/Kolkata",
        date_format: ops.date_format || "DD/MM/YYYY",
        time_format: ops.time_format || "24H",
        currency_code: ops.currency_code || "INR",
        financial_year_start_month: ops.financial_year_start_month || 4,
        nabl_accreditation_number: ops.nabl_accreditation_number || "",
        nabl_valid_until: ops.nabl_valid_until ? ops.nabl_valid_until.slice(0, 10) : "",
        digital_signature_enabled: ops.digital_signature_enabled ?? true,
        qr_code_verification_enabled: ops.qr_code_verification_enabled ?? true,
      });
    }
  }, [settingsData]);

  // Sync sequence form when selected entity changes
  useEffect(() => {
    if (sequencesData?.items) {
      const current = sequencesData.items.find((s) => s.entity_type === selectedEntity);
      if (current) {
        setSeqForm({
          prefix: current.prefix || "",
          suffix: current.suffix || "",
          padding_length: current.padding_length || 4,
          reset_frequency: current.reset_frequency || "FINANCIAL_YEAR",
        });
      }
    }
  }, [selectedEntity, sequencesData]);

  // Dry run preview of selected numbering sequence
  const fetchPreview = async () => {
    try {
      setIsPreviewLoading(true);
      const res = await api.previewNumberingSequence(selectedEntity);
      setPreviewData(res);
    } catch (err: any) {
      toastError("Preview Failed", err?.message || "Could not generate sequence preview.");
    } finally {
      setIsPreviewLoading(false);
    }
  };

  useEffect(() => {
    if (activeTab === "numbering") {
      fetchPreview();
    }
  }, [selectedEntity, activeTab]);

  const handleSaveProfile = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      setIsSaving(true);
      await api.updateLabProfile(profileForm);
      toastSuccess("Profile Updated", "Laboratory details saved successfully.");
      refetchSettings();
    } catch (err: any) {
      toastError("Update Failed", err?.message || "Could not save laboratory profile.");
    } finally {
      setIsSaving(false);
    }
  };

  const handleSaveOperations = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      setIsSaving(true);
      await api.updateLabOperationalSettings({
        ...opsForm,
        nabl_valid_until: opsForm.nabl_valid_until || undefined,
      });
      toastSuccess("Settings Updated", "Operational and localization preferences saved.");
      refetchSettings();
    } catch (err: any) {
      toastError("Update Failed", err?.message || "Could not save operational settings.");
    } finally {
      setIsSaving(false);
    }
  };

  const handleSaveSequence = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      setIsSaving(true);
      await api.configureNumberingSequence(selectedEntity, {
        prefix: seqForm.prefix.trim(),
        suffix: seqForm.suffix.trim() || undefined,
        padding_length: Number(seqForm.padding_length),
        reset_frequency: seqForm.reset_frequency,
      });
      toastSuccess("Sequence Configured", `Pattern updated for ${selectedEntity}.`);
      refetchSequences();
      fetchPreview();
    } catch (err: any) {
      toastError("Configuration Failed", err?.message || "Failed to update numbering sequence.");
    } finally {
      setIsSaving(false);
    }
  };

  return (
    <LabGuard>
      <DashboardShell
        portalType="lab"
        portalTitle={laboratory?.name || "Laboratory Workspace"}
        navItems={labNavItems}
        userFullName={user?.fullName || "Lab User"}
        userEmail={user?.email || "lab@imperium.local"}
        userRole="Laboratory Administrator"
        onLogout={logout}
      >
        <div className="max-w-7xl mx-auto space-y-6 p-6">
          {/* Header */}
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-slate-200 pb-5">
            <div>
              <h1 className="text-2xl font-bold tracking-tight text-slate-900 flex items-center gap-2">
                <Settings className="w-6 h-6 text-blue-600" />
                Laboratory Settings & Numbering Configuration
              </h1>
              <p className="text-sm text-slate-500 mt-1">
                Manage organization profile, NABL accreditation metadata, localization, and atomic
                sequential numbering rules.
              </p>
            </div>
            <button
              type="button"
              onClick={() => {
                refetchSettings();
                refetchSequences();
              }}
              disabled={isSettingsFetching}
              className="inline-flex items-center gap-1.5 px-3 py-2 text-xs font-medium text-slate-700 bg-white border border-slate-300 rounded-lg hover:bg-slate-50 transition shadow-sm disabled:opacity-50"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${isSettingsFetching ? "animate-spin" : ""}`} />
              Refresh
            </button>
          </div>

          {/* Navigation Tabs */}
          <div className="flex items-center border-b border-slate-200 gap-2">
            <button
              type="button"
              onClick={() => setActiveTab("profile")}
              className={`flex items-center gap-2 px-4 py-2.5 text-xs font-semibold border-b-2 transition ${
                activeTab === "profile"
                  ? "border-blue-600 text-blue-600"
                  : "border-transparent text-slate-500 hover:text-slate-800"
              }`}
            >
              <Building2 className="w-4 h-4" />
              Organization Profile
            </button>
            <button
              type="button"
              onClick={() => setActiveTab("operations")}
              className={`flex items-center gap-2 px-4 py-2.5 text-xs font-semibold border-b-2 transition ${
                activeTab === "operations"
                  ? "border-blue-600 text-blue-600"
                  : "border-transparent text-slate-500 hover:text-slate-800"
              }`}
            >
              <Award className="w-4 h-4" />
              NABL & Operations
            </button>
            <button
              type="button"
              onClick={() => setActiveTab("numbering")}
              className={`flex items-center gap-2 px-4 py-2.5 text-xs font-semibold border-b-2 transition ${
                activeTab === "numbering"
                  ? "border-blue-600 text-blue-600"
                  : "border-transparent text-slate-500 hover:text-slate-800"
              }`}
            >
              <FileDigit className="w-4 h-4" />
              Document Numbering Engine
            </button>
          </div>

          {/* Tab 1: Organization Profile */}
          {activeTab === "profile" && (
            <form onSubmit={handleSaveProfile} className="space-y-6">
              <div className="bg-white p-6 rounded-2xl border border-slate-200 shadow-sm space-y-5">
                <h3 className="text-base font-bold text-slate-900 border-b border-slate-100 pb-3">
                  Laboratory Business Identity
                </h3>

                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">
                      Display / Trade Name *
                    </label>
                    <input
                      type="text"
                      required
                      value={profileForm.name}
                      onChange={(e) => setProfileForm({ ...profileForm, name: e.target.value })}
                      className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500 bg-white"
                    />
                  </div>
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">
                      Registered Legal Entity Name *
                    </label>
                    <input
                      type="text"
                      required
                      value={profileForm.legal_name}
                      onChange={(e) =>
                        setProfileForm({ ...profileForm, legal_name: e.target.value })
                      }
                      className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500 bg-white"
                    />
                  </div>
                </div>

                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">
                      GSTIN (15 Digits)
                    </label>
                    <input
                      type="text"
                      placeholder="e.g. 27AAAAA0000A1Z5"
                      value={profileForm.gst_number}
                      onChange={(e) =>
                        setProfileForm({ ...profileForm, gst_number: e.target.value.toUpperCase() })
                      }
                      className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500 bg-white font-mono uppercase"
                    />
                  </div>
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">
                      Permanent Account Number (PAN)
                    </label>
                    <input
                      type="text"
                      placeholder="e.g. ABCDE1234F"
                      value={profileForm.pan_number}
                      onChange={(e) =>
                        setProfileForm({ ...profileForm, pan_number: e.target.value.toUpperCase() })
                      }
                      className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500 bg-white font-mono uppercase"
                    />
                  </div>
                </div>

                <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">
                      Official Contact Phone *
                    </label>
                    <input
                      type="text"
                      required
                      value={profileForm.contact_number}
                      onChange={(e) =>
                        setProfileForm({ ...profileForm, contact_number: e.target.value })
                      }
                      className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500 bg-white"
                    />
                  </div>
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">
                      Official Email *
                    </label>
                    <input
                      type="email"
                      required
                      value={profileForm.official_email}
                      onChange={(e) =>
                        setProfileForm({ ...profileForm, official_email: e.target.value })
                      }
                      className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500 bg-white"
                    />
                  </div>
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">
                      Website URL
                    </label>
                    <input
                      type="text"
                      placeholder="https://..."
                      value={profileForm.website}
                      onChange={(e) => setProfileForm({ ...profileForm, website: e.target.value })}
                      className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500 bg-white"
                    />
                  </div>
                </div>

                <h3 className="text-base font-bold text-slate-900 border-b border-slate-100 pb-3 pt-3">
                  Physical Testing Facility Address
                </h3>

                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">
                      Address Line 1 *
                    </label>
                    <input
                      type="text"
                      required
                      value={profileForm.address_line1}
                      onChange={(e) =>
                        setProfileForm({ ...profileForm, address_line1: e.target.value })
                      }
                      className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500 bg-white"
                    />
                  </div>
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">
                      Address Line 2 (Optional)
                    </label>
                    <input
                      type="text"
                      value={profileForm.address_line2}
                      onChange={(e) =>
                        setProfileForm({ ...profileForm, address_line2: e.target.value })
                      }
                      className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500 bg-white"
                    />
                  </div>
                </div>

                <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">
                      City *
                    </label>
                    <input
                      type="text"
                      required
                      value={profileForm.city}
                      onChange={(e) => setProfileForm({ ...profileForm, city: e.target.value })}
                      className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500 bg-white"
                    />
                  </div>
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">
                      State *
                    </label>
                    <input
                      type="text"
                      required
                      value={profileForm.state}
                      onChange={(e) => setProfileForm({ ...profileForm, state: e.target.value })}
                      className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500 bg-white"
                    />
                  </div>
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">
                      PIN Code *
                    </label>
                    <input
                      type="text"
                      required
                      value={profileForm.pincode}
                      onChange={(e) => setProfileForm({ ...profileForm, pincode: e.target.value })}
                      className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500 bg-white font-mono"
                    />
                  </div>
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">
                      Country *
                    </label>
                    <input
                      type="text"
                      required
                      value={profileForm.country}
                      onChange={(e) => setProfileForm({ ...profileForm, country: e.target.value })}
                      className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500 bg-white"
                    />
                  </div>
                </div>

                <div className="flex justify-end pt-4 border-t border-slate-200">
                  <button
                    type="submit"
                    disabled={isSaving}
                    className="inline-flex items-center gap-1.5 px-5 py-2.5 text-xs font-semibold text-white bg-blue-600 hover:bg-blue-700 rounded-xl transition shadow-sm disabled:opacity-50"
                  >
                    <Save className="w-4 h-4" />
                    {isSaving ? "Saving Changes..." : "Save Profile Details"}
                  </button>
                </div>
              </div>
            </form>
          )}

          {/* Tab 2: NABL & Operations */}
          {activeTab === "operations" && (
            <form onSubmit={handleSaveOperations} className="space-y-6">
              <div className="bg-white p-6 rounded-2xl border border-slate-200 shadow-sm space-y-5">
                <h3 className="text-base font-bold text-slate-900 border-b border-slate-100 pb-3 flex items-center gap-2">
                  <Award className="w-5 h-5 text-emerald-600" />
                  NABL ISO/IEC 17025 Accreditation
                </h3>

                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">
                      NABL Certificate / Accreditation Number
                    </label>
                    <input
                      type="text"
                      placeholder="e.g. TC-8921"
                      value={opsForm.nabl_accreditation_number}
                      onChange={(e) =>
                        setOpsForm({ ...opsForm, nabl_accreditation_number: e.target.value })
                      }
                      className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500 bg-white font-mono"
                    />
                  </div>
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">
                      Accreditation Valid Until Date
                    </label>
                    <input
                      type="date"
                      value={opsForm.nabl_valid_until}
                      onChange={(e) => setOpsForm({ ...opsForm, nabl_valid_until: e.target.value })}
                      className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500 bg-white"
                    />
                  </div>
                </div>

                <h3 className="text-base font-bold text-slate-900 border-b border-slate-100 pb-3 pt-3">
                  Regional & Localization Preferences
                </h3>

                <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-4 gap-4">
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">
                      Timezone
                    </label>
                    <select
                      value={opsForm.timezone}
                      onChange={(e) => setOpsForm({ ...opsForm, timezone: e.target.value })}
                      className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500 bg-white"
                    >
                      <option value="Asia/Kolkata">Asia/Kolkata (IST +5:30)</option>
                      <option value="UTC">UTC (Universal Coordinated Time)</option>
                      <option value="Asia/Dubai">Asia/Dubai (GST +4:00)</option>
                      <option value="America/New_York">America/New_York (EST)</option>
                      <option value="Europe/London">Europe/London (GMT/BST)</option>
                    </select>
                  </div>

                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">
                      Date Format
                    </label>
                    <select
                      value={opsForm.date_format}
                      onChange={(e) => setOpsForm({ ...opsForm, date_format: e.target.value })}
                      className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500 bg-white"
                    >
                      <option value="DD/MM/YYYY">DD/MM/YYYY (Indian Standard)</option>
                      <option value="YYYY-MM-DD">YYYY-MM-DD (ISO 8601)</option>
                      <option value="MM/DD/YYYY">MM/DD/YYYY (US Format)</option>
                      <option value="DD-MM-YYYY">DD-MM-YYYY</option>
                    </select>
                  </div>

                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">
                      Time Format
                    </label>
                    <select
                      value={opsForm.time_format}
                      onChange={(e) => setOpsForm({ ...opsForm, time_format: e.target.value })}
                      className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500 bg-white"
                    >
                      <option value="24H">24-Hour (14:30)</option>
                      <option value="12H">12-Hour AM/PM (02:30 PM)</option>
                    </select>
                  </div>

                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">
                      Fiscal Year Start Month
                    </label>
                    <select
                      value={opsForm.financial_year_start_month}
                      onChange={(e) =>
                        setOpsForm({
                          ...opsForm,
                          financial_year_start_month: Number(e.target.value),
                        })
                      }
                      className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500 bg-white"
                    >
                      <option value={4}>Month 4 - April (India FY 2026-27)</option>
                      <option value={1}>Month 1 - January (Calendar Year)</option>
                      <option value={7}>Month 7 - July (Australian FY)</option>
                      <option value={10}>Month 10 - October (US Federal FY)</option>
                    </select>
                  </div>
                </div>

                <div className="pt-3 space-y-3">
                  <div className="flex items-center gap-3">
                    <input
                      type="checkbox"
                      id="digital_sig"
                      checked={opsForm.digital_signature_enabled}
                      onChange={(e) =>
                        setOpsForm({ ...opsForm, digital_signature_enabled: e.target.checked })
                      }
                      className="rounded border-slate-300 text-blue-600 focus:ring-blue-500 h-4 w-4"
                    />
                    <label
                      htmlFor="digital_sig"
                      className="text-xs font-semibold text-slate-700 select-none"
                    >
                      Enable Cryptographic Digital Signatures on Approved Test Reports
                    </label>
                  </div>

                  <div className="flex items-center gap-3">
                    <input
                      type="checkbox"
                      id="qr_code"
                      checked={opsForm.qr_code_verification_enabled}
                      onChange={(e) =>
                        setOpsForm({
                          ...opsForm,
                          qr_code_verification_enabled: e.target.checked,
                        })
                      }
                      className="rounded border-slate-300 text-blue-600 focus:ring-blue-500 h-4 w-4"
                    />
                    <label
                      htmlFor="qr_code"
                      className="text-xs font-semibold text-slate-700 select-none"
                    >
                      Embed Public Anti-Tamper Verification QR Code on Issued Test Certificates
                    </label>
                  </div>
                </div>

                <div className="flex justify-end pt-4 border-t border-slate-200">
                  <button
                    type="submit"
                    disabled={isSaving}
                    className="inline-flex items-center gap-1.5 px-5 py-2.5 text-xs font-semibold text-white bg-blue-600 hover:bg-blue-700 rounded-xl transition shadow-sm disabled:opacity-50"
                  >
                    <Save className="w-4 h-4" />
                    {isSaving ? "Saving Settings..." : "Save Operational Preferences"}
                  </button>
                </div>
              </div>
            </form>
          )}

          {/* Tab 3: Atomic Numbering Sequence Builder */}
          {activeTab === "numbering" && (
            <div className="space-y-6">
              {/* Entity Selector Bar */}
              <div className="bg-white p-4 rounded-xl border border-slate-200 shadow-sm flex flex-wrap items-center gap-2">
                <span className="text-xs font-semibold text-slate-600 mr-2 flex items-center gap-1">
                  <FileDigit className="w-3.5 h-3.5" /> Entity Sequence:
                </span>
                {[
                  "SAMPLE",
                  "JOB_CARD",
                  "WORKSHEET",
                  "REPORT",
                  "INVOICE",
                  "RECEIPT",
                  "EQUIPMENT",
                  "CALIBRATION",
                ].map((ent) => (
                  <button
                    key={ent}
                    type="button"
                    onClick={() => setSelectedEntity(ent)}
                    className={`px-3 py-1.5 rounded-lg text-xs font-mono font-medium transition ${
                      selectedEntity === ent
                        ? "bg-blue-600 text-white shadow-xs"
                        : "bg-slate-100 text-slate-700 hover:bg-slate-200"
                    }`}
                  >
                    {ent}
                  </button>
                ))}
              </div>

              {/* Live Dry-Run Preview Card */}
              <div className="bg-gradient-to-r from-blue-50 via-indigo-50 to-white p-5 rounded-2xl border border-blue-200 shadow-sm flex flex-col md:flex-row items-center justify-between gap-4">
                <div className="flex items-center gap-3">
                  <div className="p-2.5 bg-blue-600 text-white rounded-xl shadow-xs">
                    <Sparkles className="w-5 h-5" />
                  </div>
                  <div>
                    <span className="text-[11px] font-semibold text-blue-700 uppercase tracking-wider block">
                      Atomic Dry-Run Simulation Preview ({selectedEntity})
                    </span>
                    <div className="text-xl font-bold font-mono text-slate-900 mt-0.5">
                      {previewData ? previewData.formatted_preview : "Calculating..."}
                    </div>
                  </div>
                </div>

                <div className="flex items-center gap-3">
                  <div className="text-right text-xs text-slate-600 font-mono bg-white px-3 py-1.5 rounded-lg border border-slate-200">
                    Next Sequence Counter:{" "}
                    <span className="font-bold text-blue-600">{previewData?.next_number || 1}</span>
                  </div>
                  <button
                    type="button"
                    onClick={fetchPreview}
                    disabled={isPreviewLoading}
                    className="p-2 bg-white text-slate-600 hover:text-slate-900 border border-slate-300 rounded-lg shadow-2xs hover:bg-slate-50 transition"
                    title="Refresh Preview"
                  >
                    <RefreshCw className={`w-4 h-4 ${isPreviewLoading ? "animate-spin" : ""}`} />
                  </button>
                </div>
              </div>

              {/* Sequence Configuration Form */}
              <form onSubmit={handleSaveSequence} className="space-y-4">
                <div className="bg-white p-6 rounded-2xl border border-slate-200 shadow-sm space-y-4">
                  <h3 className="text-base font-bold text-slate-900 border-b border-slate-100 pb-3">
                    Configure Format Rules for {selectedEntity}
                  </h3>

                  <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                    <div>
                      <label className="block text-xs font-semibold text-slate-700 mb-1">
                        Prefix Template Pattern *
                      </label>
                      <input
                        type="text"
                        required
                        value={seqForm.prefix}
                        onChange={(e) => setSeqForm({ ...seqForm, prefix: e.target.value })}
                        className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500 bg-white font-mono"
                        placeholder="e.g. IMP/SMP/{FY}/"
                      />
                    </div>
                    <div>
                      <label className="block text-xs font-semibold text-slate-700 mb-1">
                        Suffix (Optional)
                      </label>
                      <input
                        type="text"
                        value={seqForm.suffix}
                        onChange={(e) => setSeqForm({ ...seqForm, suffix: e.target.value })}
                        className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500 bg-white font-mono"
                        placeholder="e.g. -NABL"
                      />
                    </div>
                  </div>

                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                    <div>
                      <label className="block text-xs font-semibold text-slate-700 mb-1">
                        Digit Zero-Padding Length (e.g. 5 &rarr; 00001)
                      </label>
                      <input
                        type="number"
                        min={1}
                        max={10}
                        required
                        value={seqForm.padding_length}
                        onChange={(e) =>
                          setSeqForm({ ...seqForm, padding_length: Number(e.target.value) })
                        }
                        className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500 bg-white font-mono"
                      />
                    </div>

                    <div>
                      <label className="block text-xs font-semibold text-slate-700 mb-1">
                        Periodic Rollover / Reset Frequency
                      </label>
                      <select
                        value={seqForm.reset_frequency}
                        onChange={(e) =>
                          setSeqForm({ ...seqForm, reset_frequency: e.target.value })
                        }
                        className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500 bg-white"
                      >
                        <option value="FINANCIAL_YEAR">
                          FINANCIAL_YEAR (Resets to 1 on April 1)
                        </option>
                        <option value="CALENDAR_YEAR">
                          CALENDAR_YEAR (Resets to 1 on January 1)
                        </option>
                        <option value="MONTHLY">MONTHLY (Resets on 1st of each month)</option>
                        <option value="NEVER">NEVER (Continuous monotonic sequence)</option>
                      </select>
                    </div>
                  </div>

                  {/* Token Reference Pill Helper */}
                  <div className="bg-slate-50 p-4 rounded-xl border border-slate-200">
                    <div className="text-xs font-bold text-slate-700 mb-2 flex items-center gap-1.5">
                      <Code2 className="w-4 h-4 text-blue-600" /> Supported Dynamic Substitution
                      Tokens:
                    </div>
                    <div className="flex flex-wrap gap-2 text-xs font-mono">
                      {[
                        { token: "{ENTITY}", desc: "Entity type e.g. SMP" },
                        { token: "{YYYY}", desc: "4-digit year (2026)" },
                        { token: "{YY}", desc: "2-digit year (26)" },
                        { token: "{MM}", desc: "2-digit month (11)" },
                        { token: "{FY}", desc: "Fiscal year (26-27)" },
                        { token: "{FY_LONG}", desc: "Long FY (2026-2027)" },
                      ].map((t) => (
                        <button
                          key={t.token}
                          type="button"
                          onClick={() =>
                            setSeqForm({ ...seqForm, prefix: seqForm.prefix + t.token })
                          }
                          className="px-2.5 py-1 bg-white border border-slate-300 rounded hover:border-blue-500 hover:text-blue-600 transition shadow-2xs"
                          title={t.desc}
                        >
                          <span className="font-semibold text-blue-700">{t.token}</span>{" "}
                          <span className="text-[10px] text-slate-500">({t.desc})</span>
                        </button>
                      ))}
                    </div>
                  </div>

                  <div className="flex justify-end pt-3 border-t border-slate-200">
                    <button
                      type="submit"
                      disabled={isSaving}
                      className="inline-flex items-center gap-1.5 px-5 py-2.5 text-xs font-semibold text-white bg-blue-600 hover:bg-blue-700 rounded-xl transition shadow-sm disabled:opacity-50"
                    >
                      <Save className="w-4 h-4" />
                      {isSaving ? "Saving..." : `Save ${selectedEntity} Pattern`}
                    </button>
                  </div>
                </div>
              </form>
            </div>
          )}
        </div>
      </DashboardShell>
    </LabGuard>
  );
}
