"use client";

import { ChangeEvent, FormEvent, useEffect, useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  Ban,
  CheckCircle2,
  FileCheck2,
  Image as ImageIcon,
  Layers,
  Plus,
  RefreshCw,
  Save,
  ShieldCheck,
  Stamp,
  Upload,
} from "lucide-react";
import { api } from "@/services/api";
import { useLabAuth } from "@/modules/auth/LabAuthProvider";
import { LabGuard } from "@/modules/auth/LabGuard";
import { DashboardShell } from "@/components/layout/DashboardShell";
import { getLabNavItemsForRole, getLabRoleDisplayName } from "@/modules/lab/navigation";
import { useToast } from "@/components/ui/Toast";
import type { AuthorizedSignatoryItem, ValidateSignatoryResult } from "@lims/shared-types";

export default function LabAuthorizedSignatoriesPage() {
  const { laboratory, user, logout } = useLabAuth();
  const { success: toastSuccess, error: toastError } = useToast();

  const [statusFilter, setStatusFilter] = useState<string>("");
  const [scopeFilter, setScopeFilter] = useState<string>("");
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [isSaving, setIsSaving] = useState(false);

  // Asset previews fetched from protected endpoint
  const [signaturePreviewSrc, setSignaturePreviewSrc] = useState<string | null>(null);
  const [stampPreviewSrc, setStampPreviewSrc] = useState<string | null>(null);
  const [validationResult, setValidationResult] = useState<ValidateSignatoryResult | null>(null);

  // Create modal
  const [showCreateModal, setShowCreateModal] = useState(false);
  const [createForm, setCreateForm] = useState({
    employee_id: "",
    designation: "",
    qualification: "",
    scope_category: "",
    signature_method: "",
    valid_from: new Date().toISOString().slice(0, 10),
    valid_until: "",
    approval_remarks: "",
  });

  // Edit form
  const [editForm, setEditForm] = useState({
    designation: "",
    qualification: "",
    scope_category: "",
    signature_method: "",
    valid_from: "",
    valid_until: "",
    status: "",
    approval_remarks: "",
    change_reason: "",
  });
  const [revokeReason, setRevokeReason] = useState("");
  const [base64Paste, setBase64Paste] = useState("");
  const [validationTemplateId, setValidationTemplateId] = useState("");
  const [validationCategory, setValidationCategory] = useState("");

  const { data: metadata, isLoading: isMetaLoading } = useQuery({
    queryKey: ["lab", "signatories", "metadata"],
    queryFn: () => api.getSignatoryMetadataOptions(),
    staleTime: 0,
    refetchOnMount: "always",
  });

  const {
    data: listResp,
    isLoading: isListLoading,
    isFetching: isListFetching,
    refetch: refetchList,
  } = useQuery({
    queryKey: ["lab", "signatories", "list", statusFilter, scopeFilter],
    queryFn: () =>
      api.listAuthorizedSignatories({
        status: statusFilter || undefined,
        scope_category: scopeFilter || undefined,
      }),
  });

  const signatories = useMemo(() => listResp?.items || [], [listResp]);
  const selected = useMemo<AuthorizedSignatoryItem | null>(() => {
    if (!signatories.length) return null;
    if (selectedId) {
      const found = signatories.find((s) => s.id === selectedId);
      if (found) return found;
    }
    return signatories[0] || null;
  }, [signatories, selectedId]);

  // Populate create defaults dynamically from metadata
  useEffect(() => {
    if (!metadata) return;
    setCreateForm((prev) => ({
      ...prev,
      employee_id: prev.employee_id || metadata.employees[0]?.user_id || "",
      scope_category: prev.scope_category || metadata.scope_categories[0]?.code || "",
      signature_method: prev.signature_method || metadata.signature_methods[0]?.code || "",
    }));
  }, [metadata]);

  // Sync edit form + protected image previews when selected signatory changes
  useEffect(() => {
    if (!selected) {
      setSignaturePreviewSrc(null);
      setStampPreviewSrc(null);
      setValidationResult(null);
      return;
    }
    setEditForm({
      designation: selected.designation || "",
      qualification: selected.qualification || "",
      scope_category: selected.scope_category || "",
      signature_method: selected.signature_method || "",
      valid_from: selected.valid_from || "",
      valid_until: selected.valid_until || "",
      status: selected.status || "",
      approval_remarks: selected.approval_remarks || "",
      change_reason: "",
    });
    setValidationResult(null);

    if (selected.has_signature_image) {
      api
        .getSignatorySignatureAsset(selected.id, "signature")
        .then((res) => setSignaturePreviewSrc(res.presigned_url || res.data_uri || null))
        .catch(() => setSignaturePreviewSrc(null));
    } else {
      setSignaturePreviewSrc(null);
    }

    if (selected.has_stamp_image) {
      api
        .getSignatorySignatureAsset(selected.id, "stamp")
        .then((res) => setStampPreviewSrc(res.presigned_url || res.data_uri || null))
        .catch(() => setStampPreviewSrc(null));
    } else {
      setStampPreviewSrc(null);
    }
  }, [selected]);

  const handleCreate = async (e: FormEvent) => {
    e.preventDefault();
    if (!createForm.employee_id) {
      toastError("Select an active laboratory employee");
      return;
    }
    setIsSaving(true);
    try {
      const created = await api.createAuthorizedSignatory({
        employee_id: createForm.employee_id,
        designation: createForm.designation.trim(),
        qualification: createForm.qualification.trim() || null,
        scope_category: createForm.scope_category || null,
        signature_method: createForm.signature_method || undefined,
        valid_from: createForm.valid_from,
        valid_until: createForm.valid_until || null,
        approval_remarks: createForm.approval_remarks.trim() || null,
      });
      await refetchList();
      setSelectedId(created.id);
      setShowCreateModal(false);
      toastSuccess("Authorized signatory registered");
    } catch (err) {
      toastError(err instanceof Error ? err.message : "Failed to register signatory");
    } finally {
      setIsSaving(false);
    }
  };

  const handleUpdate = async () => {
    if (!selected) return;
    setIsSaving(true);
    try {
      await api.updateAuthorizedSignatory(selected.id, {
        designation: editForm.designation.trim(),
        qualification: editForm.qualification.trim() || null,
        scope_category: editForm.scope_category || null,
        signature_method: editForm.signature_method || null,
        valid_from: editForm.valid_from || null,
        valid_until: editForm.valid_until || null,
        status: editForm.status || null,
        approval_remarks: editForm.approval_remarks.trim() || null,
        change_reason: editForm.change_reason.trim() || "Updated via signatory management console",
      });
      await refetchList();
      toastSuccess("Signatory profile updated");
    } catch (err) {
      toastError(err instanceof Error ? err.message : "Failed to update signatory");
    } finally {
      setIsSaving(false);
    }
  };

  const handleRevoke = async () => {
    if (!selected) return;
    if (revokeReason.trim().length < 3) {
      toastError("Provide an audit reason (at least 3 characters) to revoke signatory");
      return;
    }
    setIsSaving(true);
    try {
      await api.revokeAuthorizedSignatory(selected.id, revokeReason.trim());
      setRevokeReason("");
      await refetchList();
      toastSuccess("Signatory authorization revoked");
    } catch (err) {
      toastError(err instanceof Error ? err.message : "Failed to revoke signatory");
    } finally {
      setIsSaving(false);
    }
  };

  const handleFileUpload = async (
    e: ChangeEvent<HTMLInputElement>,
    assetType: "signature" | "stamp"
  ) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file || !selected || !metadata) return;

    const maxBytes = metadata.max_signature_file_size_mb * 1024 * 1024;
    if (file.size > maxBytes) {
      toastError(`File exceeds ${metadata.max_signature_file_size_mb} MB limit`);
      return;
    }
    if (file.type && !metadata.allowed_image_mimes.includes(file.type)) {
      toastError(`Allowed image types: ${metadata.allowed_image_mimes.join(", ")}`);
      return;
    }

    setIsSaving(true);
    try {
      await api.uploadSignatorySignatureFile(selected.id, file, assetType);
      await refetchList();
      const asset = await api.getSignatorySignatureAsset(selected.id, assetType);
      if (assetType === "signature") {
        setSignaturePreviewSrc(asset.presigned_url || asset.data_uri || null);
      } else {
        setStampPreviewSrc(asset.presigned_url || asset.data_uri || null);
      }
      toastSuccess(`Uploaded ${assetType} image cleanly`);
    } catch (err) {
      toastError(err instanceof Error ? err.message : `Failed to upload ${assetType}`);
    } finally {
      setIsSaving(false);
    }
  };

  const handleBase64Upload = async () => {
    if (!selected || !base64Paste.trim()) return;
    setIsSaving(true);
    try {
      await api.uploadSignatorySignatureBase64(selected.id, base64Paste.trim(), "signature");
      setBase64Paste("");
      await refetchList();
      const asset = await api.getSignatorySignatureAsset(selected.id, "signature");
      setSignaturePreviewSrc(asset.presigned_url || asset.data_uri || null);
      toastSuccess("Captured base64 signature saved");
    } catch (err) {
      toastError(err instanceof Error ? err.message : "Failed to save base64 signature");
    } finally {
      setIsSaving(false);
    }
  };

  const handleToggleTemplateBinding = async (templateId: string, currentlyAssigned: boolean) => {
    if (!selected) return;
    setIsSaving(true);
    try {
      if (currentlyAssigned) {
        await api.removeTemplateSignatory(templateId, selected.id);
        toastSuccess("Unassigned signatory from template");
      } else {
        const existingBindings = await api.listTemplateSignatories(templateId);
        const nextPayload = [
          ...existingBindings.map((b) => ({
            signatory_id: b.signatory_id,
            sort_order: b.sort_order,
            is_default: b.is_default,
            is_required: b.is_required,
          })),
          {
            signatory_id: selected.id,
            sort_order: existingBindings.length + 1,
            is_default: true,
            is_required: true,
          },
        ];
        await api.assignTemplateSignatories(templateId, nextPayload, true);
        toastSuccess("Assigned signatory to report template");
      }
      await refetchList();
    } catch (err) {
      toastError(err instanceof Error ? err.message : "Failed to update template assignment");
    } finally {
      setIsSaving(false);
    }
  };

  const handleValidate = async () => {
    if (!selected) return;
    try {
      const res = await api.validateAuthorizedSignatory(selected.id, {
        template_id: validationTemplateId || undefined,
        test_category: validationCategory || undefined,
      });
      setValidationResult(res);
    } catch (err) {
      toastError(err instanceof Error ? err.message : "Validation failed");
    }
  };

  const statusBadgeClass = (st: string) => {
    switch (st) {
      case "ACTIVE":
        return "bg-status-success-tint text-status-success-ink border-status-success/25";
      case "REVOKED":
        return "bg-status-error-tint text-status-error-ink border-status-error/25";
      case "EXPIRED":
        return "bg-status-warning-tint text-status-warning-ink border-signal-yellow/40";
      default:
        return "bg-surface-muted text-ink-muted border-line";
    }
  };

  const navItems = getLabNavItemsForRole(user?.role, user?.role_name);
  const roleLabel = getLabRoleDisplayName(user?.role, user?.role_name);

  return (
    <LabGuard>
      <DashboardShell
        portalType="lab"
        portalTitle={laboratory?.name || "Laboratory Workspace"}
        navItems={navItems}
        userFullName={user?.fullName || "Lab Administrator"}
        userEmail={user?.email || ""}
        userRole={roleLabel}
        onLogout={logout}
      >
        <div className="space-y-6">
          {/* Header */}
          <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
            <div>
              <h1 className="text-2xl font-bold text-ink tracking-tight flex items-center gap-2">
                <ShieldCheck className="w-6 h-6 text-primary" />
                Authorized Signatories
              </h1>
              <p className="text-sm text-ink-muted mt-1">
                Manage ISO 17025 report signatories, digital signatures, stamps, validity windows,
                and template bindings.
              </p>
            </div>
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => refetchList()}
                disabled={isListFetching}
                className="inline-flex items-center gap-1.5 px-3 py-2 text-xs font-medium text-ink-muted bg-white border border-line rounded-lg hover:bg-surface-subtle"
              >
                <RefreshCw className={`w-3.5 h-3.5 ${isListFetching ? "animate-spin" : ""}`} />
                Refresh
              </button>
              <button
                type="button"
                onClick={() => setShowCreateModal(true)}
                className="inline-flex items-center gap-1.5 px-4 py-2 text-xs font-semibold text-white bg-primary rounded-lg hover:bg-primary-700"
              >
                <Plus className="w-4 h-4" />
                Register Signatory
              </button>
            </div>
          </div>

          {/* Dynamic Metadata Filters */}
          <div className="flex flex-wrap items-center gap-3 bg-white border border-line rounded-xl p-3">
            <div className="flex items-center gap-2">
              <span className="text-xs font-medium text-ink-muted">Status:</span>
              <select
                value={statusFilter}
                onChange={(e) => setStatusFilter(e.target.value)}
                className="rounded-lg border border-line px-2.5 py-1 text-xs text-ink-muted"
              >
                <option value="">All Statuses</option>
                {(metadata?.signatory_statuses || []).map((st) => (
                  <option key={st.code} value={st.code}>
                    {st.label}
                  </option>
                ))}
              </select>
            </div>
            <div className="flex items-center gap-2">
              <span className="text-xs font-medium text-ink-muted">Scope:</span>
              <select
                value={scopeFilter}
                onChange={(e) => setScopeFilter(e.target.value)}
                className="rounded-lg border border-line px-2.5 py-1 text-xs text-ink-muted"
              >
                <option value="">All Scopes</option>
                {(metadata?.scope_categories || []).map((sc) => (
                  <option key={sc.code} value={sc.code}>
                    {sc.label}
                  </option>
                ))}
              </select>
            </div>
          </div>

          {/* Main Grid */}
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
            {/* Inventory */}
            <div className="lg:col-span-4 bg-white border border-line rounded-xl p-4 space-y-3 h-fit">
              <h2 className="text-xs font-semibold uppercase tracking-wider text-ink-muted">
                Signatory Roster ({signatories.length})
              </h2>
              {isMetaLoading || isListLoading ? (
                <p className="text-xs text-ink-subtle py-8 text-center">Loading signatories...</p>
              ) : signatories.length === 0 ? (
                <p className="text-xs text-ink-subtle py-8 text-center">
                  No authorized signatories registered yet.
                </p>
              ) : (
                <div className="space-y-2 max-h-[680px] overflow-y-auto pr-1">
                  {signatories.map((sig) => {
                    const isSelected = selected?.id === sig.id;
                    return (
                      <button
                        key={sig.id}
                        type="button"
                        onClick={() => setSelectedId(sig.id)}
                        className={`w-full text-left p-3 rounded-xl border transition ${
                          isSelected
                            ? "border-primary bg-status-info-tint/60 ring-1 ring-primary/20"
                            : "border-line hover:bg-surface-subtle"
                        }`}
                      >
                        <div className="flex items-start justify-between gap-2">
                          <div className="min-w-0">
                            <p className="text-sm font-semibold text-ink truncate">
                              {sig.employee_name || sig.employee_email || "Personnel"}
                            </p>
                            <p className="text-xs text-ink-muted truncate">{sig.designation}</p>
                          </div>
                          <span
                            className={`px-2 py-0.5 text-[10px] font-semibold rounded-full border shrink-0 ${statusBadgeClass(
                              sig.status
                            )}`}
                          >
                            {sig.status}
                          </span>
                        </div>
                        <div className="mt-2 flex flex-wrap items-center gap-2 text-[11px] text-ink-muted">
                          {sig.scope_category && (
                            <span className="bg-surface-muted px-1.5 py-0.5 rounded">
                              {sig.scope_category}
                            </span>
                          )}
                          <span>Valid: {sig.valid_from}</span>
                          {sig.has_signature_image && (
                            <span className="inline-flex items-center gap-0.5 text-status-success-ink">
                              <ImageIcon className="w-3 h-3" /> Sig
                            </span>
                          )}
                          {sig.has_stamp_image && (
                            <span className="inline-flex items-center gap-0.5 text-primary">
                              <Stamp className="w-3 h-3" /> Stamp
                            </span>
                          )}
                        </div>
                      </button>
                    );
                  })}
                </div>
              )}
            </div>

            {/* Detail Workbench */}
            <div className="lg:col-span-8 space-y-6">
              {!selected ? (
                <div className="bg-white border border-line rounded-xl p-10 text-center text-sm text-ink-muted">
                  Select a signatory or register a new authorized signatory to configure signature
                  assets and report template assignments.
                </div>
              ) : (
                <>
                  {/* Profile Card */}
                  <div className="bg-white border border-line rounded-xl p-5 space-y-4">
                    <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line pb-3">
                      <div>
                        <h2 className="text-base font-bold text-ink">
                          {selected.employee_name || selected.employee_email}
                        </h2>
                        <p className="text-xs text-ink-muted">
                          {selected.employee_email} · ID: {selected.id.slice(0, 8)}
                        </p>
                      </div>
                      <button
                        type="button"
                        onClick={handleUpdate}
                        disabled={isSaving}
                        className="inline-flex items-center gap-1.5 px-3.5 py-1.5 text-xs font-semibold bg-primary text-white rounded-lg hover:bg-primary-700"
                      >
                        <Save className="w-3.5 h-3.5" />
                        Save Changes
                      </button>
                    </div>

                    <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                      <div>
                        <label className="block text-xs font-medium text-ink-muted mb-1">
                          Designation
                        </label>
                        <input
                          type="text"
                          value={editForm.designation}
                          onChange={(e) =>
                            setEditForm({ ...editForm, designation: e.target.value })
                          }
                          className="w-full rounded-lg border border-line px-3 py-1.5 text-xs"
                        />
                      </div>
                      <div>
                        <label className="block text-xs font-medium text-ink-muted mb-1">
                          Qualification
                        </label>
                        <input
                          type="text"
                          value={editForm.qualification}
                          onChange={(e) =>
                            setEditForm({ ...editForm, qualification: e.target.value })
                          }
                          className="w-full rounded-lg border border-line px-3 py-1.5 text-xs"
                        />
                      </div>
                      <div>
                        <label className="block text-xs font-medium text-ink-muted mb-1">
                          Authorization Scope Category
                        </label>
                        <select
                          value={editForm.scope_category}
                          onChange={(e) =>
                            setEditForm({ ...editForm, scope_category: e.target.value })
                          }
                          className="w-full rounded-lg border border-line px-3 py-1.5 text-xs"
                        >
                          {(metadata?.scope_categories || []).map((sc) => (
                            <option key={sc.code} value={sc.code}>
                              {sc.label} ({sc.code})
                            </option>
                          ))}
                        </select>
                      </div>
                      <div>
                        <label className="block text-xs font-medium text-ink-muted mb-1">
                          Signature Method
                        </label>
                        <select
                          value={editForm.signature_method}
                          onChange={(e) =>
                            setEditForm({ ...editForm, signature_method: e.target.value })
                          }
                          className="w-full rounded-lg border border-line px-3 py-1.5 text-xs"
                        >
                          {(metadata?.signature_methods || []).map((m) => (
                            <option key={m.code} value={m.code}>
                              {m.label}
                            </option>
                          ))}
                        </select>
                      </div>
                      <div>
                        <label className="block text-xs font-medium text-ink-muted mb-1">
                          Valid From
                        </label>
                        <input
                          type="date"
                          value={editForm.valid_from}
                          onChange={(e) => setEditForm({ ...editForm, valid_from: e.target.value })}
                          className="w-full rounded-lg border border-line px-3 py-1.5 text-xs"
                        />
                      </div>
                      <div>
                        <label className="block text-xs font-medium text-ink-muted mb-1">
                          Valid Until (leave blank for indefinite)
                        </label>
                        <input
                          type="date"
                          value={editForm.valid_until}
                          onChange={(e) =>
                            setEditForm({ ...editForm, valid_until: e.target.value })
                          }
                          className="w-full rounded-lg border border-line px-3 py-1.5 text-xs"
                        />
                      </div>
                      <div>
                        <label className="block text-xs font-medium text-ink-muted mb-1">
                          Status
                        </label>
                        <select
                          value={editForm.status}
                          onChange={(e) => setEditForm({ ...editForm, status: e.target.value })}
                          className="w-full rounded-lg border border-line px-3 py-1.5 text-xs"
                        >
                          {(metadata?.signatory_statuses || []).map((st) => (
                            <option key={st.code} value={st.code}>
                              {st.label}
                            </option>
                          ))}
                        </select>
                      </div>
                      <div>
                        <label className="block text-xs font-medium text-ink-muted mb-1">
                          Audit Change Note
                        </label>
                        <input
                          type="text"
                          placeholder="Reason for update..."
                          value={editForm.change_reason}
                          onChange={(e) =>
                            setEditForm({ ...editForm, change_reason: e.target.value })
                          }
                          className="w-full rounded-lg border border-line px-3 py-1.5 text-xs"
                        />
                      </div>
                    </div>

                    {/* Revocation Bar */}
                    <div className="pt-3 border-t border-line flex flex-col sm:flex-row items-stretch sm:items-center gap-2">
                      <input
                        type="text"
                        placeholder="Mandatory audit reason to revoke signatory..."
                        value={revokeReason}
                        onChange={(e) => setRevokeReason(e.target.value)}
                        className="flex-1 rounded-lg border border-status-error/25 px-3 py-1.5 text-xs"
                      />
                      <button
                        type="button"
                        onClick={handleRevoke}
                        disabled={isSaving || selected.status === "REVOKED"}
                        className="inline-flex items-center justify-center gap-1.5 px-3 py-1.5 text-xs font-semibold text-status-error-ink bg-status-error-tint border border-status-error/25 rounded-lg hover:bg-status-error-tint disabled:opacity-50"
                      >
                        <Ban className="w-3.5 h-3.5" />
                        Revoke Authorization
                      </button>
                    </div>
                  </div>

                  {/* Signature & Stamp Upload */}
                  <div className="bg-white border border-line rounded-xl p-5 space-y-4">
                    <div className="flex items-center justify-between border-b border-line pb-3">
                      <div>
                        <h3 className="text-sm font-bold text-ink">
                          Digital Signature & Official Laboratory Stamp
                        </h3>
                        <p className="text-xs text-ink-muted">
                          Allowed: {(metadata?.allowed_image_mimes || []).join(", ")} · Max{" "}
                          {metadata?.max_signature_file_size_mb ?? "-"} MB · Verified via magic
                          bytes & SHA-256.
                        </p>
                      </div>
                    </div>

                    <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                      {/* Signature Card */}
                      <div className="border border-line rounded-xl p-4 space-y-3">
                        <div className="flex items-center justify-between">
                          <span className="text-xs font-semibold text-ink-muted">
                            Digital Signature
                          </span>
                          <label className="cursor-pointer inline-flex items-center gap-1 px-2.5 py-1 text-xs font-medium text-primary bg-status-info-tint rounded-lg hover:bg-status-info-tint">
                            <Upload className="w-3.5 h-3.5" />
                            Upload PNG/JPEG
                            <input
                              type="file"
                              accept={(metadata?.allowed_image_mimes || []).join(",")}
                              className="hidden"
                              onChange={(e) => handleFileUpload(e, "signature")}
                            />
                          </label>
                        </div>
                        <div className="h-24 rounded-lg border border-dashed border-line bg-canvas flex items-center justify-center overflow-hidden p-2">
                          {signaturePreviewSrc ? (
                            <img
                              src={signaturePreviewSrc}
                              alt="Authorized signature preview"
                              className="max-h-20 object-contain"
                            />
                          ) : (
                            <span className="text-xs text-ink-subtle">No signature uploaded</span>
                          )}
                        </div>
                        {selected.digital_signature_hash && (
                          <p className="text-[10px] font-mono text-ink-subtle truncate">
                            SHA-256: {selected.digital_signature_hash}
                          </p>
                        )}
                      </div>

                      {/* Official Stamp Card */}
                      <div className="border border-line rounded-xl p-4 space-y-3">
                        <div className="flex items-center justify-between">
                          <span className="text-xs font-semibold text-ink-muted">
                            Official Lab Stamp / Seal
                          </span>
                          <label className="cursor-pointer inline-flex items-center gap-1 px-2.5 py-1 text-xs font-medium text-primary bg-status-info-tint rounded-lg hover:bg-status-info-tint">
                            <Stamp className="w-3.5 h-3.5" />
                            Upload Stamp
                            <input
                              type="file"
                              accept={(metadata?.allowed_image_mimes || []).join(",")}
                              className="hidden"
                              onChange={(e) => handleFileUpload(e, "stamp")}
                            />
                          </label>
                        </div>
                        <div className="h-24 rounded-lg border border-dashed border-line bg-canvas flex items-center justify-center overflow-hidden p-2">
                          {stampPreviewSrc ? (
                            <img
                              src={stampPreviewSrc}
                              alt="Official lab stamp preview"
                              className="max-h-20 object-contain"
                            />
                          ) : (
                            <span className="text-xs text-ink-subtle">No stamp uploaded</span>
                          )}
                        </div>
                        {selected.stamp_image_hash && (
                          <p className="text-[10px] font-mono text-ink-subtle truncate">
                            SHA-256: {selected.stamp_image_hash}
                          </p>
                        )}
                      </div>
                    </div>

                    {/* Base64 Fallback / Captured Pad Payload */}
                    <div className="flex flex-col sm:flex-row gap-2 pt-2">
                      <input
                        type="text"
                        placeholder="Optional base64 signature payload (data:image/png;base64,...)"
                        value={base64Paste}
                        onChange={(e) => setBase64Paste(e.target.value)}
                        className="flex-1 rounded-lg border border-line px-3 py-1.5 text-xs font-mono"
                      />
                      <button
                        type="button"
                        onClick={handleBase64Upload}
                        disabled={isSaving || !base64Paste.trim()}
                        className="px-3 py-1.5 text-xs font-medium bg-ink text-white rounded-lg hover:bg-ink disabled:opacity-50"
                      >
                        Save Base64 Signature
                      </button>
                    </div>
                  </div>

                  {/* Template Assignment & Eligibility Validation */}
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
                    <div className="bg-white border border-line rounded-xl p-5 space-y-3">
                      <h3 className="text-sm font-bold text-ink flex items-center gap-1.5">
                        <Layers className="w-4 h-4 text-primary" />
                        Assigned Report Templates
                      </h3>
                      <p className="text-xs text-ink-muted">
                        Bind this signatory as a default authority for specific report templates.
                      </p>
                      <div className="space-y-2 max-h-56 overflow-y-auto">
                        {(metadata?.templates || []).map((tpl) => {
                          const assigned = selected.assigned_template_ids.includes(tpl.template_id);
                          return (
                            <label
                              key={tpl.template_id}
                              className="flex items-center justify-between gap-2 p-2.5 rounded-lg border border-line hover:bg-surface-subtle cursor-pointer"
                            >
                              <div className="min-w-0">
                                <p className="text-xs font-semibold text-ink truncate">
                                  {tpl.name}
                                </p>
                                <p className="text-[11px] text-ink-muted">
                                  {tpl.code} · {tpl.category}
                                </p>
                              </div>
                              <input
                                type="checkbox"
                                checked={assigned}
                                disabled={isSaving}
                                onChange={() =>
                                  handleToggleTemplateBinding(tpl.template_id, assigned)
                                }
                                className="rounded border-line-strong text-primary"
                              />
                            </label>
                          );
                        })}
                      </div>
                    </div>

                    <div className="bg-white border border-line rounded-xl p-5 space-y-3">
                      <h3 className="text-sm font-bold text-ink flex items-center gap-1.5">
                        <FileCheck2 className="w-4 h-4 text-primary" />
                        Validate Signing Eligibility
                      </h3>
                      <div className="space-y-2">
                        <select
                          value={validationTemplateId}
                          onChange={(e) => setValidationTemplateId(e.target.value)}
                          className="w-full rounded-lg border border-line px-2.5 py-1.5 text-xs"
                        >
                          <option value="">Any Report Template</option>
                          {(metadata?.templates || []).map((tpl) => (
                            <option key={tpl.template_id} value={tpl.template_id}>
                              {tpl.name} ({tpl.code})
                            </option>
                          ))}
                        </select>
                        <select
                          value={validationCategory}
                          onChange={(e) => setValidationCategory(e.target.value)}
                          className="w-full rounded-lg border border-line px-2.5 py-1.5 text-xs"
                        >
                          <option value="">Any Test Category</option>
                          {(metadata?.scope_categories || []).map((sc) => (
                            <option key={sc.code} value={sc.code}>
                              {sc.label}
                            </option>
                          ))}
                        </select>
                        <button
                          type="button"
                          onClick={handleValidate}
                          className="w-full inline-flex items-center justify-center gap-1.5 px-3 py-1.5 text-xs font-semibold bg-ink text-white rounded-lg hover:bg-ink"
                        >
                          <CheckCircle2 className="w-3.5 h-3.5" />
                          Run Eligibility Check
                        </button>
                      </div>
                      {validationResult && (
                        <div
                          className={`p-3 rounded-lg border text-xs ${
                            validationResult.is_valid
                              ? "bg-status-success-tint border-status-success/25 text-status-success-ink"
                              : "bg-status-error-tint border-status-error/25 text-status-error-ink"
                          }`}
                        >
                          <p className="font-semibold">
                            {validationResult.is_valid
                              ? "Eligible to Sign & Release Reports"
                              : `Not Eligible (${validationResult.effective_status})`}
                          </p>
                          {validationResult.reasons.length > 0 && (
                            <ul className="mt-1 list-disc list-inside space-y-0.5">
                              {validationResult.reasons.map((r, i) => (
                                <li key={i}>{r}</li>
                              ))}
                            </ul>
                          )}
                        </div>
                      )}
                    </div>
                  </div>
                </>
              )}
            </div>
          </div>
        </div>

        {/* Register Modal */}
        {showCreateModal && (
          <div className="fixed inset-0 z-50 bg-ink/40 flex items-center justify-center p-4">
            <form
              onSubmit={handleCreate}
              className="bg-white rounded-2xl border border-line shadow-xl w-full max-w-lg p-6 space-y-4"
            >
              <h2 className="text-lg font-bold text-ink">Register Authorized Signatory</h2>
              <div className="space-y-3">
                <div>
                  <label className="block text-xs font-medium text-ink-muted mb-1">
                    Laboratory Personnel
                  </label>
                  <select
                    required
                    value={createForm.employee_id}
                    onChange={(e) => {
                      const nextId = e.target.value;
                      const found = metadata?.employees.find((emp) => emp.user_id === nextId);
                      setCreateForm((prev) => ({
                        ...prev,
                        employee_id: nextId,
                        designation: prev.designation || found?.designation || "",
                      }));
                    }}
                    className="w-full rounded-lg border border-line bg-white px-3 py-1.5 text-xs"
                  >
                    <option value="">
                      {isMetaLoading
                        ? "Loading laboratory personnel..."
                        : metadata?.employees?.length
                          ? "Select active laboratory personnel..."
                          : "No active laboratory personnel found"}
                    </option>
                    {(metadata?.employees || []).map((emp) => (
                      <option key={emp.user_id} value={emp.user_id}>
                        {emp.full_name} ({emp.email})
                        {emp.designation ? ` — ${emp.designation}` : ""}
                      </option>
                    ))}
                  </select>
                </div>
                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label className="block text-xs font-medium text-ink-muted mb-1">
                      Designation
                    </label>
                    <input
                      required
                      type="text"
                      value={createForm.designation}
                      onChange={(e) =>
                        setCreateForm({ ...createForm, designation: e.target.value })
                      }
                      placeholder="e.g. Technical Manager"
                      className="w-full rounded-lg border border-line px-3 py-1.5 text-xs"
                    />
                  </div>
                  <div>
                    <label className="block text-xs font-medium text-ink-muted mb-1">
                      Qualification
                    </label>
                    <input
                      type="text"
                      value={createForm.qualification}
                      onChange={(e) =>
                        setCreateForm({ ...createForm, qualification: e.target.value })
                      }
                      placeholder="e.g. Ph.D. Chemistry"
                      className="w-full rounded-lg border border-line px-3 py-1.5 text-xs"
                    />
                  </div>
                </div>
                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label className="block text-xs font-medium text-ink-muted mb-1">
                      Scope Category
                    </label>
                    <select
                      value={createForm.scope_category}
                      onChange={(e) =>
                        setCreateForm({ ...createForm, scope_category: e.target.value })
                      }
                      className="w-full rounded-lg border border-line px-3 py-1.5 text-xs"
                    >
                      {(metadata?.scope_categories || []).map((sc) => (
                        <option key={sc.code} value={sc.code}>
                          {sc.label}
                        </option>
                      ))}
                    </select>
                  </div>
                  <div>
                    <label className="block text-xs font-medium text-ink-muted mb-1">
                      Signature Method
                    </label>
                    <select
                      value={createForm.signature_method}
                      onChange={(e) =>
                        setCreateForm({ ...createForm, signature_method: e.target.value })
                      }
                      className="w-full rounded-lg border border-line px-3 py-1.5 text-xs"
                    >
                      {(metadata?.signature_methods || []).map((m) => (
                        <option key={m.code} value={m.code}>
                          {m.label}
                        </option>
                      ))}
                    </select>
                  </div>
                </div>
                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label className="block text-xs font-medium text-ink-muted mb-1">
                      Valid From
                    </label>
                    <input
                      required
                      type="date"
                      value={createForm.valid_from}
                      onChange={(e) => setCreateForm({ ...createForm, valid_from: e.target.value })}
                      className="w-full rounded-lg border border-line px-3 py-1.5 text-xs"
                    />
                  </div>
                  <div>
                    <label className="block text-xs font-medium text-ink-muted mb-1">
                      Valid Until (optional)
                    </label>
                    <input
                      type="date"
                      value={createForm.valid_until}
                      onChange={(e) =>
                        setCreateForm({ ...createForm, valid_until: e.target.value })
                      }
                      className="w-full rounded-lg border border-line px-3 py-1.5 text-xs"
                    />
                  </div>
                </div>
                <div>
                  <label className="block text-xs font-medium text-ink-muted mb-1">
                    Approval Remarks
                  </label>
                  <input
                    type="text"
                    value={createForm.approval_remarks}
                    onChange={(e) =>
                      setCreateForm({ ...createForm, approval_remarks: e.target.value })
                    }
                    placeholder="Board / QM authorization reference"
                    className="w-full rounded-lg border border-line px-3 py-1.5 text-xs"
                  />
                </div>
              </div>
              <div className="flex justify-end gap-2 pt-3 border-t border-line">
                <button
                  type="button"
                  onClick={() => setShowCreateModal(false)}
                  className="px-3 py-1.5 text-xs font-medium text-ink-muted hover:bg-surface-muted/80 rounded-lg"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={isSaving}
                  className="px-4 py-1.5 text-xs font-semibold bg-primary text-white rounded-lg hover:bg-primary-700"
                >
                  Register Signatory
                </button>
              </div>
            </form>
          </div>
        )}
      </DashboardShell>
    </LabGuard>
  );
}
