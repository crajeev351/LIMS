"use client";

import { useEffect, useState } from "react";
import { Check, Copy, Lock, Plus, RefreshCw, Search, Trash2, X } from "lucide-react";
import { useLabAuth } from "@/modules/auth/LabAuthProvider";
import { LabGuard } from "@/modules/auth/LabGuard";
import { DashboardShell } from "@/components/layout/DashboardShell";
import { labNavItems } from "@/modules/lab/navigation";
import { ConfirmationDialog } from "@/components/ui/ConfirmationDialog";
import { useToast } from "@/components/ui/Toast";
import { api } from "@/services/api";
import type { LabRoleItem, PermissionCatalogItem } from "@lims/shared-types";

export default function LabRolesPage() {
  const { laboratory, user, logout, isAuthenticated, isLoading: isAuthLoading } = useLabAuth();
  const { success: toastSuccess, error: toastError } = useToast();

  const [roles, setRoles] = useState<LabRoleItem[]>([]);
  const [catalog, setCatalog] = useState<PermissionCatalogItem[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [searchQuery, setSearchQuery] = useState("");
  const [selectedRole, setSelectedRole] = useState<LabRoleItem | null>(null);

  // Modal States
  const [isCreateModalOpen, setIsCreateModalOpen] = useState(false);
  const [isCloneModalOpen, setIsCloneModalOpen] = useState(false);
  const [roleToClone, setRoleToClone] = useState<LabRoleItem | null>(null);
  const [roleToDelete, setRoleToDelete] = useState<LabRoleItem | null>(null);

  // Form States for Create / Edit
  const [roleName, setRoleName] = useState("");
  const [roleCode, setRoleCode] = useState("");
  const [roleDescription, setRoleDescription] = useState("");
  const [selectedPermissionIds, setSelectedPermissionIds] = useState<string[]>([]);
  const [isSaving, setIsSaving] = useState(false);

  // Clone Form State
  const [cloneName, setCloneName] = useState("");
  const [cloneCode, setCloneCode] = useState("");
  const [cloneDescription, setCloneDescription] = useState("");

  const loadData = async () => {
    try {
      setIsLoading(true);
      const [rolesRes, catalogRes] = await Promise.all([
        api.getLabRoles(),
        api.getPermissionCatalogue(),
      ]);
      setRoles(rolesRes || []);
      setCatalog(catalogRes || []);
      if (rolesRes && rolesRes.length > 0) {
        const target = selectedRole
          ? rolesRes.find((r) => r.id === selectedRole.id) || rolesRes[0]
          : rolesRes[0];
        if (target) {
          selectRole(target);
        }
      }
    } catch (err: any) {
      toastError(err.message || "Failed to load roles catalogue.");
    } finally {
      setIsLoading(false);
    }
  };

  const selectRole = async (role: LabRoleItem) => {
    setSelectedRole(role);
    if (!role.permissions || role.permissions.length === 0) {
      try {
        const detail = await api.getLabRole(role.id);
        if (detail) {
          setSelectedRole(detail);
        }
      } catch (err) {
        // Fallback to role as is
      }
    }
  };

  useEffect(() => {
    if (!isAuthLoading && isAuthenticated) {
      loadData();
    }
  }, [isAuthLoading, isAuthenticated]);

  const openCreateModal = () => {
    setRoleName("");
    setRoleCode("");
    setRoleDescription("");
    setSelectedPermissionIds([]);
    setIsCreateModalOpen(true);
  };

  const openCloneModal = (role: LabRoleItem) => {
    setRoleToClone(role);
    setCloneName(`${role.name} (Copy)`);
    setCloneCode(role.code ? `${role.code}_COPY` : "");
    setCloneDescription(role.description || "");
    setIsCloneModalOpen(true);
  };

  const handleCreateRole = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!roleName.trim()) {
      toastError("Role name is required.");
      return;
    }

    try {
      setIsSaving(true);
      const newRole = await api.createLabRole({
        name: roleName.trim(),
        code: roleCode.trim() || undefined,
        description: roleDescription.trim() || undefined,
        permission_ids: selectedPermissionIds,
      });

      toastSuccess(`Role '${newRole.name}' created successfully.`);
      setIsCreateModalOpen(false);
      await loadData();
      setSelectedRole(newRole);
    } catch (err: any) {
      toastError(err.message || "Failed to create role.");
    } finally {
      setIsSaving(false);
    }
  };

  const handleCloneRole = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!roleToClone || !cloneName.trim()) {
      toastError("Role name is required for cloning.");
      return;
    }

    try {
      setIsSaving(true);
      const cloned = await api.cloneLabRole(roleToClone.id, {
        name: cloneName.trim(),
        code: cloneCode.trim() || undefined,
        description: cloneDescription.trim() || undefined,
      });

      toastSuccess(`Cloned role '${cloned.name}' successfully.`);
      setIsCloneModalOpen(false);
      await loadData();
      setSelectedRole(cloned);
    } catch (err: any) {
      toastError(err.message || "Failed to clone role.");
    } finally {
      setIsSaving(false);
    }
  };

  const handleDeleteRole = async () => {
    if (!roleToDelete) return;
    try {
      await api.deleteLabRole(roleToDelete.id);
      toastSuccess(`Role '${roleToDelete.name}' retired or removed.`);
      setRoleToDelete(null);
      await loadData();
    } catch (err: any) {
      toastError(err.message || "Failed to delete role.");
    }
  };

  // Group permission catalog by module
  const groupedCatalog = catalog.reduce<Record<string, PermissionCatalogItem[]>>((acc, item) => {
    const list = acc[item.module] || [];
    list.push(item);
    acc[item.module] = list;
    return acc;
  }, {});

  const filteredRoles = roles.filter(
    (r) =>
      r.name.toLowerCase().includes(searchQuery.toLowerCase()) ||
      (r.code && r.code.toLowerCase().includes(searchQuery.toLowerCase()))
  );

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
        <div className="space-y-6">
          {/* Header Action Bar */}
          <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
            <div className="relative flex-1 max-w-md">
              <Search className="w-4 h-4 text-slate-400 absolute left-3 top-3" />
              <input
                type="text"
                placeholder="Search roles by name or code..."
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                className="w-full pl-9 pr-4 py-2 text-sm border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-indigo-500 focus:border-indigo-500"
              />
            </div>
            <div className="flex items-center gap-3">
              <button
                onClick={loadData}
                disabled={isLoading}
                className="p-2 text-slate-600 hover:text-slate-900 border border-slate-300 rounded-lg hover:bg-slate-50 transition-colors"
                title="Refresh"
              >
                <RefreshCw className={`w-4 h-4 ${isLoading ? "animate-spin" : ""}`} />
              </button>
              <button
                onClick={openCreateModal}
                className="inline-flex items-center gap-2 px-4 py-2 text-sm font-medium text-white bg-indigo-600 rounded-lg hover:bg-indigo-700 transition-colors shadow-sm"
              >
                <Plus className="w-4 h-4" />
                Create Custom Role
              </button>
            </div>
          </div>

          {/* Main Layout: Left Column Roles List, Right Column Role Details & Permission Matrix */}
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
            {/* Roles List */}
            <div className="lg:col-span-4 bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden flex flex-col h-[700px]">
              <div className="p-4 border-b border-slate-100 bg-slate-50/50">
                <h3 className="text-sm font-semibold text-slate-900">
                  Configured Roles ({filteredRoles.length})
                </h3>
                <p className="text-xs text-slate-500 mt-0.5">
                  Click a role to view assigned capabilities
                </p>
              </div>

              <div className="flex-1 overflow-y-auto divide-y divide-slate-100">
                {isLoading ? (
                  <div className="py-12 text-center text-sm text-slate-500">Loading roles...</div>
                ) : filteredRoles.length === 0 ? (
                  <div className="py-12 text-center text-sm text-slate-500">
                    No roles match your search.
                  </div>
                ) : (
                  filteredRoles.map((role) => {
                    const isSelected = selectedRole?.id === role.id;
                    return (
                      <div
                        key={role.id}
                        onClick={() => selectRole(role)}
                        className={`p-4 cursor-pointer transition-colors ${
                          isSelected
                            ? "bg-indigo-50/70 border-l-4 border-indigo-600"
                            : "hover:bg-slate-50"
                        }`}
                      >
                        <div className="flex items-start justify-between gap-2">
                          <div>
                            <div className="flex items-center gap-2">
                              <span className="text-sm font-medium text-slate-900">
                                {role.name}
                              </span>
                              {role.is_system_template ? (
                                <span className="text-[10px] font-semibold tracking-wide uppercase px-1.5 py-0.5 rounded bg-slate-100 text-slate-600 flex items-center gap-1">
                                  <Lock className="w-2.5 h-2.5" /> System
                                </span>
                              ) : (
                                <span className="text-[10px] font-semibold tracking-wide uppercase px-1.5 py-0.5 rounded bg-indigo-50 text-indigo-700">
                                  Custom
                                </span>
                              )}
                            </div>
                            <p className="text-xs text-slate-500 mt-1 line-clamp-2">
                              {role.description || "No description provided."}
                            </p>
                          </div>
                        </div>

                        <div className="mt-3 flex items-center justify-between text-xs text-slate-400">
                          <span>{role.permissions?.length || 0} permissions granted</span>
                          <div className="flex items-center gap-2">
                            <button
                              onClick={(e) => {
                                e.stopPropagation();
                                openCloneModal(role);
                              }}
                              className="p-1 hover:text-slate-700 transition-colors"
                              title="Clone Role"
                            >
                              <Copy className="w-3.5 h-3.5" />
                            </button>
                            {!role.is_system_template && (
                              <button
                                onClick={(e) => {
                                  e.stopPropagation();
                                  setRoleToDelete(role);
                                }}
                                className="p-1 hover:text-rose-600 transition-colors"
                                title="Delete / Retire Role"
                              >
                                <Trash2 className="w-3.5 h-3.5" />
                              </button>
                            )}
                          </div>
                        </div>
                      </div>
                    );
                  })
                )}
              </div>
            </div>

            {/* Role Detail & Permission Matrix */}
            <div className="lg:col-span-8 bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden flex flex-col h-[700px]">
              {selectedRole ? (
                <>
                  {/* Selected Role Header */}
                  <div className="p-6 border-b border-slate-100 flex items-start justify-between gap-4">
                    <div>
                      <div className="flex items-center gap-3">
                        <h2 className="text-xl font-bold text-slate-900">{selectedRole.name}</h2>
                        {selectedRole.is_system_template ? (
                          <span className="text-xs font-semibold px-2 py-0.5 rounded-full bg-slate-100 text-slate-600">
                            System Template (Read-Only)
                          </span>
                        ) : (
                          <span className="text-xs font-semibold px-2 py-0.5 rounded-full bg-emerald-50 text-emerald-700">
                            Active Custom Role
                          </span>
                        )}
                      </div>
                      <p className="text-sm text-slate-500 mt-1">
                        {selectedRole.description || "No description for this role."}
                      </p>
                    </div>

                    <div className="flex items-center gap-2">
                      <button
                        onClick={() => openCloneModal(selectedRole)}
                        className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium text-slate-700 bg-white border border-slate-300 rounded-lg hover:bg-slate-50 transition-colors"
                      >
                        <Copy className="w-3.5 h-3.5" />
                        Clone as Custom Role
                      </button>
                    </div>
                  </div>

                  {/* Permissions Matrix */}
                  <div className="flex-1 overflow-y-auto p-6 space-y-6">
                    <div className="flex items-center justify-between">
                      <h3 className="text-sm font-semibold text-slate-900 uppercase tracking-wide">
                        Permission Grants by Module
                      </h3>
                      <span className="text-xs text-slate-500">
                        Total {selectedRole.permissions?.length || 0} active grants
                      </span>
                    </div>

                    {Object.keys(groupedCatalog).length === 0 ? (
                      <div className="text-center py-8 text-sm text-slate-500">
                        No permissions catalog loaded.
                      </div>
                    ) : (
                      Object.entries(groupedCatalog).map(([moduleName, perms]) => {
                        const rolePermCodes = new Set(
                          selectedRole.permissions?.map((p) => p.code) || []
                        );

                        return (
                          <div
                            key={moduleName}
                            className="border border-slate-200 rounded-lg overflow-hidden"
                          >
                            <div className="bg-slate-50 px-4 py-2.5 border-b border-slate-200 flex items-center justify-between">
                              <span className="text-xs font-bold uppercase tracking-wider text-slate-700">
                                {moduleName}
                              </span>
                              <span className="text-xs text-slate-500">
                                {perms.filter((p) => rolePermCodes.has(p.code)).length} /{" "}
                                {perms.length} granted
                              </span>
                            </div>

                            <div className="divide-y divide-slate-100">
                              {perms.map((perm) => {
                                const isGranted = rolePermCodes.has(perm.code);
                                return (
                                  <div
                                    key={perm.id}
                                    className="px-4 py-3 flex items-center justify-between text-sm hover:bg-slate-50/50"
                                  >
                                    <div>
                                      <div className="flex items-center gap-2">
                                        <span className="font-medium text-slate-900">
                                          {perm.name}
                                        </span>
                                        <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-slate-100 text-slate-600">
                                          {perm.action.toUpperCase()}
                                        </span>
                                      </div>
                                      {perm.description && (
                                        <p className="text-xs text-slate-500 mt-0.5">
                                          {perm.description}
                                        </p>
                                      )}
                                    </div>

                                    <div className="flex items-center gap-3">
                                      <span className="text-xs font-mono text-slate-500 uppercase px-2 py-0.5 rounded bg-slate-100">
                                        SCOPE: {perm.scope}
                                      </span>
                                      {isGranted ? (
                                        <span className="inline-flex items-center gap-1 text-xs font-semibold text-emerald-700 bg-emerald-50 px-2 py-0.5 rounded">
                                          <Check className="w-3.5 h-3.5" /> Allowed
                                        </span>
                                      ) : (
                                        <span className="text-xs font-medium text-slate-400 bg-slate-100 px-2 py-0.5 rounded">
                                          Denied
                                        </span>
                                      )}
                                    </div>
                                  </div>
                                );
                              })}
                            </div>
                          </div>
                        );
                      })
                    )}
                  </div>
                </>
              ) : (
                <div className="flex-1 flex items-center justify-center text-slate-400 text-sm">
                  Select a role to review configuration
                </div>
              )}
            </div>
          </div>
        </div>

        {/* Modal: Create Custom Role */}
        {isCreateModalOpen && (
          <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-900/50 backdrop-blur-sm">
            <div className="bg-white rounded-xl shadow-xl border border-slate-200 max-w-2xl w-full max-h-[90vh] flex flex-col">
              <div className="p-5 border-b border-slate-100 flex items-center justify-between">
                <h3 className="text-base font-semibold text-slate-900">
                  Create Custom Laboratory Role
                </h3>
                <button
                  onClick={() => setIsCreateModalOpen(false)}
                  className="text-slate-400 hover:text-slate-600"
                >
                  <X className="w-5 h-5" />
                </button>
              </div>

              <form onSubmit={handleCreateRole} className="flex-1 flex flex-col overflow-hidden">
                <div className="p-6 space-y-4 overflow-y-auto flex-1">
                  <div>
                    <label className="block text-sm font-medium text-slate-700 mb-1">
                      Role Name <span className="text-rose-500">*</span>
                    </label>
                    <input
                      type="text"
                      required
                      placeholder="e.g. Lead Microbiologist"
                      value={roleName}
                      onChange={(e) => setRoleName(e.target.value)}
                      className="w-full px-3 py-2 text-sm border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-indigo-500"
                    />
                  </div>

                  <div>
                    <label className="block text-sm font-medium text-slate-700 mb-1">
                      Role Code (Optional)
                    </label>
                    <input
                      type="text"
                      placeholder="e.g. LEAD_MICRO"
                      value={roleCode}
                      onChange={(e) => setRoleCode(e.target.value.toUpperCase())}
                      className="w-full px-3 py-2 text-sm border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-indigo-500 uppercase font-mono"
                    />
                  </div>

                  <div>
                    <label className="block text-sm font-medium text-slate-700 mb-1">
                      Description
                    </label>
                    <textarea
                      rows={2}
                      placeholder="Operational responsibilities and scope of this role..."
                      value={roleDescription}
                      onChange={(e) => setRoleDescription(e.target.value)}
                      className="w-full px-3 py-2 text-sm border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-indigo-500 resize-none"
                    />
                  </div>

                  {/* Permissions Selection Checklist */}
                  <div className="pt-2">
                    <label className="block text-sm font-medium text-slate-700 mb-2">
                      Assign Initial Permissions ({selectedPermissionIds.length} selected)
                    </label>
                    <div className="border border-slate-200 rounded-lg max-h-60 overflow-y-auto divide-y divide-slate-100 p-2">
                      {catalog.map((perm) => {
                        const isChecked = selectedPermissionIds.includes(perm.id);
                        return (
                          <label
                            key={perm.id}
                            className="flex items-center justify-between p-2 hover:bg-slate-50 cursor-pointer rounded text-xs"
                          >
                            <div className="flex items-center gap-2">
                              <input
                                type="checkbox"
                                checked={isChecked}
                                onChange={() =>
                                  setSelectedPermissionIds((prev) =>
                                    isChecked
                                      ? prev.filter((id) => id !== perm.id)
                                      : [...prev, perm.id]
                                  )
                                }
                                className="h-4 w-4 rounded border-slate-300 text-indigo-600 focus:ring-indigo-500"
                              />
                              <div>
                                <span className="font-medium text-slate-900">{perm.name}</span>
                                <span className="text-slate-500 ml-1.5 font-mono">
                                  ({perm.module} - {perm.action})
                                </span>
                              </div>
                            </div>
                            <span className="font-mono text-slate-400">{perm.scope}</span>
                          </label>
                        );
                      })}
                    </div>
                  </div>
                </div>

                <div className="p-4 border-t border-slate-100 bg-slate-50 flex items-center justify-end gap-3">
                  <button
                    type="button"
                    onClick={() => setIsCreateModalOpen(false)}
                    className="px-4 py-2 text-sm text-slate-700 hover:bg-slate-100 rounded-lg"
                  >
                    Cancel
                  </button>
                  <button
                    type="submit"
                    disabled={isSaving}
                    className="px-4 py-2 text-sm font-medium text-white bg-indigo-600 rounded-lg hover:bg-indigo-700 disabled:opacity-50"
                  >
                    {isSaving ? "Creating Role..." : "Create Role"}
                  </button>
                </div>
              </form>
            </div>
          </div>
        )}

        {/* Modal: Clone Role */}
        {isCloneModalOpen && roleToClone && (
          <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-900/50 backdrop-blur-sm">
            <div className="bg-white rounded-xl shadow-xl border border-slate-200 max-w-md w-full p-6 space-y-4">
              <div className="flex items-center justify-between border-b border-slate-100 pb-3">
                <h3 className="text-base font-semibold text-slate-900 flex items-center gap-2">
                  <Copy className="w-4 h-4 text-indigo-600" />
                  Clone Role: {roleToClone.name}
                </h3>
                <button
                  onClick={() => setIsCloneModalOpen(false)}
                  className="text-slate-400 hover:text-slate-600"
                >
                  <X className="w-5 h-5" />
                </button>
              </div>

              <form onSubmit={handleCloneRole} className="space-y-4">
                <div>
                  <label className="block text-sm font-medium text-slate-700 mb-1">
                    New Role Name <span className="text-rose-500">*</span>
                  </label>
                  <input
                    type="text"
                    required
                    value={cloneName}
                    onChange={(e) => setCloneName(e.target.value)}
                    className="w-full px-3 py-2 text-sm border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-indigo-500"
                  />
                </div>

                <div>
                  <label className="block text-sm font-medium text-slate-700 mb-1">
                    New Role Code
                  </label>
                  <input
                    type="text"
                    value={cloneCode}
                    onChange={(e) => setCloneCode(e.target.value.toUpperCase())}
                    className="w-full px-3 py-2 text-sm border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-indigo-500 font-mono"
                  />
                </div>

                <div>
                  <label className="block text-sm font-medium text-slate-700 mb-1">
                    Description
                  </label>
                  <textarea
                    rows={2}
                    value={cloneDescription}
                    onChange={(e) => setCloneDescription(e.target.value)}
                    className="w-full px-3 py-2 text-sm border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-indigo-500 resize-none"
                  />
                </div>

                <div className="pt-2 flex items-center justify-end gap-3">
                  <button
                    type="button"
                    onClick={() => setIsCloneModalOpen(false)}
                    className="px-4 py-2 text-sm text-slate-700 hover:bg-slate-100 rounded-lg"
                  >
                    Cancel
                  </button>
                  <button
                    type="submit"
                    disabled={isSaving}
                    className="px-4 py-2 text-sm font-medium text-white bg-indigo-600 rounded-lg hover:bg-indigo-700 disabled:opacity-50"
                  >
                    {isSaving ? "Cloning..." : "Clone Role"}
                  </button>
                </div>
              </form>
            </div>
          </div>
        )}

        {/* Delete / Retire Confirmation Dialog */}
        <ConfirmationDialog
          isOpen={!!roleToDelete}
          title="Retire or Delete Role"
          description={`Are you sure you want to retire role '${roleToDelete?.name}'? If active employees are assigned, it will be deactivated to preserve historical audit logs.`}
          confirmText="Retire Role"
          cancelText="Cancel"
          variant="danger"
          onConfirm={handleDeleteRole}
          onClose={() => setRoleToDelete(null)}
        />
      </DashboardShell>
    </LabGuard>
  );
}
