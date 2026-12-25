"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowLeft, Save, Shield } from "lucide-react";
import { useLabAuth } from "@/modules/auth/LabAuthProvider";
import { LabGuard } from "@/modules/auth/LabGuard";
import { DashboardShell } from "@/components/layout/DashboardShell";
import { labNavItems } from "@/modules/lab/navigation";
import { useToast } from "@/components/ui/Toast";
import { api } from "@/services/api";
import type { LabRoleItem, PermissionCatalogItem } from "@lims/shared-types";

export default function CreateRoleBuilderPage() {
  const router = useRouter();
  const { laboratory, user, logout, isAuthenticated, isLoading: isAuthLoading } = useLabAuth();
  const { success: toastSuccess, error: toastError } = useToast();

  const [roles, setRoles] = useState<LabRoleItem[]>([]);
  const [catalog, setCatalog] = useState<PermissionCatalogItem[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [isSaving, setIsSaving] = useState(false);

  // Form Fields
  const [name, setName] = useState("");
  const [code, setCode] = useState("");
  const [description, setDescription] = useState("");
  const [selectedTemplateId, setSelectedTemplateId] = useState("");
  const [selectedPermissionIds, setSelectedPermissionIds] = useState<string[]>([]);

  useEffect(() => {
    if (isAuthLoading || !isAuthenticated) return;
    async function loadData() {
      try {
        setIsLoading(true);
        const [rolesRes, catalogRes] = await Promise.all([
          api.getLabRoles(),
          api.getPermissionCatalogue(),
        ]);
        setRoles(rolesRes || []);
        setCatalog(catalogRes || []);
      } catch (err: any) {
        toastError(err.message || "Failed to load roles and permissions.");
      } finally {
        setIsLoading(false);
      }
    }
    loadData();
  }, [isAuthLoading, isAuthenticated, toastError]);

  const handleTemplateChange = (templateId: string) => {
    setSelectedTemplateId(templateId);
    if (!templateId) return;

    const sourceRole = roles.find((r) => r.id === templateId);
    if (sourceRole) {
      setName(`${sourceRole.name} (Custom)`);
      setCode(sourceRole.code ? `${sourceRole.code}_CUSTOM` : "");
      setDescription(sourceRole.description || "");
      // Map permissions
      const permIds = sourceRole.permissions?.map((p) => p.permission_id) || [];
      setSelectedPermissionIds(permIds);
    }
  };

  const handleTogglePermission = (permId: string) => {
    setSelectedPermissionIds((prev) =>
      prev.includes(permId) ? prev.filter((id) => id !== permId) : [...prev, permId]
    );
  };

  const handleSelectAllForModule = (perms: PermissionCatalogItem[]) => {
    const ids = perms.map((p) => p.id);
    const allSelected = ids.every((id) => selectedPermissionIds.includes(id));
    if (allSelected) {
      setSelectedPermissionIds((prev) => prev.filter((id) => !ids.includes(id)));
    } else {
      setSelectedPermissionIds((prev) => Array.from(new Set([...prev, ...ids])));
    }
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!name.trim()) {
      toastError("Role name is required.");
      return;
    }

    try {
      setIsSaving(true);
      await api.createLabRole({
        name: name.trim(),
        code: code.trim() || undefined,
        description: description.trim() || undefined,
        permission_ids: selectedPermissionIds,
      });

      toastSuccess(`Custom role '${name}' created successfully.`);
      router.push("/lab/roles");
    } catch (err: any) {
      toastError(err.message || "Failed to create custom role.");
    } finally {
      setIsSaving(false);
    }
  };

  // Group permissions catalog by module
  const groupedCatalog = catalog.reduce<Record<string, PermissionCatalogItem[]>>((acc, item) => {
    const list = acc[item.module] || [];
    list.push(item);
    acc[item.module] = list;
    return acc;
  }, {});

  return (
    <LabGuard>
      <DashboardShell
        portalType="lab"
        portalTitle={laboratory?.name || "Laboratory Admin"}
        navItems={labNavItems}
        userFullName={user?.fullName}
        userEmail={user?.email}
        userRole={user?.role}
        onLogout={logout}
      >
        <div className="max-w-5xl mx-auto space-y-6">
          <div className="flex items-center justify-between">
            <Link
              href="/lab/roles"
              className="inline-flex items-center text-sm font-medium text-ink-muted hover:text-ink transition-colors"
            >
              <ArrowLeft className="w-4 h-4 mr-1.5" />
              Back to Roles & Access Control
            </Link>
          </div>

          <form onSubmit={handleSave} className="space-y-6">
            {/* Template Selector & Role Meta */}
            <div className="bg-white rounded-xl border border-line p-6 space-y-6">
              <div className="border-b border-line pb-4">
                <h2 className="text-lg font-semibold text-ink flex items-center gap-2">
                  <Shield className="w-5 h-5 text-primary" />
                  Custom Role Builder & Initial Permissions
                </h2>
                <p className="text-sm text-ink-muted mt-1">
                  Create a custom operational role or start by cloning an existing system template.
                </p>
              </div>

              {/* Template dropdown */}
              <div>
                <label className="block text-sm font-medium text-ink-muted mb-1">
                  Start from Existing Role / System Template (Optional)
                </label>
                <div className="relative">
                  <select
                    value={selectedTemplateId}
                    onChange={(e) => handleTemplateChange(e.target.value)}
                    className="w-full px-3 py-2 text-sm border border-line-strong rounded-lg focus:outline-none focus:ring-2 focus:ring-primary/15 bg-white"
                  >
                    <option value="">Start with empty permissions matrix</option>
                    {roles.map((r) => (
                      <option key={r.id} value={r.id}>
                        {r.name} {r.is_system_template ? "(System Template)" : "(Custom Role)"}
                      </option>
                    ))}
                  </select>
                </div>
                <p className="text-xs text-ink-muted mt-1">
                  Selecting a role pre-fills the configuration and selected capabilities.
                </p>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-5 pt-2">
                <div>
                  <label className="block text-sm font-medium text-ink-muted mb-1">
                    Role Name <span className="text-status-error">*</span>
                  </label>
                  <input
                    type="text"
                    required
                    placeholder="e.g. Senior Analytical Chemist"
                    value={name}
                    onChange={(e) => setName(e.target.value)}
                    className="w-full px-3 py-2 text-sm border border-line-strong rounded-lg focus:outline-none focus:ring-2 focus:ring-primary/15"
                  />
                </div>

                <div>
                  <label className="block text-sm font-medium text-ink-muted mb-1">
                    Role Code (Identifier)
                  </label>
                  <input
                    type="text"
                    placeholder="e.g. SR_CHEMIST"
                    value={code}
                    onChange={(e) => setCode(e.target.value.toUpperCase())}
                    className="w-full px-3 py-2 text-sm border border-line-strong rounded-lg focus:outline-none focus:ring-2 focus:ring-primary/15 uppercase font-mono"
                  />
                </div>

                <div className="md:col-span-2">
                  <label className="block text-sm font-medium text-ink-muted mb-1">
                    Description
                  </label>
                  <textarea
                    rows={2}
                    placeholder="Operational responsibilities and scope of this role..."
                    value={description}
                    onChange={(e) => setDescription(e.target.value)}
                    className="w-full px-3 py-2 text-sm border border-line-strong rounded-lg focus:outline-none focus:ring-2 focus:ring-primary/15 resize-none"
                  />
                </div>
              </div>
            </div>

            {/* Permission Matrix */}
            <div className="bg-white rounded-xl border border-line p-6 space-y-6">
              <div className="border-b border-line pb-4 flex items-center justify-between">
                <div>
                  <h3 className="text-base font-semibold text-ink">Granular Permission Matrix</h3>
                  <p className="text-sm text-ink-muted mt-0.5">
                    Toggle individual capabilities across functional modules. Currently{" "}
                    <span className="font-semibold text-primary">
                      {selectedPermissionIds.length}
                    </span>{" "}
                    permissions selected.
                  </p>
                </div>

                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={() => setSelectedPermissionIds(catalog.map((c) => c.id))}
                    className="px-3 py-1 text-xs font-medium text-primary hover:text-primary-800 bg-status-info-tint rounded-md"
                  >
                    Select All
                  </button>
                  <button
                    type="button"
                    onClick={() => setSelectedPermissionIds([])}
                    className="px-3 py-1 text-xs font-medium text-ink-muted hover:text-ink bg-surface-muted rounded-md"
                  >
                    Clear All
                  </button>
                </div>
              </div>

              {isLoading ? (
                <div className="py-16 text-center text-sm text-ink-muted">
                  Loading permission catalog...
                </div>
              ) : (
                <div className="space-y-5">
                  {Object.entries(groupedCatalog).map(([moduleName, perms]) => {
                    const modulePermIds = perms.map((p) => p.id);
                    const selectedCount = modulePermIds.filter((id) =>
                      selectedPermissionIds.includes(id)
                    ).length;
                    const isAllSelected = selectedCount === modulePermIds.length;

                    return (
                      <div
                        key={moduleName}
                        className="border border-line rounded-lg overflow-hidden"
                      >
                        <div className="bg-canvas px-4 py-3 border-b border-line flex items-center justify-between">
                          <div className="flex items-center gap-2">
                            <span className="text-xs font-bold uppercase tracking-wider text-ink">
                              {moduleName}
                            </span>
                            <span className="text-xs text-ink-muted">
                              ({selectedCount}/{modulePermIds.length} enabled)
                            </span>
                          </div>

                          <button
                            type="button"
                            onClick={() => handleSelectAllForModule(perms)}
                            className="text-xs font-medium text-primary hover:underline"
                          >
                            {isAllSelected ? "Deselect Module" : "Select Module"}
                          </button>
                        </div>

                        <div className="divide-y divide-line">
                          {perms.map((perm) => {
                            const isChecked = selectedPermissionIds.includes(perm.id);
                            return (
                              <label
                                key={perm.id}
                                className={`px-4 py-3 flex items-center justify-between text-sm cursor-pointer transition-colors ${
                                  isChecked ? "bg-status-info-tint/30" : "hover:bg-surface-subtle"
                                }`}
                              >
                                <div className="flex items-center gap-3">
                                  <input
                                    type="checkbox"
                                    checked={isChecked}
                                    onChange={() => handleTogglePermission(perm.id)}
                                    className="h-4 w-4 rounded border-line-strong text-primary focus:ring-primary/15"
                                  />
                                  <div>
                                    <div className="flex items-center gap-2">
                                      <span className="font-medium text-ink">{perm.name}</span>
                                      <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-surface-muted text-ink-muted">
                                        {perm.action.toUpperCase()}
                                      </span>
                                    </div>
                                    {perm.description && (
                                      <p className="text-xs text-ink-muted mt-0.5">
                                        {perm.description}
                                      </p>
                                    )}
                                  </div>
                                </div>

                                <div className="flex items-center gap-3">
                                  <span className="text-xs font-mono text-ink-muted uppercase px-2 py-0.5 rounded bg-surface-muted">
                                    SCOPE: {perm.scope}
                                  </span>
                                  {isChecked ? (
                                    <span className="text-xs font-semibold text-status-success-ink bg-status-success-tint px-2 py-0.5 rounded">
                                      Granted
                                    </span>
                                  ) : (
                                    <span className="text-xs text-ink-subtle bg-surface-muted px-2 py-0.5 rounded">
                                      Disabled
                                    </span>
                                  )}
                                </div>
                              </label>
                            );
                          })}
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}
            </div>

            {/* Actions */}
            <div className="flex items-center justify-end gap-3 pt-2">
              <Link
                href="/lab/roles"
                className="px-4 py-2 text-sm font-medium text-ink-muted bg-white border border-line-strong rounded-lg hover:bg-surface-subtle transition-colors"
              >
                Cancel
              </Link>
              <button
                type="submit"
                disabled={isSaving || isLoading}
                className="inline-flex items-center gap-2 px-6 py-2.5 text-sm font-medium text-white bg-primary rounded-lg hover:bg-primary-700 transition-colors disabled:opacity-50"
              >
                {isSaving ? (
                  <>
                    <span className="w-4 h-4 border-2 border-white/20 border-t-white rounded-full animate-spin" />
                    Creating Role...
                  </>
                ) : (
                  <>
                    <Save className="w-4 h-4" />
                    Create Custom Role
                  </>
                )}
              </button>
            </div>
          </form>
        </div>
      </DashboardShell>
    </LabGuard>
  );
}
