"use client";

import { useEffect, useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  CheckCircle2,
  Copy,
  Eye,
  FileCode,
  FilePlus2,
  GitBranch,
  Layers,
  Lock,
  RefreshCw,
  Save,
  ShieldAlert,
} from "lucide-react";
import { api } from "@/services/api";
import { useLabAuth } from "@/modules/auth/LabAuthProvider";
import { LabGuard } from "@/modules/auth/LabGuard";
import { DashboardShell } from "@/components/layout/DashboardShell";
import { getLabNavItemsForRole, getLabRoleDisplayName } from "@/modules/lab/navigation";
import { useToast } from "@/components/ui/Toast";
import type { PlaceholderValidationResult, ReportTemplateItem } from "@lims/shared-types";

export default function LabReportTemplatesPage() {
  const { laboratory, user, logout } = useLabAuth();
  const { success: toastSuccess, error: toastError } = useToast();

  const [categoryFilter, setCategoryFilter] = useState<string>("");
  const [selectedTemplateId, setSelectedTemplateId] = useState<string | null>(null);
  const [previewHtml, setPreviewHtml] = useState<string>("");
  const [validationResult, setValidationResult] = useState<PlaceholderValidationResult | null>(
    null
  );
  const [inheritanceChain, setInheritanceChain] = useState<string[]>([]);
  const [isPreviewLoading, setIsPreviewLoading] = useState(false);
  const [isSaving, setIsSaving] = useState(false);

  // Create Modal State
  const [showCreateModal, setShowCreateModal] = useState(false);
  const [createForm, setCreateForm] = useState({
    code: "",
    name: "",
    category: "",
    parent_template_id: "",
    layout_type: "",
    paper_size: "",
    orientation: "",
    watermark_text: "",
    watermark_enabled: false,
  });

  // Editor State for Selected Custom Template
  const [editForm, setEditForm] = useState({
    name: "",
    category: "",
    parent_template_id: "",
    layout_type: "",
    paper_size: "",
    orientation: "",
    status: "",
    lab_name_override: "",
    disclaimer_text: "",
    watermark_enabled: false,
    watermark_text: "",
    styles_css: "",
    body_template_html: "",
  });

  const { data: metadata, isLoading: isMetaLoading } = useQuery({
    queryKey: ["lab", "report-templates", "metadata"],
    queryFn: () => api.getReportTemplateMetadata(),
  });

  const {
    data: templatesResp,
    isLoading: isTemplatesLoading,
    refetch: refetchTemplates,
    isFetching: isTemplatesFetching,
  } = useQuery({
    queryKey: ["lab", "report-templates", categoryFilter],
    queryFn: () =>
      api.listLabReportTemplates({
        category: categoryFilter || undefined,
        page_size: 100,
      }),
  });

  const templates = useMemo(() => templatesResp?.items || [], [templatesResp]);
  const selectedTemplate: ReportTemplateItem | null = useMemo(
    () => templates.find((t) => t.id === selectedTemplateId) || templates[0] || null,
    [templates, selectedTemplateId]
  );

  const categories = metadata?.categories || [];
  const paperSizes = metadata?.paper_sizes || [];
  const orientations = metadata?.orientations || [];
  const layoutTypes = metadata?.layout_types || [];
  const statuses = metadata?.template_statuses || [];

  // Initialize create defaults from dynamic metadata once loaded
  useEffect(() => {
    if (!metadata) return;
    setCreateForm((prev) => ({
      ...prev,
      category: prev.category || metadata.categories[0]?.code || "",
      layout_type: prev.layout_type || metadata.layout_types[0]?.code || "",
      paper_size: prev.paper_size || metadata.paper_sizes[0]?.code || "",
      orientation: prev.orientation || metadata.orientations[0]?.code || "",
    }));
  }, [metadata]);

  // Sync editor form when selectedTemplate changes
  useEffect(() => {
    if (!selectedTemplate) return;
    const hdr = (selectedTemplate.header_config || {}) as Record<string, unknown>;
    const ftr = (selectedTemplate.footer_config || {}) as Record<string, unknown>;
    const wm = (selectedTemplate.watermark_config || {}) as Record<string, unknown>;
    setEditForm({
      name: selectedTemplate.name || "",
      category: selectedTemplate.category || "",
      parent_template_id: selectedTemplate.parent_template_id || "",
      layout_type: selectedTemplate.layout_type || "",
      paper_size: selectedTemplate.paper_size || "",
      orientation: selectedTemplate.orientation || "",
      status: selectedTemplate.status || "",
      lab_name_override: typeof hdr.lab_name === "string" ? hdr.lab_name : "",
      disclaimer_text: typeof ftr.disclaimer_text === "string" ? ftr.disclaimer_text : "",
      watermark_enabled: Boolean(wm.enabled),
      watermark_text: typeof wm.text === "string" ? wm.text : "",
      styles_css: selectedTemplate.styles_css || "",
      body_template_html: selectedTemplate.body_template_html || "",
    });
  }, [selectedTemplate]);

  // Load preview automatically when selectedTemplate changes
  useEffect(() => {
    if (!selectedTemplate) return;
    let cancelled = false;
    async function loadPreview() {
      if (!selectedTemplate) return;
      setIsPreviewLoading(true);
      try {
        const res = await api.previewReportTemplate(selectedTemplate.id);
        if (!cancelled) {
          setPreviewHtml(res.rendered_html);
          setValidationResult(res.validation);
          setInheritanceChain(res.inheritance_chain);
        }
      } catch (err) {
        if (!cancelled) {
          toastError(err instanceof Error ? err.message : "Failed to render template preview");
        }
      } finally {
        if (!cancelled) setIsPreviewLoading(false);
      }
    }
    loadPreview();
    return () => {
      cancelled = true;
    };
  }, [selectedTemplate, toastError]);

  const handleLivePreview = async () => {
    if (!selectedTemplate) return;
    setIsPreviewLoading(true);
    try {
      const res = await api.previewReportTemplate(selectedTemplate.id, {
        include_draft_watermark: true,
        overrides: {
          name: editForm.name,
          category: editForm.category || undefined,
          layout_type: editForm.layout_type || undefined,
          paper_size: editForm.paper_size || undefined,
          orientation: editForm.orientation || undefined,
          header_config: {
            ...(selectedTemplate.header_config || {}),
            lab_name: editForm.lab_name_override || undefined,
          },
          footer_config: {
            ...(selectedTemplate.footer_config || {}),
            disclaimer_text: editForm.disclaimer_text || undefined,
          },
          watermark_config: {
            enabled: editForm.watermark_enabled,
            text: editForm.watermark_text || undefined,
          },
          styles_css: editForm.styles_css || undefined,
          body_template_html: editForm.body_template_html || undefined,
        },
      });
      setPreviewHtml(res.rendered_html);
      setValidationResult(res.validation);
      setInheritanceChain(res.inheritance_chain);
      toastSuccess("Live preview updated");
    } catch (err) {
      toastError(err instanceof Error ? err.message : "Failed to run live preview");
    } finally {
      setIsPreviewLoading(false);
    }
  };

  const handleSaveTemplate = async () => {
    if (!selectedTemplate || !selectedTemplate.tenant_id) return;
    setIsSaving(true);
    try {
      await api.updateLabReportTemplate(selectedTemplate.id, {
        name: editForm.name,
        category: editForm.category || undefined,
        parent_template_id: editForm.parent_template_id || null,
        layout_type: editForm.layout_type || undefined,
        paper_size: editForm.paper_size || undefined,
        orientation: editForm.orientation || undefined,
        status: editForm.status || undefined,
        header_config: {
          ...(selectedTemplate.header_config || {}),
          lab_name: editForm.lab_name_override || undefined,
        },
        footer_config: {
          ...(selectedTemplate.footer_config || {}),
          disclaimer_text: editForm.disclaimer_text || undefined,
        },
        watermark_config: {
          enabled: editForm.watermark_enabled,
          text: editForm.watermark_text || undefined,
        },
        styles_css: editForm.styles_css || undefined,
        body_template_html: editForm.body_template_html || undefined,
      });
      await refetchTemplates();
      await handleLivePreview();
      toastSuccess("Template configuration saved");
    } catch (err) {
      toastError(err instanceof Error ? err.message : "Failed to save template");
    } finally {
      setIsSaving(false);
    }
  };

  const handleForkMaster = async (tpl: ReportTemplateItem) => {
    setIsSaving(true);
    try {
      const forked = await api.forkLabReportTemplate(
        tpl.id,
        `${tpl.code}_${Date.now().toString().slice(-4)}`
      );
      await refetchTemplates();
      setSelectedTemplateId(forked.id);
      toastSuccess(`Forked master template as ${forked.code}`);
    } catch (err) {
      toastError(err instanceof Error ? err.message : "Failed to fork template");
    } finally {
      setIsSaving(false);
    }
  };

  const handleCreateNewVersion = async () => {
    if (!selectedTemplate || !selectedTemplate.tenant_id) return;
    setIsSaving(true);
    try {
      const nextVer = await api.createLabReportTemplateVersion(selectedTemplate.id, {
        name: editForm.name,
        layout_type: editForm.layout_type || undefined,
        paper_size: editForm.paper_size || undefined,
        orientation: editForm.orientation || undefined,
        status: editForm.status || undefined,
      });
      await refetchTemplates();
      setSelectedTemplateId(nextVer.id);
      toastSuccess(`Created version v${nextVer.version} of ${nextVer.code}`);
    } catch (err) {
      toastError(err instanceof Error ? err.message : "Failed to create template version");
    } finally {
      setIsSaving(false);
    }
  };

  const handleCreateTemplate = async (e: React.FormEvent) => {
    e.preventDefault();
    setIsSaving(true);
    try {
      const created = await api.createLabReportTemplate({
        code: createForm.code.trim(),
        name: createForm.name.trim(),
        category: createForm.category,
        parent_template_id: createForm.parent_template_id || null,
        layout_type: createForm.layout_type,
        paper_size: createForm.paper_size,
        orientation: createForm.orientation,
        watermark_config: {
          enabled: createForm.watermark_enabled,
          text: createForm.watermark_text || undefined,
        },
      });
      setShowCreateModal(false);
      await refetchTemplates();
      setSelectedTemplateId(created.id);
      toastSuccess(`Created template ${created.code} (v${created.version})`);
    } catch (err) {
      toastError(err instanceof Error ? err.message : "Failed to create template");
    } finally {
      setIsSaving(false);
    }
  };

  const navItems = getLabNavItemsForRole(user?.role, user?.roleName);
  const roleDisplay = getLabRoleDisplayName(user?.role, user?.roleName);
  const isCustomTemplate = Boolean(selectedTemplate?.tenant_id);

  return (
    <LabGuard>
      <DashboardShell
        portalType="lab"
        portalTitle={laboratory?.name || "Laboratory Workspace"}
        navItems={navItems}
        userFullName={user?.fullName || "Lab Administrator"}
        userEmail={user?.email || ""}
        userRole={roleDisplay}
        onLogout={logout}
      >
        <div className="max-w-7xl mx-auto space-y-6 p-6">
          {/* Header */}
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-line pb-4">
            <div>
              <h1 className="text-2xl font-bold text-ink flex items-center gap-2">
                <Layers className="w-6 h-6 text-primary" />
                Report Template Configuration
              </h1>
              <p className="text-sm text-ink-muted mt-1">
                Configure categories, layout inheritance, mandatory quality invariants, and live
                template previews.
              </p>
            </div>
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => refetchTemplates()}
                disabled={isTemplatesFetching}
                className="inline-flex items-center gap-1.5 px-3 py-2 text-xs font-medium rounded-lg border border-line bg-white text-ink-muted hover:bg-surface-subtle"
              >
                <RefreshCw className={`w-3.5 h-3.5 ${isTemplatesFetching ? "animate-spin" : ""}`} />
                Refresh
              </button>
              <button
                type="button"
                onClick={() => setShowCreateModal(true)}
                className="inline-flex items-center gap-1.5 px-4 py-2 text-xs font-semibold rounded-lg bg-primary text-white hover:bg-primary-700"
              >
                <FilePlus2 className="w-4 h-4" />
                New Template
              </button>
            </div>
          </div>

          {/* Category Filter Chips (rendered dynamically from API metadata) */}
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => setCategoryFilter("")}
              className={`px-3 py-1.5 rounded-full text-xs font-medium border transition ${
                categoryFilter === ""
                  ? "bg-primary text-white border-primary"
                  : "bg-white text-ink-muted border-line hover:bg-surface-subtle"
              }`}
            >
              All Categories
            </button>
            {categories.map((cat) => (
              <button
                key={cat.code}
                type="button"
                onClick={() => setCategoryFilter(cat.code)}
                className={`px-3 py-1.5 rounded-full text-xs font-medium border transition ${
                  categoryFilter === cat.code
                    ? "bg-primary text-white border-primary"
                    : "bg-white text-ink-muted border-line hover:bg-surface-subtle"
                }`}
              >
                {cat.display_name}
              </button>
            ))}
          </div>

          {/* Main Grid: Template List | Editor | Live Preview */}
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
            {/* Left Sidebar: Template Inventory */}
            <div className="lg:col-span-3 bg-white border border-line rounded-xl p-4 space-y-3 h-fit">
              <h2 className="text-xs font-semibold uppercase tracking-wider text-ink-muted">
                Templates ({templates.length})
              </h2>
              {isMetaLoading || isTemplatesLoading ? (
                <p className="text-xs text-ink-subtle py-6 text-center">Loading templates...</p>
              ) : templates.length === 0 ? (
                <p className="text-xs text-ink-subtle py-6 text-center">
                  No report templates configured yet.
                </p>
              ) : (
                <div className="space-y-2 max-h-[640px] overflow-y-auto pr-1">
                  {templates.map((tpl) => {
                    const isSelected = selectedTemplate?.id === tpl.id;
                    const isMaster = !tpl.tenant_id;
                    return (
                      <div
                        key={tpl.id}
                        onClick={() => setSelectedTemplateId(tpl.id)}
                        className={`p-3 rounded-lg border cursor-pointer transition ${
                          isSelected
                            ? "border-primary bg-status-info-tint/60"
                            : "border-line hover:border-line-strong bg-white"
                        }`}
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-mono text-[11px] font-semibold text-ink truncate">
                            {tpl.code}
                          </span>
                          <span className="text-[10px] font-bold px-1.5 py-0.5 rounded bg-surface-muted text-ink-muted">
                            v{tpl.version}
                          </span>
                        </div>
                        <div className="text-xs font-medium text-ink mt-1 line-clamp-1">
                          {tpl.name}
                        </div>
                        <div className="flex items-center justify-between mt-2 text-[10px] text-ink-muted">
                          <span>{tpl.category}</span>
                          {isMaster ? (
                            <span className="inline-flex items-center gap-0.5 text-status-warning-ink font-medium">
                              <Lock className="w-2.5 h-2.5" /> Master
                            </span>
                          ) : (
                            <span className="text-status-success-ink font-medium">Custom</span>
                          )}
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}
            </div>

            {/* Center Column: Configuration & Inheritance Editor */}
            <div className="lg:col-span-4 bg-white border border-line rounded-xl p-5 space-y-4 h-fit">
              {selectedTemplate ? (
                <>
                  <div className="flex items-start justify-between gap-3 border-b border-line pb-3">
                    <div>
                      <div className="text-xs font-mono text-ink-muted">
                        {selectedTemplate.code} · v{selectedTemplate.version}
                      </div>
                      <h2 className="text-base font-bold text-ink mt-0.5">
                        {selectedTemplate.name}
                      </h2>
                    </div>
                    {!isCustomTemplate ? (
                      <button
                        type="button"
                        onClick={() => handleForkMaster(selectedTemplate)}
                        disabled={isSaving}
                        className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg text-xs font-medium bg-status-info-tint text-primary hover:bg-status-info-tint border border-primary/20"
                      >
                        <Copy className="w-3.5 h-3.5" />
                        Fork
                      </button>
                    ) : (
                      <button
                        type="button"
                        onClick={handleCreateNewVersion}
                        disabled={isSaving}
                        className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg text-xs font-medium bg-surface-muted text-ink-muted hover:bg-surface-muted"
                      >
                        <GitBranch className="w-3.5 h-3.5" />
                        New Version
                      </button>
                    )}
                  </div>

                  {!isCustomTemplate && (
                    <div className="text-xs bg-status-warning-tint border border-signal-yellow/40 text-status-warning-ink rounded-lg p-2.5">
                      Platform master templates are read-only. Click <strong>Fork</strong> to create
                      a customized laboratory copy.
                    </div>
                  )}

                  {inheritanceChain.length > 1 && (
                    <div className="text-xs bg-canvas border border-line rounded-lg p-2.5 text-ink-muted">
                      Inheritance Depth: <strong>{inheritanceChain.length}</strong> level(s)
                    </div>
                  )}

                  <div className="space-y-3">
                    <div>
                      <label className="block text-xs font-medium text-ink-muted mb-1">
                        Template Name
                      </label>
                      <input
                        type="text"
                        disabled={!isCustomTemplate}
                        value={editForm.name}
                        onChange={(e) => setEditForm({ ...editForm, name: e.target.value })}
                        className="w-full rounded-lg border border-line px-3 py-1.5 text-xs disabled:bg-canvas"
                      />
                    </div>

                    <div className="grid grid-cols-2 gap-3">
                      <div>
                        <label className="block text-xs font-medium text-ink-muted mb-1">
                          Category
                        </label>
                        <select
                          disabled={!isCustomTemplate}
                          value={editForm.category}
                          onChange={(e) => setEditForm({ ...editForm, category: e.target.value })}
                          className="w-full rounded-lg border border-line px-2.5 py-1.5 text-xs disabled:bg-canvas"
                        >
                          {categories.map((cat) => (
                            <option key={cat.code} value={cat.code}>
                              {cat.display_name}
                            </option>
                          ))}
                        </select>
                      </div>

                      <div>
                        <label className="block text-xs font-medium text-ink-muted mb-1">
                          Status
                        </label>
                        <select
                          disabled={!isCustomTemplate}
                          value={editForm.status}
                          onChange={(e) => setEditForm({ ...editForm, status: e.target.value })}
                          className="w-full rounded-lg border border-line px-2.5 py-1.5 text-xs disabled:bg-canvas"
                        >
                          {statuses.map((s) => (
                            <option key={s.code} value={s.code}>
                              {s.label}
                            </option>
                          ))}
                        </select>
                      </div>
                    </div>

                    <div className="grid grid-cols-3 gap-2">
                      <div>
                        <label className="block text-xs font-medium text-ink-muted mb-1">
                          Layout
                        </label>
                        <select
                          disabled={!isCustomTemplate}
                          value={editForm.layout_type}
                          onChange={(e) =>
                            setEditForm({ ...editForm, layout_type: e.target.value })
                          }
                          className="w-full rounded-lg border border-line px-2 py-1.5 text-xs disabled:bg-canvas"
                        >
                          {layoutTypes.map((lt) => (
                            <option key={lt.code} value={lt.code}>
                              {lt.label}
                            </option>
                          ))}
                        </select>
                      </div>
                      <div>
                        <label className="block text-xs font-medium text-ink-muted mb-1">
                          Paper Size
                        </label>
                        <select
                          disabled={!isCustomTemplate}
                          value={editForm.paper_size}
                          onChange={(e) => setEditForm({ ...editForm, paper_size: e.target.value })}
                          className="w-full rounded-lg border border-line px-2 py-1.5 text-xs disabled:bg-canvas"
                        >
                          {paperSizes.map((ps) => (
                            <option key={ps.code} value={ps.code}>
                              {ps.label}
                            </option>
                          ))}
                        </select>
                      </div>
                      <div>
                        <label className="block text-xs font-medium text-ink-muted mb-1">
                          Orientation
                        </label>
                        <select
                          disabled={!isCustomTemplate}
                          value={editForm.orientation}
                          onChange={(e) =>
                            setEditForm({ ...editForm, orientation: e.target.value })
                          }
                          className="w-full rounded-lg border border-line px-2 py-1.5 text-xs disabled:bg-canvas"
                        >
                          {orientations.map((o) => (
                            <option key={o.code} value={o.code}>
                              {o.label}
                            </option>
                          ))}
                        </select>
                      </div>
                    </div>

                    <div>
                      <label className="block text-xs font-medium text-ink-muted mb-1">
                        Header Laboratory Display Override
                      </label>
                      <input
                        type="text"
                        disabled={!isCustomTemplate}
                        value={editForm.lab_name_override}
                        onChange={(e) =>
                          setEditForm({ ...editForm, lab_name_override: e.target.value })
                        }
                        className="w-full rounded-lg border border-line px-3 py-1.5 text-xs disabled:bg-canvas"
                      />
                    </div>

                    <div>
                      <label className="block text-xs font-medium text-ink-muted mb-1">
                        Footer Disclaimer Text
                      </label>
                      <textarea
                        rows={2}
                        disabled={!isCustomTemplate}
                        value={editForm.disclaimer_text}
                        onChange={(e) =>
                          setEditForm({ ...editForm, disclaimer_text: e.target.value })
                        }
                        className="w-full rounded-lg border border-line px-3 py-1.5 text-xs disabled:bg-canvas"
                      />
                    </div>

                    <div className="flex items-center gap-3 pt-1">
                      <label className="inline-flex items-center gap-1.5 text-xs text-ink-muted">
                        <input
                          type="checkbox"
                          disabled={!isCustomTemplate}
                          checked={editForm.watermark_enabled}
                          onChange={(e) =>
                            setEditForm({ ...editForm, watermark_enabled: e.target.checked })
                          }
                        />
                        Enable Watermark
                      </label>
                      {editForm.watermark_enabled && (
                        <input
                          type="text"
                          disabled={!isCustomTemplate}
                          value={editForm.watermark_text}
                          onChange={(e) =>
                            setEditForm({ ...editForm, watermark_text: e.target.value })
                          }
                          className="flex-1 rounded-lg border border-line px-2.5 py-1 text-xs disabled:bg-canvas"
                        />
                      )}
                    </div>

                    <div>
                      <label className="block text-xs font-medium text-ink-muted mb-1">
                        Custom CSS Overrides
                      </label>
                      <textarea
                        rows={2}
                        disabled={!isCustomTemplate}
                        value={editForm.styles_css}
                        onChange={(e) => setEditForm({ ...editForm, styles_css: e.target.value })}
                        className="w-full rounded-lg border border-line px-3 py-1.5 text-xs font-mono disabled:bg-canvas"
                      />
                    </div>

                    {/* Placeholder Validation Banner */}
                    {validationResult && (
                      <div
                        className={`rounded-lg border p-2.5 text-xs ${
                          validationResult.is_valid
                            ? "bg-status-success-tint border-status-success/25 text-status-success-ink"
                            : "bg-status-error-tint border-status-error/25 text-status-error-ink"
                        }`}
                      >
                        <div className="flex items-center gap-1.5 font-semibold">
                          {validationResult.is_valid ? (
                            <CheckCircle2 className="w-3.5 h-3.5" />
                          ) : (
                            <ShieldAlert className="w-3.5 h-3.5" />
                          )}
                          Quality Fields &amp; Placeholders:{" "}
                          {validationResult.is_valid ? "Valid" : "Attention Needed"}
                        </div>
                        <div className="mt-1 text-[11px]">
                          Required: {validationResult.required_placeholders.join(", ")}
                        </div>
                      </div>
                    )}

                    <div className="flex items-center justify-end gap-2 pt-2 border-t border-line">
                      <button
                        type="button"
                        onClick={handleLivePreview}
                        disabled={isPreviewLoading}
                        className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium rounded-lg border border-line bg-white text-ink-muted hover:bg-surface-subtle"
                      >
                        <Eye className="w-3.5 h-3.5" />
                        Live Preview
                      </button>
                      {isCustomTemplate && (
                        <button
                          type="button"
                          onClick={handleSaveTemplate}
                          disabled={isSaving}
                          className="inline-flex items-center gap-1.5 px-4 py-1.5 text-xs font-semibold rounded-lg bg-primary text-white hover:bg-primary-700"
                        >
                          <Save className="w-3.5 h-3.5" />
                          Save Changes
                        </button>
                      )}
                    </div>
                  </div>
                </>
              ) : (
                <div className="py-12 text-center text-xs text-ink-subtle">
                  Select a template from the left list to inspect or edit configuration.
                </div>
              )}
            </div>

            {/* Right Column: Live Rendered HTML Preview */}
            <div className="lg:col-span-5 bg-white border border-line rounded-xl p-4 flex flex-col">
              <div className="flex items-center justify-between pb-3 border-b border-line">
                <div className="flex items-center gap-1.5 text-xs font-semibold text-ink-muted">
                  <FileCode className="w-4 h-4 text-primary" />
                  Rendered Preview
                </div>
                {isPreviewLoading && (
                  <span className="text-[11px] text-ink-subtle">Rendering...</span>
                )}
              </div>
              <div className="mt-3 flex-1 min-h-[600px] border border-line rounded-lg overflow-hidden bg-canvas">
                {previewHtml ? (
                  <iframe
                    title="Report Template Preview"
                    srcDoc={previewHtml}
                    sandbox="allow-same-origin"
                    className="w-full h-[620px] bg-white"
                  />
                ) : (
                  <div className="h-[620px] flex items-center justify-center text-xs text-ink-subtle">
                    Preview will appear here
                  </div>
                )}
              </div>
            </div>
          </div>
        </div>

        {/* Create New Template Modal */}
        {showCreateModal && (
          <div className="fixed inset-0 z-50 bg-black/40 flex items-center justify-center p-4">
            <form
              onSubmit={handleCreateTemplate}
              className="bg-white rounded-2xl max-w-md w-full p-6 shadow-xl space-y-4"
            >
              <h3 className="text-base font-bold text-ink">Create Custom Report Template</h3>
              <div className="space-y-3">
                <div>
                  <label className="block text-xs font-medium text-ink-muted mb-1">
                    Template Code
                  </label>
                  <input
                    required
                    value={createForm.code}
                    onChange={(e) => setCreateForm({ ...createForm, code: e.target.value })}
                    className="w-full rounded-lg border border-line px-3 py-1.5 text-xs font-mono"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-ink-muted mb-1">
                    Template Name
                  </label>
                  <input
                    required
                    value={createForm.name}
                    onChange={(e) => setCreateForm({ ...createForm, name: e.target.value })}
                    className="w-full rounded-lg border border-line px-3 py-1.5 text-xs"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-ink-muted mb-1">Category</label>
                  <select
                    required
                    value={createForm.category}
                    onChange={(e) => setCreateForm({ ...createForm, category: e.target.value })}
                    className="w-full rounded-lg border border-line px-3 py-1.5 text-xs"
                  >
                    {categories.map((cat) => (
                      <option key={cat.code} value={cat.code}>
                        {cat.display_name}
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="block text-xs font-medium text-ink-muted mb-1">
                    Inherit From Base Template (Optional)
                  </label>
                  <select
                    value={createForm.parent_template_id}
                    onChange={(e) =>
                      setCreateForm({ ...createForm, parent_template_id: e.target.value })
                    }
                    className="w-full rounded-lg border border-line px-3 py-1.5 text-xs"
                  >
                    <option value="">None (Standalone)</option>
                    {templates.map((t) => (
                      <option key={t.id} value={t.id}>
                        {t.code} (v{t.version}) — {t.name}
                      </option>
                    ))}
                  </select>
                </div>
                <div className="grid grid-cols-3 gap-2">
                  <div>
                    <label className="block text-xs font-medium text-ink-muted mb-1">Layout</label>
                    <select
                      value={createForm.layout_type}
                      onChange={(e) =>
                        setCreateForm({ ...createForm, layout_type: e.target.value })
                      }
                      className="w-full rounded-lg border border-line px-2 py-1.5 text-xs"
                    >
                      {layoutTypes.map((lt) => (
                        <option key={lt.code} value={lt.code}>
                          {lt.label}
                        </option>
                      ))}
                    </select>
                  </div>
                  <div>
                    <label className="block text-xs font-medium text-ink-muted mb-1">Paper</label>
                    <select
                      value={createForm.paper_size}
                      onChange={(e) => setCreateForm({ ...createForm, paper_size: e.target.value })}
                      className="w-full rounded-lg border border-line px-2 py-1.5 text-xs"
                    >
                      {paperSizes.map((ps) => (
                        <option key={ps.code} value={ps.code}>
                          {ps.code}
                        </option>
                      ))}
                    </select>
                  </div>
                  <div>
                    <label className="block text-xs font-medium text-ink-muted mb-1">
                      Orientation
                    </label>
                    <select
                      value={createForm.orientation}
                      onChange={(e) =>
                        setCreateForm({ ...createForm, orientation: e.target.value })
                      }
                      className="w-full rounded-lg border border-line px-2 py-1.5 text-xs"
                    >
                      {orientations.map((o) => (
                        <option key={o.code} value={o.code}>
                          {o.code}
                        </option>
                      ))}
                    </select>
                  </div>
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
                  Create Template
                </button>
              </div>
            </form>
          </div>
        )}
      </DashboardShell>
    </LabGuard>
  );
}
