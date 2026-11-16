"use client";

import { useEffect, useState } from "react";
import {
  Edit2,
  FolderTree,
  Plus,
  RefreshCw,
  Search,
  Trash2,
  UserCheck,
  Users,
  X,
} from "lucide-react";
import { useLabAuth } from "@/modules/auth/LabAuthProvider";
import { LabGuard } from "@/modules/auth/LabGuard";
import { DashboardShell } from "@/components/layout/DashboardShell";
import { labNavItems } from "@/modules/lab/navigation";
import { ConfirmationDialog } from "@/components/ui/ConfirmationDialog";
import { useToast } from "@/components/ui/Toast";
import { api } from "@/services/api";
import type { LabSectionItem, LabUserListItem } from "@lims/shared-types";

export default function LabSectionsPage() {
  const { laboratory, user, logout, isAuthenticated, isLoading: isAuthLoading } = useLabAuth();
  const { success: toastSuccess, error: toastError } = useToast();

  const [sections, setSections] = useState<LabSectionItem[]>([]);
  const [users, setUsers] = useState<LabUserListItem[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [searchQuery, setSearchQuery] = useState("");

  // Modals
  const [isSectionModalOpen, setIsSectionModalOpen] = useState(false);
  const [editingSection, setEditingSection] = useState<LabSectionItem | null>(null);
  const [sectionToDelete, setSectionToDelete] = useState<LabSectionItem | null>(null);
  const [isAssignManagerModalOpen, setIsAssignManagerModalOpen] = useState(false);
  const [selectedSectionForManager, setSelectedSectionForManager] = useState<LabSectionItem | null>(
    null
  );
  const [newManagerMembershipId, setNewManagerMembershipId] = useState<string>("");

  // Form State
  const [formName, setFormName] = useState("");
  const [formCode, setFormCode] = useState("");
  const [formDescription, setFormDescription] = useState("");
  const [formManagerId, setFormManagerId] = useState<string>("");
  const [isSaving, setIsSaving] = useState(false);

  const loadData = async () => {
    try {
      setIsLoading(true);
      const [sectionsRes, usersRes] = await Promise.all([
        api.getLabSections(),
        api.getLabUsers({ page: 1, page_size: 100, status: "ACTIVE" }),
      ]);
      setSections(sectionsRes || []);
      setUsers(usersRes?.items || []);
    } catch (err: any) {
      toastError(err.message || "Failed to load sections.");
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    if (!isAuthLoading && isAuthenticated) {
      loadData();
    }
  }, [isAuthLoading, isAuthenticated]);

  const openCreateModal = () => {
    setEditingSection(null);
    setFormName("");
    setFormCode("");
    setFormDescription("");
    setFormManagerId("");
    setIsSectionModalOpen(true);
  };

  const openEditModal = (sec: LabSectionItem) => {
    setEditingSection(sec);
    setFormName(sec.name);
    setFormCode(sec.code);
    setFormDescription(sec.description || "");
    setFormManagerId(sec.manager_membership_id || "");
    setIsSectionModalOpen(true);
  };

  const openAssignManager = (sec: LabSectionItem) => {
    setSelectedSectionForManager(sec);
    setNewManagerMembershipId(sec.manager_membership_id || "");
    setIsAssignManagerModalOpen(true);
  };

  const handleSaveSection = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!formName.trim() || !formCode.trim()) {
      toastError("Section name and code are required.");
      return;
    }

    try {
      setIsSaving(true);
      if (editingSection) {
        await api.updateLabSection(editingSection.id, {
          name: formName.trim(),
          code: formCode.trim().toUpperCase(),
          description: formDescription.trim() || undefined,
          manager_membership_id: formManagerId || undefined,
        });
        toastSuccess(`Section '${formName}' updated successfully.`);
      } else {
        await api.createLabSection({
          name: formName.trim(),
          code: formCode.trim().toUpperCase(),
          description: formDescription.trim() || undefined,
          manager_membership_id: formManagerId || undefined,
        });
        toastSuccess(`Section '${formName}' created successfully.`);
      }
      setIsSectionModalOpen(false);
      await loadData();
    } catch (err: any) {
      toastError(err.message || "Failed to save section.");
    } finally {
      setIsSaving(false);
    }
  };

  const handleAssignManager = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedSectionForManager) return;

    try {
      setIsSaving(true);
      await api.assignSectionManager(selectedSectionForManager.id, {
        manager_membership_id: newManagerMembershipId || null,
      });
      toastSuccess(`Section manager updated.`);
      setIsAssignManagerModalOpen(false);
      await loadData();
    } catch (err: any) {
      toastError(err.message || "Failed to assign section manager.");
    } finally {
      setIsSaving(false);
    }
  };

  const handleDeleteSection = async () => {
    if (!sectionToDelete) return;
    try {
      await api.deleteLabSection(sectionToDelete.id);
      toastSuccess(`Section '${sectionToDelete.name}' deleted.`);
      setSectionToDelete(null);
      await loadData();
    } catch (err: any) {
      toastError(err.message || "Failed to delete section.");
    }
  };

  const filteredSections = sections.filter(
    (s) =>
      s.name.toLowerCase().includes(searchQuery.toLowerCase()) ||
      s.code.toLowerCase().includes(searchQuery.toLowerCase()) ||
      (s.manager_name && s.manager_name.toLowerCase().includes(searchQuery.toLowerCase()))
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
          {/* Action Header */}
          <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
            <div className="relative flex-1 max-w-md">
              <Search className="w-4 h-4 text-slate-400 absolute left-3 top-3" />
              <input
                type="text"
                placeholder="Search sections by name, code or manager..."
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
                Add Testing Section
              </button>
            </div>
          </div>

          {/* Sections Grid */}
          {isLoading ? (
            <div className="py-20 text-center text-sm text-slate-500">
              Loading testing sections...
            </div>
          ) : filteredSections.length === 0 ? (
            <div className="bg-white rounded-xl border border-dashed border-slate-300 p-12 text-center">
              <FolderTree className="w-10 h-10 text-slate-400 mx-auto mb-3" />
              <h3 className="text-base font-semibold text-slate-900">
                No Testing Sections Configured
              </h3>
              <p className="text-sm text-slate-500 max-w-md mx-auto mt-1 mb-4">
                Define the physical or analytical testing sections in your facility (e.g.
                Microbiology, Heavy Metals, Chemical Testing) to scope test assignments.
              </p>
              <button
                onClick={openCreateModal}
                className="inline-flex items-center gap-2 px-4 py-2 text-sm font-medium text-white bg-indigo-600 rounded-lg hover:bg-indigo-700 shadow-sm"
              >
                <Plus className="w-4 h-4" />
                Add First Section
              </button>
            </div>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-5">
              {filteredSections.map((section) => (
                <div
                  key={section.id}
                  className="bg-white rounded-xl border border-slate-200 shadow-sm hover:shadow-md transition-shadow p-5 flex flex-col justify-between"
                >
                  <div>
                    <div className="flex items-start justify-between gap-3">
                      <div>
                        <div className="flex items-center gap-2">
                          <h3 className="text-base font-bold text-slate-900">{section.name}</h3>
                          <span className="font-mono text-xs font-semibold px-2 py-0.5 rounded bg-indigo-50 text-indigo-700">
                            {section.code}
                          </span>
                        </div>
                        <p className="text-xs text-slate-500 mt-1 line-clamp-2">
                          {section.description || "No description specified."}
                        </p>
                      </div>

                      <div className="flex items-center gap-1">
                        <button
                          onClick={() => openEditModal(section)}
                          className="p-1.5 text-slate-400 hover:text-slate-600 rounded-md hover:bg-slate-100 transition-colors"
                          title="Edit Section"
                        >
                          <Edit2 className="w-3.5 h-3.5" />
                        </button>
                        <button
                          onClick={() => setSectionToDelete(section)}
                          className="p-1.5 text-slate-400 hover:text-rose-600 rounded-md hover:bg-slate-100 transition-colors"
                          title="Delete Section"
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      </div>
                    </div>

                    <div className="mt-5 space-y-3 pt-4 border-t border-slate-100">
                      <div>
                        <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-400 block mb-1">
                          Section Manager
                        </span>
                        {section.manager_name ? (
                          <div className="flex items-center justify-between">
                            <span className="text-sm font-medium text-slate-800 flex items-center gap-1.5">
                              <UserCheck className="w-4 h-4 text-emerald-600" />
                              {section.manager_name}
                            </span>
                            <button
                              onClick={() => openAssignManager(section)}
                              className="text-xs text-indigo-600 hover:underline"
                            >
                              Change
                            </button>
                          </div>
                        ) : (
                          <div className="flex items-center justify-between">
                            <span className="text-xs text-slate-400 italic">Unassigned</span>
                            <button
                              onClick={() => openAssignManager(section)}
                              className="text-xs text-indigo-600 hover:underline font-medium"
                            >
                              + Assign Manager
                            </button>
                          </div>
                        )}
                      </div>

                      <div>
                        <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-400 block mb-1">
                          Active Assigned Staff
                        </span>
                        <div className="flex items-center gap-2 text-sm text-slate-700">
                          <Users className="w-4 h-4 text-slate-400" />
                          <span>{section.member_count ?? 0} members assigned</span>
                        </div>
                      </div>
                    </div>
                  </div>

                  <div className="mt-5 pt-3 border-t border-slate-100 flex items-center justify-between text-xs text-slate-400">
                    <span>
                      {section.is_active ? (
                        <span className="text-emerald-600 font-medium">● Active Operational</span>
                      ) : (
                        <span className="text-slate-400 font-medium">● Inactive</span>
                      )}
                    </span>
                    <span>Created {new Date(section.created_at).toLocaleDateString()}</span>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        {/* Modal: Create / Edit Section */}
        {isSectionModalOpen && (
          <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-900/50 backdrop-blur-sm">
            <div className="bg-white rounded-xl shadow-xl border border-slate-200 max-w-lg w-full p-6 space-y-4">
              <div className="flex items-center justify-between border-b border-slate-100 pb-3">
                <h3 className="text-base font-semibold text-slate-900">
                  {editingSection ? "Edit Testing Section" : "Add Testing Section"}
                </h3>
                <button
                  onClick={() => setIsSectionModalOpen(false)}
                  className="text-slate-400 hover:text-slate-600"
                >
                  <X className="w-5 h-5" />
                </button>
              </div>

              <form onSubmit={handleSaveSection} className="space-y-4">
                <div>
                  <label className="block text-sm font-medium text-slate-700 mb-1">
                    Section Name <span className="text-rose-500">*</span>
                  </label>
                  <input
                    type="text"
                    required
                    placeholder="e.g. Microbiology & Pathogens"
                    value={formName}
                    onChange={(e) => setFormName(e.target.value)}
                    className="w-full px-3 py-2 text-sm border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-indigo-500"
                  />
                </div>

                <div>
                  <label className="block text-sm font-medium text-slate-700 mb-1">
                    Section Code <span className="text-rose-500">*</span>
                  </label>
                  <input
                    type="text"
                    required
                    placeholder="e.g. MICRO"
                    value={formCode}
                    onChange={(e) => setFormCode(e.target.value.toUpperCase())}
                    className="w-full px-3 py-2 text-sm border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-indigo-500 uppercase font-mono"
                  />
                </div>

                <div>
                  <label className="block text-sm font-medium text-slate-700 mb-1">
                    Description
                  </label>
                  <textarea
                    rows={2}
                    placeholder="Scope of analytical testing or operational wing..."
                    value={formDescription}
                    onChange={(e) => setFormDescription(e.target.value)}
                    className="w-full px-3 py-2 text-sm border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-indigo-500 resize-none"
                  />
                </div>

                <div>
                  <label className="block text-sm font-medium text-slate-700 mb-1">
                    Section Manager
                  </label>
                  <select
                    value={formManagerId}
                    onChange={(e) => setFormManagerId(e.target.value)}
                    className="w-full px-3 py-2 text-sm border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-indigo-500 bg-white"
                  >
                    <option value="">No Manager Assigned</option>
                    {users.map((u) => (
                      <option key={u.membership_id} value={u.membership_id}>
                        {u.full_name} ({u.email})
                      </option>
                    ))}
                  </select>
                </div>

                <div className="pt-2 flex items-center justify-end gap-3">
                  <button
                    type="button"
                    onClick={() => setIsSectionModalOpen(false)}
                    className="px-4 py-2 text-sm text-slate-700 hover:bg-slate-100 rounded-lg"
                  >
                    Cancel
                  </button>
                  <button
                    type="submit"
                    disabled={isSaving}
                    className="px-4 py-2 text-sm font-medium text-white bg-indigo-600 rounded-lg hover:bg-indigo-700 disabled:opacity-50"
                  >
                    {isSaving ? "Saving..." : editingSection ? "Update Section" : "Create Section"}
                  </button>
                </div>
              </form>
            </div>
          </div>
        )}

        {/* Modal: Quick Assign Manager */}
        {isAssignManagerModalOpen && selectedSectionForManager && (
          <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-900/50 backdrop-blur-sm">
            <div className="bg-white rounded-xl shadow-xl border border-slate-200 max-w-md w-full p-6 space-y-4">
              <div className="flex items-center justify-between border-b border-slate-100 pb-3">
                <h3 className="text-base font-semibold text-slate-900">
                  Assign Manager for {selectedSectionForManager.name}
                </h3>
                <button
                  onClick={() => setIsAssignManagerModalOpen(false)}
                  className="text-slate-400 hover:text-slate-600"
                >
                  <X className="w-5 h-5" />
                </button>
              </div>

              <form onSubmit={handleAssignManager} className="space-y-4">
                <div>
                  <label className="block text-sm font-medium text-slate-700 mb-1">
                    Select Section Manager
                  </label>
                  <select
                    value={newManagerMembershipId}
                    onChange={(e) => setNewManagerMembershipId(e.target.value)}
                    className="w-full px-3 py-2 text-sm border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-indigo-500 bg-white"
                  >
                    <option value="">No Manager (Unassigned)</option>
                    {users.map((u) => (
                      <option key={u.membership_id} value={u.membership_id}>
                        {u.full_name} ({u.email})
                      </option>
                    ))}
                  </select>
                </div>

                <div className="pt-2 flex items-center justify-end gap-3">
                  <button
                    type="button"
                    onClick={() => setIsAssignManagerModalOpen(false)}
                    className="px-4 py-2 text-sm text-slate-700 hover:bg-slate-100 rounded-lg"
                  >
                    Cancel
                  </button>
                  <button
                    type="submit"
                    disabled={isSaving}
                    className="px-4 py-2 text-sm font-medium text-white bg-indigo-600 rounded-lg hover:bg-indigo-700 disabled:opacity-50"
                  >
                    {isSaving ? "Saving..." : "Save Assignment"}
                  </button>
                </div>
              </form>
            </div>
          </div>
        )}

        {/* Delete Confirmation */}
        <ConfirmationDialog
          isOpen={!!sectionToDelete}
          title="Delete Testing Section"
          description={`Are you sure you want to delete section '${sectionToDelete?.name}'? Assigned staff members will have their section association unlinked.`}
          confirmText="Delete Section"
          cancelText="Cancel"
          variant="danger"
          onConfirm={handleDeleteSection}
          onClose={() => setSectionToDelete(null)}
        />
      </DashboardShell>
    </LabGuard>
  );
}
