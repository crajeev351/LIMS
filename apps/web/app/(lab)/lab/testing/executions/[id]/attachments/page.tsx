"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import {
  ArrowLeft,
  Camera,
  FileText,
  Image as ImageIcon,
  Plus,
  RefreshCw,
  ShieldCheck,
  Upload,
} from "lucide-react";
import { useLabAuth } from "@/modules/auth/LabAuthProvider";
import { LabGuard } from "@/modules/auth/LabGuard";
import { DashboardShell } from "@/components/layout/DashboardShell";
import { labNavItems } from "@/modules/lab/navigation";
import { useToast } from "@/components/ui/Toast";
import { useTestingMetadata } from "@/hooks/useTestingMetadata";
import { api } from "@/services/api";

interface AttachmentItem {
  id: string;
  execution_id: string;
  file_name: string;
  mime_type: string;
  file_size_bytes: number;
  sha256_hash: string;
  attachment_type: string;
  caption?: string | null;
  parameter_id?: string | null;
  uploaded_by_user_id: string;
  created_at: string;
}

export default function TestAttachmentsConsolePage() {
  const { id } = useParams<{ id: string }>();
  const { user, logout } = useLabAuth();
  const { success: toastSuccess, error: toastError } = useToast();
  const { max_attachment_size_mb } = useTestingMetadata();

  const [attachments, setAttachments] = useState<AttachmentItem[]>([]);
  const [isLoading, setIsLoading] = useState(true);

  // Upload Modal State
  const [showUploadModal, setShowUploadModal] = useState(false);
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [caption, setCaption] = useState("");
  const [attachmentType, setAttachmentType] = useState("EVIDENCE_PHOTO");
  const [parameterId, setParameterId] = useState("");
  const [isUploading, setIsUploading] = useState(false);

  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const loadAttachments = async () => {
    try {
      setIsLoading(true);
      const res = (await api.get(`/api/v1/lab/executions/${id}/attachments`)) as AttachmentItem[];
      setAttachments(res);
    } catch (err: unknown) {
      toastError(err instanceof Error ? err.message : "Failed to load test attachments");
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    if (id) loadAttachments();
  }, [id]);

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    if (e.target.files && e.target.files[0]) {
      const file = e.target.files[0];
      const maxBytes = (max_attachment_size_mb || 25) * 1024 * 1024;
      if (file.size > maxBytes) {
        toastError(`File exceeds maximum configured size of ${max_attachment_size_mb || 25}MB`);
        return;
      }
      setSelectedFile(file);
    }
  };

  const handleUpload = async () => {
    if (!selectedFile) {
      toastError("Please choose a file to upload");
      return;
    }

    try {
      setIsUploading(true);
      const formData = new FormData();
      formData.append("file", selectedFile);
      if (caption) formData.append("caption", caption);
      formData.append("attachment_type", attachmentType);
      if (parameterId) formData.append("parameter_id", parameterId);

      await api.post(`/api/v1/lab/executions/${id}/attachments`, formData, {
        headers: { "Content-Type": "multipart/form-data" },
      });

      toastSuccess("Attachment uploaded and SHA-256 hash verified");
      setShowUploadModal(false);
      setSelectedFile(null);
      setCaption("");
      setParameterId("");
      loadAttachments();
    } catch (err: unknown) {
      toastError(err instanceof Error ? err.message : "Upload failed");
    } finally {
      setIsUploading(false);
    }
  };

  return (
    <LabGuard>
      <DashboardShell
        portalType="lab"
        portalTitle="Laboratory Portal"
        navItems={labNavItems}
        userFullName={user?.fullName || "Technician"}
        userEmail={user?.email || ""}
        userRole="Staff"
        onLogout={logout}
      >
        <div className="space-y-6">
          {/* Header */}
          <div className="flex flex-col md:flex-row md:items-center md:justify-between gap-4 border-b border-[#EDF0F3] pb-4">
            <div className="flex items-center gap-3">
              <Link
                href={`/lab/testing/executions/${id}`}
                className="p-2 rounded-lg border border-[#EDF0F3] hover:bg-[#F8FAFC] transition-colors"
                title="Back to Execution"
              >
                <ArrowLeft className="w-5 h-5 text-[#4A5568]" />
              </Link>
              <div>
                <h1 className="text-xl font-bold text-[#1A202C] tracking-tight">
                  Test Photographs & Evidence Gallery
                </h1>
                <p className="text-xs text-[#718096] mt-0.5">
                  Execution ID: {id} | Max Limit: {max_attachment_size_mb || 25}MB per file | S3
                  SHA-256 Verified
                </p>
              </div>
            </div>

            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={loadAttachments}
                disabled={isLoading}
                className="px-3 py-1.5 text-xs font-medium border border-[#EDF0F3] rounded-lg text-[#4A5568] hover:bg-[#F8FAFC] flex items-center gap-1.5"
              >
                <RefreshCw className={`w-3.5 h-3.5 ${isLoading ? "animate-spin" : ""}`} />
                Refresh
              </button>

              <button
                type="button"
                onClick={() => setShowUploadModal(true)}
                className="px-3.5 py-1.5 text-xs font-semibold bg-[#0891B2] text-white rounded-lg hover:bg-[#0E7490] flex items-center gap-1.5 shadow-sm"
              >
                <Plus className="w-3.5 h-3.5" />
                Upload Evidence File
              </button>
            </div>
          </div>

          {/* Attachments Grid */}
          <div className="bg-white border border-[#EDF0F3] rounded-xl p-5 shadow-2xs space-y-4">
            <h2 className="text-xs font-bold text-[#718096] uppercase tracking-wider">
              Persisted Evidence Files ({attachments.length})
            </h2>

            {attachments.length > 0 ? (
              <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
                {attachments.map((att) => {
                  const isImage = att.mime_type.startsWith("image/");
                  return (
                    <div
                      key={att.id}
                      className="border border-[#EDF0F3] rounded-xl p-4 bg-white hover:border-[#0891B2] hover:shadow-xs transition-all space-y-3"
                    >
                      <div className="flex items-start justify-between gap-2">
                        <div className="flex items-center gap-2">
                          {isImage ? (
                            <ImageIcon className="w-5 h-5 text-[#0891B2] shrink-0" />
                          ) : (
                            <FileText className="w-5 h-5 text-[#64748B] shrink-0" />
                          )}
                          <div>
                            <span className="text-xs font-bold text-[#1A202C] block truncate max-w-[180px]">
                              {att.file_name}
                            </span>
                            <span className="text-3xs text-[#718096]">
                              {(att.file_size_bytes / 1024).toFixed(1)} KB &bull;{" "}
                              {att.attachment_type}
                            </span>
                          </div>
                        </div>

                        <span className="inline-flex items-center gap-1 text-3xs font-semibold text-emerald-700 bg-emerald-50 px-2 py-0.5 rounded border border-emerald-200">
                          <ShieldCheck className="w-3 h-3 text-emerald-600" />
                          Verified
                        </span>
                      </div>

                      {att.caption && (
                        <p className="text-xs text-[#4A5568] bg-[#F8FAFC] p-2 rounded-lg italic">
                          &ldquo;{att.caption}&rdquo;
                        </p>
                      )}

                      <div className="space-y-1 text-3xs text-[#718096] border-t border-[#EDF0F3] pt-2">
                        <div className="flex justify-between">
                          <span>SHA-256:</span>
                          <span className="font-mono text-[#1A202C]">
                            {att.sha256_hash.slice(0, 16)}...
                          </span>
                        </div>
                        <div className="flex justify-between">
                          <span>Uploaded:</span>
                          <span>{new Date(att.created_at).toLocaleString()}</span>
                        </div>
                        {att.parameter_id && (
                          <div className="flex justify-between">
                            <span>Bound Parameter:</span>
                            <span className="font-mono">{att.parameter_id}</span>
                          </div>
                        )}
                      </div>
                    </div>
                  );
                })}
              </div>
            ) : (
              <div className="p-8 text-center border-2 border-dashed border-[#EDF0F3] rounded-xl space-y-2">
                <Camera className="w-8 h-8 mx-auto text-[#CBD5E1]" />
                <p className="text-xs text-[#718096]">
                  No test photographs or evidence uploaded yet.
                </p>
              </div>
            )}
          </div>
        </div>

        {/* Upload Modal */}
        {showUploadModal && (
          <div className="fixed inset-0 z-50 bg-black/40 flex items-center justify-center p-4">
            <div className="bg-white rounded-2xl max-w-md w-full p-6 shadow-xl space-y-4">
              <div className="flex items-center gap-2 text-[#0891B2]">
                <Upload className="w-6 h-6" />
                <h3 className="text-base font-bold text-[#1A202C]">Upload Evidence Attachment</h3>
              </div>
              <p className="text-xs text-[#718096]">
                Upload specimen failure photographs, device graphs, or raw sensor captures. Magic
                bytes and SHA-256 integrity checks will be executed.
              </p>

              <div className="space-y-3">
                <div>
                  <label className="block text-xs font-semibold text-[#4A5568] mb-1">
                    Select File <span className="text-red-500">*</span>
                  </label>
                  <input
                    type="file"
                    ref={fileInputRef}
                    onChange={handleFileChange}
                    className="w-full text-xs border border-[#EDF0F3] rounded-lg p-2 bg-white text-[#1A202C]"
                  />
                  {selectedFile && (
                    <p className="text-3xs text-emerald-600 mt-1">
                      Selected: {selectedFile.name} ({(selectedFile.size / 1024).toFixed(1)} KB)
                    </p>
                  )}
                </div>

                <div>
                  <label className="block text-xs font-semibold text-[#4A5568] mb-1">
                    Attachment Category
                  </label>
                  <select
                    value={attachmentType}
                    onChange={(e) => setAttachmentType(e.target.value)}
                    className="w-full text-xs border border-[#EDF0F3] rounded-lg p-2.5 bg-white text-[#1A202C]"
                  >
                    <option value="EVIDENCE_PHOTO">Specimen Photo / Visual Evidence</option>
                    <option value="DEVICE_GRAPH">Machine / UTM Output Graph</option>
                    <option value="CALIBRATION_SHEET">Field Calibration Certificate</option>
                    <option value="SPECIMEN_FAILURE">Specimen Rupture / Fracture Defect</option>
                    <option value="OTHER">Other Supporting Document / Evidence</option>
                  </select>
                </div>

                <div>
                  <label className="block text-xs font-semibold text-[#4A5568] mb-1">
                    Caption / Description
                  </label>
                  <input
                    type="text"
                    value={caption}
                    onChange={(e) => setCaption(e.target.value)}
                    placeholder="Brief description of visual condition..."
                    className="w-full text-xs border border-[#EDF0F3] rounded-lg p-2.5 bg-white text-[#1A202C]"
                  />
                </div>

                <div>
                  <label className="block text-xs font-semibold text-[#4A5568] mb-1">
                    Bound Parameter Code (Optional)
                  </label>
                  <input
                    type="text"
                    value={parameterId}
                    onChange={(e) => setParameterId(e.target.value)}
                    placeholder="e.g. ULTIMATE_TENSILE_STRENGTH"
                    className="w-full text-xs border border-[#EDF0F3] rounded-lg p-2.5 bg-white text-[#1A202C]"
                  />
                </div>
              </div>

              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setShowUploadModal(false)}
                  className="px-4 py-2 text-xs font-semibold text-[#718096] hover:bg-[#F8FAFC] rounded-lg"
                >
                  Cancel
                </button>
                <button
                  type="button"
                  onClick={handleUpload}
                  disabled={isUploading || !selectedFile}
                  className="px-4 py-2 text-xs font-semibold bg-[#0891B2] text-white rounded-lg hover:bg-[#0E7490]"
                >
                  {isUploading ? "Uploading..." : "Upload & Persist"}
                </button>
              </div>
            </div>
          </div>
        )}
      </DashboardShell>
    </LabGuard>
  );
}
