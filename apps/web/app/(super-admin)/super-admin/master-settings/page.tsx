"use client";

import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import {
  Building2,
  Calendar,
  CheckCircle2,
  CreditCard,
  Edit2,
  Eye,
  EyeOff,
  FlaskConical,
  KeyRound,
  Layers,
  Lock,
  LogOut,
  Mail,
  Plus,
  RefreshCw,
  Save,
  ShieldCheck,
  Sparkles,
  Tag,
  Trash2,
  User,
  Users,
  X,
} from "lucide-react";
import { api } from "@/services/api";
import { useSuperAdminAuth } from "@/modules/auth/SuperAdminAuthProvider";
import { SuperAdminGuard } from "@/modules/auth/SuperAdminGuard";
import { DashboardShell } from "@/components/layout/DashboardShell";
import { superAdminNavItems } from "@/modules/super-admin/navigation";
import { FormInput } from "@/components/ui/FormInput";
import { ConfirmationDialog } from "@/components/ui/ConfirmationDialog";
import { useToast } from "@/components/ui/Toast";
import type {
  MasterCategoryItem,
  MasterDepartmentItem,
  MasterDisciplineItem,
  MasterDurationOptionItem,
  MasterSubscriptionPlanItem,
} from "@lims/shared-types";

type MasterTab =
  | "credentials"
  | "plans"
  | "durations"
  | "categories"
  | "disciplines"
  | "departments"
  | "demo-options";

// Schemas
const profileSchema = z.object({
  fullName: z.string().min(2, "Full name must be at least 2 characters"),
  email: z.string().email("Please provide a valid corporate email address"),
});
type ProfileFormData = z.infer<typeof profileSchema>;

const passwordSchema = z
  .object({
    currentPassword: z.string().min(1, "Current password is required"),
    newPassword: z
      .string()
      .min(8, "Password must be at least 8 characters")
      .regex(/[A-Z]/, "Must include at least 1 uppercase letter")
      .regex(/[a-z]/, "Must include at least 1 lowercase letter")
      .regex(/[0-9]/, "Must include at least 1 number")
      .regex(/[^A-Za-z0-9]/, "Must include at least 1 special character"),
    confirmPassword: z.string().min(1, "Please confirm your new password"),
  })
  .refine((data) => data.newPassword === data.confirmPassword, {
    message: "New passwords do not match",
    path: ["confirmPassword"],
  });
type PasswordFormData = z.infer<typeof passwordSchema>;

export default function MasterSettingsPage() {
  const { admin, logout } = useSuperAdminAuth();
  const { success: toastSuccess, error: toastError } = useToast();

  const [activeTab, setActiveTab] = useState<MasterTab>("credentials");

  // Credential State
  const [isUpdatingProfile, setIsUpdatingProfile] = useState(false);
  const [isUpdatingPassword, setIsUpdatingPassword] = useState(false);
  const [showCurrentPassword, setShowCurrentPassword] = useState(false);
  const [showNewPassword, setShowNewPassword] = useState(false);
  const [showConfirmPassword, setShowConfirmPassword] = useState(false);
  const [isMfaResetDialogOpen, setIsMfaResetDialogOpen] = useState(false);
  const [isRevokeSessionsDialogOpen, setIsRevokeSessionsDialogOpen] = useState(false);

  // Plan Modal / State
  const [isPlanModalOpen, setIsPlanModalOpen] = useState(false);
  const [editingPlan, setEditingPlan] = useState<MasterSubscriptionPlanItem | null>(null);
  const [planForm, setPlanForm] = useState({
    code: "",
    name: "",
    description: "",
    base_price_monthly: 0,
    features: "",
    is_active: true,
  });

  // Duration Modal / State
  const [isDurationModalOpen, setIsDurationModalOpen] = useState(false);
  const [editingDuration, setEditingDuration] = useState<MasterDurationOptionItem | null>(null);
  const [durationForm, setDurationForm] = useState({
    code: "",
    name: "",
    months: 12,
    discount_percentage: 0,
    sort_order: 1,
    is_active: true,
  });

  // Category Modal / State
  const [isCategoryModalOpen, setIsCategoryModalOpen] = useState(false);
  const [editingCategory, setEditingCategory] = useState<MasterCategoryItem | null>(null);
  const [categoryForm, setCategoryForm] = useState({
    code: "",
    name: "",
    description: "",
    is_active: true,
  });

  // Discipline Modal / State
  const [isDisciplineModalOpen, setIsDisciplineModalOpen] = useState(false);
  const [editingDiscipline, setEditingDiscipline] = useState<MasterDisciplineItem | null>(null);
  const [disciplineForm, setDisciplineForm] = useState({
    code: "",
    name: "",
    description: "",
    is_active: true,
  });

  // Department Modal / State
  const [isDepartmentModalOpen, setIsDepartmentModalOpen] = useState(false);
  const [editingDepartment, setEditingDepartment] = useState<MasterDepartmentItem | null>(null);
  const [departmentForm, setDepartmentForm] = useState({
    code: "",
    name: "",
    description: "",
    is_active: true,
  });

  // Demo Options State
  const [demoRoles, setDemoRoles] = useState<string[]>([]);
  const [demoVolumes, setDemoVolumes] = useState<string[]>([]);
  const [newRoleInput, setNewRoleInput] = useState("");
  const [newVolumeInput, setNewVolumeInput] = useState("");
  const [isSavingDemoOptions, setIsSavingDemoOptions] = useState(false);

  // Deletion Target
  const [deleteTarget, setDeleteTarget] = useState<{
    type: "plan" | "duration" | "category" | "discipline" | "department";
    id: string;
    name: string;
  } | null>(null);

  // 1. Query Master Profile
  const {
    data: masterData,
    refetch: refetchMaster,
    isFetching: isMasterFetching,
  } = useQuery({
    queryKey: ["super-admin", "master-settings"],
    queryFn: () => api.getMasterSettings(),
  });

  // 2. Query Subscription Plans
  const {
    data: plansData,
    refetch: refetchPlans,
    isFetching: isPlansFetching,
  } = useQuery({
    queryKey: ["super-admin", "master-plans"],
    queryFn: () => api.getMasterPlans(),
  });

  // 3. Query Commitment Durations
  const {
    data: durationsData,
    refetch: refetchDurations,
    isFetching: isDurationsFetching,
  } = useQuery({
    queryKey: ["super-admin", "master-durations"],
    queryFn: () => api.getMasterDurations(),
  });

  // 4. Query Laboratory Categories
  const {
    data: categoriesData,
    refetch: refetchCategories,
    isFetching: isCategoriesFetching,
  } = useQuery({
    queryKey: ["super-admin", "master-categories"],
    queryFn: () => api.getMasterCategories(),
  });

  // 5. Query Demo Form Options
  const { data: demoOptionsData, refetch: refetchDemoOptions } = useQuery({
    queryKey: ["super-admin", "master-demo-options"],
    queryFn: () => api.getMasterDemoOptions(),
  });

  // 6. Query Testing Disciplines
  const {
    data: disciplinesData = [],
    refetch: refetchDisciplines,
    isFetching: isDisciplinesFetching,
  } = useQuery({
    queryKey: ["super-admin", "master-settings", "disciplines"],
    queryFn: () => api.getDisciplines(),
  });

  // 7. Query Testing Departments
  const {
    data: departmentsData = [],
    refetch: refetchDepartments,
    isFetching: isDepartmentsFetching,
  } = useQuery({
    queryKey: ["super-admin", "master-settings", "departments"],
    queryFn: () => api.getMasterDepartments(),
  });

  useEffect(() => {
    if (demoOptionsData) {
      setDemoRoles(demoOptionsData.roles || []);
      setDemoVolumes(demoOptionsData.volumes || []);
    }
  }, [demoOptionsData]);

  // Profile Form setup
  const {
    register: registerProfile,
    handleSubmit: handleSubmitProfile,
    reset: resetProfile,
    formState: { errors: profileErrors },
  } = useForm<ProfileFormData>({
    resolver: zodResolver(profileSchema),
    defaultValues: { fullName: "", email: "" },
  });

  useEffect(() => {
    if (masterData) {
      resetProfile({
        fullName: masterData.full_name || "",
        email: masterData.email || "",
      });
    }
  }, [masterData, resetProfile]);

  // Password Form setup
  const {
    register: registerPassword,
    handleSubmit: handleSubmitPassword,
    reset: resetPassword,
    watch: watchPassword,
    formState: { errors: passwordErrors },
  } = useForm<PasswordFormData>({
    resolver: zodResolver(passwordSchema),
  });

  const newPasswordValue = watchPassword("newPassword", "");

  // Handlers for Credentials
  const onProfileSubmit = async (data: ProfileFormData) => {
    setIsUpdatingProfile(true);
    try {
      await api.updateMasterCredentials({
        full_name: data.fullName,
        email: data.email,
      });
      toastSuccess("Credentials Updated", "Super Admin name and login email updated.");
      refetchMaster();
    } catch (err: any) {
      toastError("Update Failed", err?.message || "Could not update credentials.");
    } finally {
      setIsUpdatingProfile(false);
    }
  };

  const onPasswordSubmit = async (data: PasswordFormData) => {
    setIsUpdatingPassword(true);
    try {
      await api.updateMasterCredentials({
        current_password: data.currentPassword,
        new_password: data.newPassword,
      });
      toastSuccess("Password Rotated", "Super Admin master password successfully changed.");
      resetPassword();
    } catch (err: any) {
      toastError("Password Change Failed", err?.message || "Failed to update password.");
    } finally {
      setIsUpdatingPassword(false);
    }
  };

  const handleResetMfaConfirm = async () => {
    try {
      await api.updateMasterCredentials({ reset_mfa: true });
      toastSuccess("MFA Reset", "TOTP configuration reset; re-enrollment required on next login.");
      refetchMaster();
    } catch (err: any) {
      toastError("Reset Failed", err?.message || "Could not reset MFA.");
    } finally {
      setIsMfaResetDialogOpen(false);
    }
  };

  const handleRevokeSessionsConfirm = async () => {
    try {
      await api.revokeMasterOtherSessions();
      toastSuccess("Sessions Revoked", "Other active administrator browser sessions invalidated.");
    } catch (err: any) {
      toastError("Revocation Failed", err?.message || "Could not revoke sessions.");
    } finally {
      setIsRevokeSessionsDialogOpen(false);
    }
  };

  // Plan Handlers
  const handleOpenPlanModal = (plan?: MasterSubscriptionPlanItem) => {
    if (plan) {
      setEditingPlan(plan);
      setPlanForm({
        code: plan.code,
        name: plan.name,
        description: plan.description || "",
        base_price_monthly: Number(plan.base_price_monthly),
        features: (plan.features || []).join(", "),
        is_active: plan.is_active,
      });
    } else {
      setEditingPlan(null);
      setPlanForm({
        code: "",
        name: "",
        description: "",
        base_price_monthly: 4999,
        features: "Analyzers, Barcodes, Multi-Branch, QR Reports",
        is_active: true,
      });
    }
    setIsPlanModalOpen(true);
  };

  const handleSavePlan = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      const feats = planForm.features
        .split(",")
        .map((f) => f.trim())
        .filter(Boolean);

      if (editingPlan) {
        await api.updateMasterPlan(editingPlan.id, {
          name: planForm.name,
          description: planForm.description,
          base_price_monthly: planForm.base_price_monthly,
          features: feats,
          is_active: planForm.is_active,
        });
        toastSuccess("Plan Updated", `Subscription plan "${planForm.name}" updated.`);
      } else {
        await api.createMasterPlan({
          code: planForm.code,
          name: planForm.name,
          description: planForm.description,
          base_price_monthly: planForm.base_price_monthly,
          features: feats,
          is_active: planForm.is_active,
        });
        toastSuccess("Plan Created", `New subscription tier "${planForm.name}" created.`);
      }
      setIsPlanModalOpen(false);
      refetchPlans();
    } catch (err: any) {
      toastError("Plan Save Failed", err?.message || "Could not save plan.");
    }
  };

  // Duration Handlers
  const handleOpenDurationModal = (dur?: MasterDurationOptionItem) => {
    if (dur) {
      setEditingDuration(dur);
      setDurationForm({
        code: dur.code,
        name: dur.name,
        months: dur.months ?? 12,
        discount_percentage: Number(dur.discount_percentage),
        sort_order: dur.sort_order,
        is_active: dur.is_active,
      });
    } else {
      setEditingDuration(null);
      setDurationForm({
        code: `MONTH_${(durationsData?.length || 0) + 1}`,
        name: "",
        months: 12,
        discount_percentage: 0,
        sort_order: (durationsData?.length || 0) + 1,
        is_active: true,
      });
    }
    setIsDurationModalOpen(true);
  };

  const handleSaveDuration = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      if (editingDuration) {
        await api.updateMasterDuration(editingDuration.id, {
          name: durationForm.name,
          months: durationForm.months,
          discount_percentage: durationForm.discount_percentage,
          sort_order: durationForm.sort_order,
          is_active: durationForm.is_active,
        });
        toastSuccess("Duration Updated", `Commitment option "${durationForm.name}" updated.`);
      } else {
        await api.createMasterDuration({
          code: durationForm.code,
          name: durationForm.name,
          months: durationForm.months,
          discount_percentage: durationForm.discount_percentage,
          sort_order: durationForm.sort_order,
          is_active: durationForm.is_active,
        });
        toastSuccess("Duration Created", `Commitment duration "${durationForm.name}" created.`);
      }
      setIsDurationModalOpen(false);
      refetchDurations();
    } catch (err: any) {
      toastError("Duration Save Failed", err?.message || "Could not save duration option.");
    }
  };

  // Category Handlers
  const handleOpenCategoryModal = (cat?: MasterCategoryItem) => {
    if (cat) {
      setEditingCategory(cat);
      setCategoryForm({
        code: cat.code,
        name: cat.name,
        description: cat.description || "",
        is_active: cat.is_active,
      });
    } else {
      setEditingCategory(null);
      setCategoryForm({
        code: "",
        name: "",
        description: "",
        is_active: true,
      });
    }
    setIsCategoryModalOpen(true);
  };

  const handleSaveCategory = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      if (editingCategory) {
        await api.updateMasterCategory(editingCategory.id, {
          name: categoryForm.name,
          description: categoryForm.description,
          is_active: categoryForm.is_active,
        });
        toastSuccess("Category Updated", `Diagnostic category "${categoryForm.name}" updated.`);
      } else {
        await api.createMasterCategory({
          code: categoryForm.code,
          name: categoryForm.name,
          description: categoryForm.description,
          is_active: categoryForm.is_active,
        });
        toastSuccess("Category Created", `Laboratory category "${categoryForm.name}" created.`);
      }
      setIsCategoryModalOpen(false);
      refetchCategories();
    } catch (err: any) {
      toastError("Category Save Failed", err?.message || "Could not save category.");
    }
  };

  const handleCleanDuplicates = async () => {
    try {
      const res = await api.cleanDuplicateCategories();
      toastSuccess("Categories Cleaned", res.message);
      refetchCategories();
    } catch (err: any) {
      toastError("Cleanup Failed", err?.message || "Could not clean test categories.");
    }
  };

  // Discipline Handlers
  const handleOpenDisciplineModal = (disc?: MasterDisciplineItem) => {
    if (disc) {
      setEditingDiscipline(disc);
      setDisciplineForm({
        code: disc.code,
        name: disc.name,
        description: disc.description || "",
        is_active: disc.is_active,
      });
    } else {
      setEditingDiscipline(null);
      setDisciplineForm({
        code: "",
        name: "",
        description: "",
        is_active: true,
      });
    }
    setIsDisciplineModalOpen(true);
  };

  const handleSaveDiscipline = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      if (editingDiscipline) {
        await api.updateDiscipline(editingDiscipline.code, {
          name: disciplineForm.name,
          description: disciplineForm.description,
          is_active: disciplineForm.is_active,
        });
        toastSuccess("Discipline Updated", `Discipline "${disciplineForm.name}" updated.`);
      } else {
        await api.createDiscipline({
          code: disciplineForm.code,
          name: disciplineForm.name,
          description: disciplineForm.description,
          is_active: disciplineForm.is_active,
        });
        toastSuccess("Discipline Created", `Testing discipline "${disciplineForm.name}" created.`);
      }
      setIsDisciplineModalOpen(false);
      refetchDisciplines();
    } catch (err: any) {
      toastError("Discipline Save Failed", err?.message || "Could not save discipline.");
    }
  };

  // Department Handlers
  const handleOpenDepartmentModal = (dept?: MasterDepartmentItem) => {
    if (dept) {
      setEditingDepartment(dept);
      setDepartmentForm({
        code: dept.code,
        name: dept.name,
        description: dept.description || "",
        is_active: dept.is_active,
      });
    } else {
      setEditingDepartment(null);
      setDepartmentForm({
        code: "",
        name: "",
        description: "",
        is_active: true,
      });
    }
    setIsDepartmentModalOpen(true);
  };

  const handleSaveDepartment = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      if (editingDepartment) {
        await api.updateMasterDepartment(editingDepartment.code, {
          name: departmentForm.name,
          description: departmentForm.description,
          is_active: departmentForm.is_active,
        });
        toastSuccess("Department Updated", `Department "${departmentForm.name}" updated.`);
      } else {
        await api.createMasterDepartment({
          code: departmentForm.code,
          name: departmentForm.name,
          description: departmentForm.description,
          is_active: departmentForm.is_active,
        });
        toastSuccess("Department Created", `Testing department "${departmentForm.name}" created.`);
      }
      setIsDepartmentModalOpen(false);
      refetchDepartments();
    } catch (err: any) {
      toastError("Department Save Failed", err?.message || "Could not save department.");
    }
  };

  // Generic Delete Handler
  const handleDeleteConfirm = async () => {
    if (!deleteTarget) return;
    try {
      if (deleteTarget.type === "plan") {
        const res = await api.deleteMasterPlan(deleteTarget.id);
        toastSuccess("Plan Removed", res.message);
        refetchPlans();
      } else if (deleteTarget.type === "duration") {
        const res = await api.deleteMasterDuration(deleteTarget.id);
        toastSuccess("Duration Removed", res.message);
        refetchDurations();
      } else if (deleteTarget.type === "category") {
        const res = await api.deleteMasterCategory(deleteTarget.id);
        toastSuccess("Category Removed", res.message);
        refetchCategories();
      } else if (deleteTarget.type === "discipline") {
        await api.deleteDiscipline(deleteTarget.id);
        toastSuccess("Discipline Removed", `Discipline "${deleteTarget.name}" deleted.`);
        refetchDisciplines();
      } else if (deleteTarget.type === "department") {
        await api.deleteMasterDepartment(deleteTarget.id);
        toastSuccess("Department Removed", `Department "${deleteTarget.name}" deleted.`);
        refetchDepartments();
      }
    } catch (err: any) {
      toastError("Deletion Failed", err?.message || "Could not complete operation.");
    } finally {
      setDeleteTarget(null);
    }
  };

  // Demo Options Save Handler
  const handleSaveDemoOptions = async () => {
    setIsSavingDemoOptions(true);
    try {
      await api.updateMasterDemoOptions({
        roles: demoRoles,
        volumes: demoVolumes,
      });
      toastSuccess("Demo Dropdowns Saved", "Homepage Live Demo booking modal options updated.");
      refetchDemoOptions();
    } catch (err: any) {
      toastError("Save Failed", err?.message || "Could not save demo dropdown options.");
    } finally {
      setIsSavingDemoOptions(false);
    }
  };

  // Password Strength Helper
  const calculatePasswordStrength = (pass: string) => {
    if (!pass) return { score: 0, label: "Empty", color: "bg-[#EDF0F3]" };
    let score = 0;
    if (pass.length >= 8) score += 1;
    if (pass.length >= 12) score += 1;
    if (/[A-Z]/.test(pass) && /[a-z]/.test(pass)) score += 1;
    if (/[0-9]/.test(pass)) score += 1;
    if (/[^A-Za-z0-9]/.test(pass)) score += 1;

    if (score <= 2) return { score, label: "Weak", color: "bg-[#EF4444]" };
    if (score <= 4) return { score, label: "Good", color: "bg-[#003EED]" };
    return { score, label: "Strong", color: "bg-[#10B981]" };
  };

  const passwordStrength = calculatePasswordStrength(newPasswordValue);

  return (
    <SuperAdminGuard>
      <DashboardShell
        portalType="super-admin"
        portalTitle="Platform Super Admin"
        navItems={superAdminNavItems}
        userFullName={admin?.fullName}
        userEmail={admin?.email}
        userRole={admin?.role}
        onLogout={logout}
      >
        <div className="space-y-6">
          {/* Header */}
          <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
            <div>
              <div className="flex items-center gap-2">
                <span className="px-2.5 py-0.5 rounded-full text-[11px] font-semibold bg-[#EDF0F3] text-[#003EED] border border-[#EDF0F3]">
                  Platform Master Governance
                </span>
                <span className="px-2.5 py-0.5 rounded-full text-[11px] font-bold bg-[#10B981]/10 text-[#10B981] border border-[#10B981]/20">
                  1 Sole Super Admin
                </span>
              </div>
              <h1 className="text-2xl font-bold tracking-tight text-[#0E0E0F] mt-1">
                Master Settings
              </h1>
              <p className="text-sm text-[#8794A2] mt-0.5">
                Govern Super Admin credentials, SaaS subscription plans, commitment durations,
                diagnostic categories, and live demo dropdown options.
              </p>
            </div>

            <div className="flex items-center gap-2">
              <button
                onClick={() => {
                  refetchMaster();
                  refetchPlans();
                  refetchDurations();
                  refetchCategories();
                  refetchDisciplines();
                  refetchDepartments();
                }}
                className="inline-flex items-center gap-2 px-3.5 py-2 rounded-xl text-xs font-semibold text-[#0E0E0F] bg-white border border-[#EDF0F3] hover:bg-[#EDF0F3] shadow-xs transition-colors"
              >
                <RefreshCw
                  className={`w-3.5 h-3.5 ${
                    isMasterFetching ||
                    isPlansFetching ||
                    isDurationsFetching ||
                    isCategoriesFetching ||
                    isDisciplinesFetching ||
                    isDepartmentsFetching
                      ? "animate-spin text-[#003EED]"
                      : "text-[#8794A2]"
                  }`}
                />
                <span>Refresh Data</span>
              </button>
            </div>
          </div>

          {/* Navigation Tab Bar */}
          <div className="flex items-center gap-2 border-b border-[#EDF0F3] pb-2 overflow-x-auto">
            <button
              onClick={() => setActiveTab("credentials")}
              className={`px-3 py-2 rounded-xl text-xs font-bold flex items-center gap-2 transition ${
                activeTab === "credentials"
                  ? "bg-[#003EED] text-white shadow-xs"
                  : "bg-white text-[#8794A2] hover:text-[#0E0E0F] border border-[#EDF0F3]"
              }`}
            >
              <ShieldCheck className="w-3.5 h-3.5" />
              <span>Admin Credentials</span>
            </button>

            <button
              onClick={() => setActiveTab("plans")}
              className={`px-3 py-2 rounded-xl text-xs font-bold flex items-center gap-2 transition ${
                activeTab === "plans"
                  ? "bg-[#003EED] text-white shadow-xs"
                  : "bg-white text-[#8794A2] hover:text-[#0E0E0F] border border-[#EDF0F3]"
              }`}
            >
              <CreditCard className="w-3.5 h-3.5" />
              <span>Subscription Plans ({plansData?.length || 0})</span>
            </button>

            <button
              onClick={() => setActiveTab("durations")}
              className={`px-3 py-2 rounded-xl text-xs font-bold flex items-center gap-2 transition ${
                activeTab === "durations"
                  ? "bg-[#003EED] text-white shadow-xs"
                  : "bg-white text-[#8794A2] hover:text-[#0E0E0F] border border-[#EDF0F3]"
              }`}
            >
              <Calendar className="w-3.5 h-3.5" />
              <span>Commitment Durations ({durationsData?.length || 0})</span>
            </button>

            <button
              onClick={() => setActiveTab("categories")}
              className={`px-3 py-2 rounded-xl text-xs font-bold flex items-center gap-2 transition ${
                activeTab === "categories"
                  ? "bg-[#003EED] text-white shadow-xs"
                  : "bg-white text-[#8794A2] hover:text-[#0E0E0F] border border-[#EDF0F3]"
              }`}
            >
              <FlaskConical className="w-3.5 h-3.5" />
              <span>Lab Categories ({categoriesData?.length || 0})</span>
            </button>

            <button
              onClick={() => setActiveTab("disciplines")}
              className={`px-3 py-2 rounded-xl text-xs font-bold flex items-center gap-2 transition ${
                activeTab === "disciplines"
                  ? "bg-[#003EED] text-white shadow-xs"
                  : "bg-white text-[#8794A2] hover:text-[#0E0E0F] border border-[#EDF0F3]"
              }`}
            >
              <Layers className="w-3.5 h-3.5" />
              <span>Disciplines ({disciplinesData?.length || 0})</span>
            </button>

            <button
              onClick={() => setActiveTab("departments")}
              className={`px-3 py-2 rounded-xl text-xs font-bold flex items-center gap-2 transition ${
                activeTab === "departments"
                  ? "bg-[#003EED] text-white shadow-xs"
                  : "bg-white text-[#8794A2] hover:text-[#0E0E0F] border border-[#EDF0F3]"
              }`}
            >
              <Building2 className="w-3.5 h-3.5" />
              <span>Departments ({departmentsData?.length || 0})</span>
            </button>

            <button
              onClick={() => setActiveTab("demo-options")}
              className={`px-3 py-2 rounded-xl text-xs font-bold flex items-center gap-2 transition ${
                activeTab === "demo-options"
                  ? "bg-[#003EED] text-white shadow-xs"
                  : "bg-white text-[#8794A2] hover:text-[#0E0E0F] border border-[#EDF0F3]"
              }`}
            >
              <Users className="w-3.5 h-3.5" />
              <span>Demo Form Dropdowns</span>
            </button>
          </div>

          {/* TAB 1: ADMIN CREDENTIALS */}
          {activeTab === "credentials" && (
            <div className="space-y-6">
              <div className="rounded-xl border border-[#003EED]/20 bg-[#003EED]/5 p-4 flex items-start gap-3">
                <ShieldCheck className="w-5 h-5 text-[#003EED] shrink-0 mt-0.5" />
                <div className="space-y-1 text-xs text-[#0E0E0F]">
                  <div className="font-bold text-[#003EED]">Platform Master Security Policy</div>
                  <p className="text-[#8794A2] leading-relaxed">
                    Imperium LIMS strictly enforces a{" "}
                    <strong>single Platform Super Administrator</strong> model for maximum
                    governance isolation. Multiple administrator accounts and invitations are
                    permanently restricted.
                  </p>
                </div>
              </div>

              <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
                {/* Profile Card */}
                <div className="rounded-2xl border border-[#EDF0F3] bg-white p-6 shadow-sm space-y-5">
                  <div className="flex items-center justify-between pb-3 border-b border-[#EDF0F3]">
                    <div className="flex items-center gap-2.5">
                      <div className="w-8 h-8 rounded-xl bg-[#003EED]/10 text-[#003EED] flex items-center justify-center">
                        <User className="w-4 h-4" />
                      </div>
                      <div>
                        <h2 className="text-sm font-bold text-[#0E0E0F]">Super Admin Profile</h2>
                        <p className="text-2xs text-[#8794A2]">
                          Change your identity and login email
                        </p>
                      </div>
                    </div>
                    <span className="px-2 py-0.5 rounded-full text-2xs font-bold bg-[#10B981]/10 text-[#10B981] border border-[#10B981]/30">
                      ACTIVE
                    </span>
                  </div>

                  <form onSubmit={handleSubmitProfile(onProfileSubmit)} className="space-y-4">
                    <FormInput
                      label="Administrator Full Name"
                      placeholder="e.g. Rajeev Chouhan"
                      leftIcon={<User className="w-4 h-4" />}
                      error={profileErrors.fullName?.message}
                      {...registerProfile("fullName")}
                    />

                    <FormInput
                      label="Corporate Login Email"
                      type="email"
                      placeholder="e.g. crajeev351@gmail.com"
                      leftIcon={<Mail className="w-4 h-4" />}
                      error={profileErrors.email?.message}
                      {...registerProfile("email")}
                    />

                    <div className="space-y-1">
                      <label className="block text-xs font-semibold text-[#0E0E0F]">
                        Assigned Role
                      </label>
                      <div className="px-3.5 py-2.5 rounded-xl border border-[#EDF0F3] bg-[#EDF0F3]/40 text-xs font-mono text-[#0E0E0F] flex items-center justify-between">
                        <span>SUPER_ADMIN (Primary System Authority)</span>
                        <span className="text-2xs text-[#8794A2] font-semibold">Fixed</span>
                      </div>
                    </div>

                    <div className="pt-2">
                      <button
                        type="submit"
                        disabled={isUpdatingProfile}
                        className="inline-flex items-center justify-center gap-2 px-5 py-2.5 rounded-xl text-xs font-semibold text-white bg-[#003EED] hover:bg-[#0033C7] shadow-xs transition disabled:opacity-50"
                      >
                        <Save className="w-3.5 h-3.5" />
                        <span>
                          {isUpdatingProfile ? "Saving Profile..." : "Update Super Admin Details"}
                        </span>
                      </button>
                    </div>
                  </form>
                </div>

                {/* Password Rotation Card */}
                <div className="rounded-2xl border border-[#EDF0F3] bg-white p-6 shadow-sm space-y-5">
                  <div className="flex items-center justify-between pb-3 border-b border-[#EDF0F3]">
                    <div className="flex items-center gap-2.5">
                      <div className="w-8 h-8 rounded-xl bg-[#003EED]/10 text-[#003EED] flex items-center justify-center">
                        <KeyRound className="w-4 h-4" />
                      </div>
                      <div>
                        <h2 className="text-sm font-bold text-[#0E0E0F]">Change Password</h2>
                        <p className="text-2xs text-[#8794A2]">
                          Rotate your Super Admin master password
                        </p>
                      </div>
                    </div>
                    <span className="px-2 py-0.5 rounded-full text-2xs font-bold bg-[#EDF0F3] text-[#003EED] border border-[#EDF0F3]">
                      Argon2id Hash
                    </span>
                  </div>

                  <form onSubmit={handleSubmitPassword(onPasswordSubmit)} className="space-y-4">
                    <div className="relative">
                      <FormInput
                        label="Current Password"
                        type={showCurrentPassword ? "text" : "password"}
                        placeholder="Enter current password"
                        leftIcon={<Lock className="w-4 h-4" />}
                        error={passwordErrors.currentPassword?.message}
                        {...registerPassword("currentPassword")}
                      />
                      <button
                        type="button"
                        onClick={() => setShowCurrentPassword(!showCurrentPassword)}
                        className="absolute right-3 top-7 text-[#8794A2] hover:text-[#0E0E0F]"
                      >
                        {showCurrentPassword ? (
                          <EyeOff className="w-4 h-4" />
                        ) : (
                          <Eye className="w-4 h-4" />
                        )}
                      </button>
                    </div>

                    <div className="relative">
                      <FormInput
                        label="New Password"
                        type={showNewPassword ? "text" : "password"}
                        placeholder="Enter new strong password"
                        leftIcon={<Lock className="w-4 h-4" />}
                        error={passwordErrors.newPassword?.message}
                        {...registerPassword("newPassword")}
                      />
                      <button
                        type="button"
                        onClick={() => setShowNewPassword(!showNewPassword)}
                        className="absolute right-3 top-7 text-[#8794A2] hover:text-[#0E0E0F]"
                      >
                        {showNewPassword ? (
                          <EyeOff className="w-4 h-4" />
                        ) : (
                          <Eye className="w-4 h-4" />
                        )}
                      </button>
                    </div>

                    {newPasswordValue && (
                      <div className="space-y-1">
                        <div className="flex justify-between text-2xs font-semibold">
                          <span className="text-[#8794A2]">Password Strength:</span>
                          <span className="text-[#0E0E0F]">{passwordStrength.label}</span>
                        </div>
                        <div className="h-1.5 w-full bg-[#EDF0F3] rounded-full overflow-hidden">
                          <div
                            className={`h-full transition-all duration-300 ${passwordStrength.color}`}
                            style={{ width: `${(passwordStrength.score / 5) * 100}%` }}
                          />
                        </div>
                      </div>
                    )}

                    <div className="relative">
                      <FormInput
                        label="Confirm New Password"
                        type={showConfirmPassword ? "text" : "password"}
                        placeholder="Re-enter new password"
                        leftIcon={<Lock className="w-4 h-4" />}
                        error={passwordErrors.confirmPassword?.message}
                        {...registerPassword("confirmPassword")}
                      />
                      <button
                        type="button"
                        onClick={() => setShowConfirmPassword(!showConfirmPassword)}
                        className="absolute right-3 top-7 text-[#8794A2] hover:text-[#0E0E0F]"
                      >
                        {showConfirmPassword ? (
                          <EyeOff className="w-4 h-4" />
                        ) : (
                          <Eye className="w-4 h-4" />
                        )}
                      </button>
                    </div>

                    <div className="pt-2">
                      <button
                        type="submit"
                        disabled={isUpdatingPassword}
                        className="inline-flex items-center justify-center gap-2 px-5 py-2.5 rounded-xl text-xs font-semibold text-white bg-[#003EED] hover:bg-[#0033C7] shadow-xs transition disabled:opacity-50"
                      >
                        <KeyRound className="w-3.5 h-3.5" />
                        <span>
                          {isUpdatingPassword ? "Updating Password..." : "Save New Password"}
                        </span>
                      </button>
                    </div>
                  </form>
                </div>

                {/* MFA Card */}
                <div className="rounded-2xl border border-[#EDF0F3] bg-white p-6 shadow-sm space-y-4">
                  <div className="flex items-center justify-between pb-3 border-b border-[#EDF0F3]">
                    <div className="flex items-center gap-2.5">
                      <div className="w-8 h-8 rounded-xl bg-[#10B981]/10 text-[#10B981] flex items-center justify-center">
                        <ShieldCheck className="w-4 h-4" />
                      </div>
                      <div>
                        <h2 className="text-sm font-bold text-[#0E0E0F]">
                          Two-Factor Authentication
                        </h2>
                        <p className="text-2xs text-[#8794A2]">
                          RFC 6238 TOTP Authenticator Security
                        </p>
                      </div>
                    </div>
                    <span className="px-2 py-0.5 rounded-full text-2xs font-bold bg-[#10B981]/10 text-[#10B981] border border-[#10B981]/30">
                      ENROLLED
                    </span>
                  </div>

                  <div className="space-y-3 text-xs text-[#0E0E0F]">
                    <div className="p-3.5 rounded-xl border border-[#EDF0F3] bg-[#EDF0F3]/30 space-y-1.5">
                      <div className="font-semibold text-xs flex items-center gap-1.5 text-[#0E0E0F]">
                        <CheckCircle2 className="w-3.5 h-3.5 text-[#10B981]" />
                        MFA Protection Active
                      </div>
                      <p className="text-2xs text-[#8794A2] leading-relaxed">
                        Every Super Admin login step is bound to a 6-digit TOTP challenge. TOTP
                        secrets are encrypted at rest with AES-256-GCM.
                      </p>
                    </div>

                    <button
                      type="button"
                      onClick={() => setIsMfaResetDialogOpen(true)}
                      className="inline-flex items-center gap-2 px-4 py-2 rounded-xl text-xs font-semibold text-[#0E0E0F] bg-white border border-[#EDF0F3] hover:border-[#EF4444] hover:text-[#EF4444] transition shadow-2xs"
                    >
                      <RefreshCw className="w-3.5 h-3.5 text-[#8794A2]" />
                      <span>Reset &amp; Re-enroll TOTP Authenticator</span>
                    </button>
                  </div>
                </div>

                {/* Session Card */}
                <div className="rounded-2xl border border-[#EDF0F3] bg-white p-6 shadow-sm space-y-4">
                  <div className="flex items-center justify-between pb-3 border-b border-[#EDF0F3]">
                    <div className="flex items-center gap-2.5">
                      <div className="w-8 h-8 rounded-xl bg-[#EDF0F3] text-[#0E0E0F] flex items-center justify-center">
                        <LogOut className="w-4 h-4" />
                      </div>
                      <div>
                        <h2 className="text-sm font-bold text-[#0E0E0F]">
                          Active Session Governance
                        </h2>
                        <p className="text-2xs text-[#8794A2]">
                          Manage active browser tokens and sessions
                        </p>
                      </div>
                    </div>
                    <span className="px-2 py-0.5 rounded-full text-2xs font-bold bg-[#EDF0F3] text-[#0E0E0F] border border-[#EDF0F3]">
                      Session Guard
                    </span>
                  </div>

                  <div className="space-y-3 text-xs text-[#0E0E0F]">
                    <div className="p-3.5 rounded-xl border border-[#EDF0F3] bg-[#EDF0F3]/30 space-y-1.5 font-mono text-2xs">
                      <div>
                        Account Created:{" "}
                        <strong className="text-[#0E0E0F]">
                          {masterData?.created_at
                            ? new Date(masterData.created_at).toLocaleDateString("en-IN", {
                                day: "2-digit",
                                month: "short",
                                year: "numeric",
                              })
                            : "Initial Setup"}
                        </strong>
                      </div>
                      <div>
                        Last Login:{" "}
                        <strong className="text-[#0E0E0F]">
                          {masterData?.last_login_at
                            ? new Date(masterData.last_login_at).toLocaleString("en-IN")
                            : "Current Active Session"}
                        </strong>
                      </div>
                    </div>

                    <button
                      type="button"
                      onClick={() => setIsRevokeSessionsDialogOpen(true)}
                      className="inline-flex items-center gap-2 px-4 py-2 rounded-xl text-xs font-semibold text-[#EF4444] bg-[#EF4444]/10 hover:bg-[#EF4444]/20 border border-[#EF4444]/30 transition shadow-2xs"
                    >
                      <LogOut className="w-3.5 h-3.5 text-[#EF4444]" />
                      <span>Revoke All Other Active Sessions</span>
                    </button>
                  </div>
                </div>
              </div>
            </div>
          )}

          {/* TAB 2: SUBSCRIPTION PLANS */}
          {activeTab === "plans" && (
            <div className="space-y-4">
              <div className="flex items-center justify-between">
                <div>
                  <h2 className="text-base font-bold text-[#0E0E0F]">SaaS Subscription Plans</h2>
                  <p className="text-xs text-[#8794A2]">
                    These plans populate the <strong>&quot;Subscription Plan&quot;</strong> dropdown
                    on the laboratory onboarding form.
                  </p>
                </div>
                <button
                  onClick={() => handleOpenPlanModal()}
                  className="inline-flex items-center gap-2 px-4 py-2 rounded-xl text-xs font-bold text-white bg-[#003EED] hover:bg-[#0033C7] shadow-xs transition"
                >
                  <Plus className="w-3.5 h-3.5" />
                  <span>Add New Plan</span>
                </button>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
                {(plansData || []).map((plan) => (
                  <div
                    key={plan.id}
                    className={`rounded-2xl border p-5 bg-white space-y-3 transition shadow-xs ${
                      plan.is_active
                        ? "border-[#EDF0F3]"
                        : "border-[#EF4444]/30 bg-[#EF4444]/5 opacity-70"
                    }`}
                  >
                    <div className="flex items-center justify-between">
                      <span className="font-mono text-2xs px-2 py-0.5 rounded-md bg-[#EDF0F3] text-[#003EED] font-bold">
                        {plan.code}
                      </span>
                      <span
                        className={`text-2xs font-bold px-2 py-0.5 rounded-full ${
                          plan.is_active
                            ? "bg-[#10B981]/10 text-[#10B981] border border-[#10B981]/30"
                            : "bg-[#EF4444]/10 text-[#EF4444] border border-[#EF4444]/30"
                        }`}
                      >
                        {plan.is_active ? "ACTIVE" : "INACTIVE"}
                      </span>
                    </div>

                    <div>
                      <h3 className="text-base font-bold text-[#0E0E0F]">{plan.name}</h3>
                      <p className="text-xs text-[#8794A2] line-clamp-2 mt-0.5">
                        {plan.description || "Enterprise diagnostic platform tier."}
                      </p>
                    </div>

                    <div className="pt-2 border-t border-[#EDF0F3]">
                      <div className="text-xl font-black text-[#003EED]">
                        ₹{Number(plan.base_price_monthly).toLocaleString("en-IN")}
                        <span className="text-xs font-normal text-[#8794A2]"> / month</span>
                      </div>
                    </div>

                    {plan.features?.length > 0 && (
                      <div className="flex flex-wrap gap-1 pt-1">
                        {plan.features.slice(0, 3).map((f) => (
                          <span
                            key={f}
                            className="text-[10px] font-semibold px-2 py-0.5 rounded-md bg-[#EDF0F3] text-[#0E0E0F]"
                          >
                            {f}
                          </span>
                        ))}
                        {plan.features.length > 3 && (
                          <span className="text-[10px] font-semibold px-1 text-[#8794A2]">
                            +{plan.features.length - 3} more
                          </span>
                        )}
                      </div>
                    )}

                    <div className="pt-3 border-t border-[#EDF0F3] flex items-center justify-end gap-2">
                      <button
                        onClick={() => handleOpenPlanModal(plan)}
                        className="p-1.5 rounded-lg text-[#8794A2] hover:text-[#003EED] hover:bg-[#EDF0F3] transition"
                        title="Edit Plan"
                      >
                        <Edit2 className="w-3.5 h-3.5" />
                      </button>
                      <button
                        onClick={() =>
                          setDeleteTarget({ type: "plan", id: plan.id, name: plan.name })
                        }
                        className="p-1.5 rounded-lg text-[#8794A2] hover:text-[#EF4444] hover:bg-[#EF4444]/10 transition"
                        title="Delete / Deactivate Plan"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* TAB 3: COMMITMENT DURATIONS */}
          {activeTab === "durations" && (
            <div className="space-y-4">
              <div className="flex items-center justify-between">
                <div>
                  <h2 className="text-base font-bold text-[#0E0E0F]">
                    Commitment Duration Options
                  </h2>
                  <p className="text-xs text-[#8794A2]">
                    These options populate the <strong>&quot;Commitment Duration&quot;</strong>{" "}
                    dropdown on the laboratory onboarding form.
                  </p>
                </div>
                <button
                  onClick={() => handleOpenDurationModal()}
                  className="inline-flex items-center gap-2 px-4 py-2 rounded-xl text-xs font-bold text-white bg-[#003EED] hover:bg-[#0033C7] shadow-xs transition"
                >
                  <Plus className="w-3.5 h-3.5" />
                  <span>Add Duration Option</span>
                </button>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
                {(durationsData || []).map((dur) => (
                  <div
                    key={dur.id}
                    className="rounded-2xl border border-[#EDF0F3] p-5 bg-white space-y-3 shadow-xs"
                  >
                    <div className="flex items-center justify-between">
                      <span className="font-mono text-2xs px-2 py-0.5 rounded-md bg-[#EDF0F3] text-[#003EED] font-bold">
                        {dur.code}
                      </span>
                      <span
                        className={`text-2xs font-bold px-2 py-0.5 rounded-full ${
                          dur.is_active
                            ? "bg-[#10B981]/10 text-[#10B981] border border-[#10B981]/30"
                            : "bg-[#EF4444]/10 text-[#EF4444] border border-[#EF4444]/30"
                        }`}
                      >
                        {dur.is_active ? "ACTIVE" : "INACTIVE"}
                      </span>
                    </div>

                    <div>
                      <h3 className="text-sm font-bold text-[#0E0E0F]">{dur.name}</h3>
                      <p className="text-xs text-[#8794A2] mt-0.5">
                        {dur.months ? `${dur.months} Months Period` : "Custom Duration"}
                      </p>
                    </div>

                    <div className="pt-2 border-t border-[#EDF0F3] flex items-center justify-between text-xs">
                      <span className="text-[#8794A2]">Discount:</span>
                      <span className="font-bold text-[#10B981]">
                        {Number(dur.discount_percentage) > 0
                          ? `${dur.discount_percentage}% OFF`
                          : "Standard Rate"}
                      </span>
                    </div>

                    <div className="pt-2 border-t border-[#EDF0F3] flex items-center justify-between text-2xs text-[#8794A2]">
                      <span>Sort Order: #{dur.sort_order}</span>
                      <div className="flex items-center gap-1">
                        <button
                          onClick={() => handleOpenDurationModal(dur)}
                          className="p-1.5 rounded-lg text-[#8794A2] hover:text-[#003EED] hover:bg-[#EDF0F3] transition"
                          title="Edit Duration"
                        >
                          <Edit2 className="w-3.5 h-3.5" />
                        </button>
                        <button
                          onClick={() =>
                            setDeleteTarget({ type: "duration", id: dur.id, name: dur.name })
                          }
                          className="p-1.5 rounded-lg text-[#8794A2] hover:text-[#EF4444] hover:bg-[#EF4444]/10 transition"
                          title="Delete / Deactivate"
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* TAB 4: LABORATORY CATEGORIES */}
          {activeTab === "categories" && (
            <div className="space-y-4">
              <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
                <div>
                  <h2 className="text-base font-bold text-[#0E0E0F]">Laboratory Categories</h2>
                  <p className="text-xs text-[#8794A2]">
                    These categories populate the <strong>&quot;Laboratory Category&quot;</strong>{" "}
                    dropdown on the new laboratory onboarding form.
                  </p>
                </div>
                <div className="flex items-center gap-2">
                  <button
                    onClick={handleCleanDuplicates}
                    className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl text-xs font-semibold text-[#0E0E0F] bg-white border border-[#EDF0F3] hover:border-[#003EED] hover:text-[#003EED] transition"
                    title="Purge random test dummy categories"
                  >
                    <Sparkles className="w-3.5 h-3.5 text-[#003EED]" />
                    <span>Clean Up Test Duplicates</span>
                  </button>
                  <button
                    onClick={() => handleOpenCategoryModal()}
                    className="inline-flex items-center gap-2 px-4 py-2 rounded-xl text-xs font-bold text-white bg-[#003EED] hover:bg-[#0033C7] shadow-xs transition"
                  >
                    <Plus className="w-3.5 h-3.5" />
                    <span>Add Category</span>
                  </button>
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
                {(categoriesData || []).map((cat) => (
                  <div
                    key={cat.id}
                    className="rounded-2xl border border-[#EDF0F3] p-4 bg-white space-y-2.5 shadow-xs"
                  >
                    <div className="flex items-center justify-between">
                      <span className="font-mono text-2xs px-2 py-0.5 rounded-md bg-[#EDF0F3] text-[#003EED] font-bold">
                        {cat.code}
                      </span>
                      <span
                        className={`text-2xs font-bold px-2 py-0.5 rounded-full ${
                          cat.is_active
                            ? "bg-[#10B981]/10 text-[#10B981] border border-[#10B981]/30"
                            : "bg-[#EF4444]/10 text-[#EF4444] border border-[#EF4444]/30"
                        }`}
                      >
                        {cat.is_active ? "ACTIVE" : "INACTIVE"}
                      </span>
                    </div>

                    <div>
                      <h3 className="text-sm font-bold text-[#0E0E0F]">{cat.name}</h3>
                      <p className="text-2xs text-[#8794A2] line-clamp-2 mt-0.5">
                        {cat.description || "Standard clinical and diagnostic testing category."}
                      </p>
                    </div>

                    <div className="pt-2 border-t border-[#EDF0F3] flex items-center justify-end gap-1">
                      <button
                        onClick={() => handleOpenCategoryModal(cat)}
                        className="p-1.5 rounded-lg text-[#8794A2] hover:text-[#003EED] hover:bg-[#EDF0F3] transition"
                        title="Edit Category"
                      >
                        <Edit2 className="w-3.5 h-3.5" />
                      </button>
                      <button
                        onClick={() =>
                          setDeleteTarget({ type: "category", id: cat.id, name: cat.name })
                        }
                        className="p-1.5 rounded-lg text-[#8794A2] hover:text-[#EF4444] hover:bg-[#EF4444]/10 transition"
                        title="Delete / Deactivate"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* TAB 6: TESTING DISCIPLINES */}
          {activeTab === "disciplines" && (
            <div className="space-y-4">
              <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
                <div>
                  <h2 className="text-base font-bold text-[#0E0E0F]">
                    Testing Disciplines Governance
                  </h2>
                  <p className="text-xs text-[#8794A2]">
                    High-level engineering disciplines governing test blueprints, pricing, and
                    master catalogs across the platform.
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => handleOpenDisciplineModal()}
                  className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl text-xs font-bold text-white bg-[#003EED] hover:bg-[#0033C7] shadow-xs transition"
                >
                  <Plus className="w-3.5 h-3.5" />
                  <span>Add Discipline</span>
                </button>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
                {disciplinesData.map((d) => (
                  <div
                    key={d.code}
                    className="rounded-2xl border border-[#EDF0F3] bg-white p-5 shadow-xs flex flex-col justify-between space-y-3"
                  >
                    <div className="space-y-1.5">
                      <div className="flex items-center justify-between">
                        <span className="font-mono text-2xs font-bold px-2 py-0.5 rounded bg-[#EDF0F3] text-[#003EED] border border-[#EDF0F3]">
                          {d.code}
                        </span>
                        <span
                          className={`text-2xs font-bold px-2 py-0.5 rounded ${
                            d.is_active
                              ? "bg-[#10B981]/10 text-[#10B981]"
                              : "bg-[#8794A2]/10 text-[#8794A2]"
                          }`}
                        >
                          {d.is_active ? "Active" : "Inactive"}
                        </span>
                      </div>
                      <h3 className="text-sm font-bold text-[#0E0E0F]">{d.name}</h3>
                      {d.description && (
                        <p className="text-xs text-[#8794A2] line-clamp-2 leading-relaxed">
                          {d.description}
                        </p>
                      )}
                    </div>

                    <div className="flex items-center justify-end gap-2 pt-2 border-t border-[#EDF0F3]">
                      <button
                        type="button"
                        onClick={() => handleOpenDisciplineModal(d)}
                        className="p-1.5 rounded-lg text-[#8794A2] hover:text-[#003EED] hover:bg-[#EDF0F3] transition"
                        title="Edit Discipline"
                      >
                        <Edit2 className="w-3.5 h-3.5" />
                      </button>
                      <button
                        type="button"
                        onClick={() =>
                          setDeleteTarget({
                            type: "discipline",
                            id: d.code,
                            name: d.name,
                          })
                        }
                        className="p-1.5 rounded-lg text-[#8794A2] hover:text-[#EF4444] hover:bg-[#EF4444]/10 transition"
                        title="Delete Discipline"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* TAB 7: MASTER TESTING DEPARTMENTS / SECTIONS */}
          {activeTab === "departments" && (
            <div className="space-y-4">
              <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
                <div>
                  <h2 className="text-base font-bold text-[#0E0E0F]">
                    Testing Departments &amp; Sections Governance
                  </h2>
                  <p className="text-xs text-[#8794A2]">
                    Platform-wide master testing departments and divisions. Configures default lab
                    testing sections and master test assignments.
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => handleOpenDepartmentModal()}
                  className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl text-xs font-bold text-white bg-[#003EED] hover:bg-[#0033C7] shadow-xs transition"
                >
                  <Plus className="w-3.5 h-3.5" />
                  <span>Add Department</span>
                </button>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
                {departmentsData.map((dept) => (
                  <div
                    key={dept.code}
                    className="rounded-2xl border border-[#EDF0F3] bg-white p-5 shadow-xs flex flex-col justify-between space-y-3"
                  >
                    <div className="space-y-1.5">
                      <div className="flex items-center justify-between">
                        <span className="font-mono text-2xs font-bold px-2 py-0.5 rounded bg-[#EDF0F3] text-[#003EED] border border-[#EDF0F3]">
                          {dept.code}
                        </span>
                        <span
                          className={`text-2xs font-bold px-2 py-0.5 rounded ${
                            dept.is_active
                              ? "bg-[#10B981]/10 text-[#10B981]"
                              : "bg-[#8794A2]/10 text-[#8794A2]"
                          }`}
                        >
                          {dept.is_active ? "Active" : "Inactive"}
                        </span>
                      </div>
                      <h3 className="text-sm font-bold text-[#0E0E0F]">{dept.name}</h3>
                      {dept.description && (
                        <p className="text-xs text-[#8794A2] line-clamp-2 leading-relaxed">
                          {dept.description}
                        </p>
                      )}
                    </div>

                    <div className="flex items-center justify-end gap-2 pt-2 border-t border-[#EDF0F3]">
                      <button
                        type="button"
                        onClick={() => handleOpenDepartmentModal(dept)}
                        className="p-1.5 rounded-lg text-[#8794A2] hover:text-[#003EED] hover:bg-[#EDF0F3] transition"
                        title="Edit Department"
                      >
                        <Edit2 className="w-3.5 h-3.5" />
                      </button>
                      <button
                        type="button"
                        onClick={() =>
                          setDeleteTarget({
                            type: "department",
                            id: dept.code,
                            name: dept.name,
                          })
                        }
                        className="p-1.5 rounded-lg text-[#8794A2] hover:text-[#EF4444] hover:bg-[#EF4444]/10 transition"
                        title="Delete Department"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* TAB 5: DEMO FORM DROPDOWNS */}
          {activeTab === "demo-options" && (
            <div className="space-y-6">
              <div className="flex items-center justify-between">
                <div>
                  <h2 className="text-base font-bold text-[#0E0E0F]">
                    Live Demo Walkthrough Dropdowns
                  </h2>
                  <p className="text-xs text-[#8794A2]">
                    These options populate the <strong>&quot;Your Role / Designation&quot;</strong>{" "}
                    and <strong>&quot;Estimated Daily Test Volume&quot;</strong> dropdowns on the
                    homepage demo modal.
                  </p>
                </div>
                <button
                  onClick={handleSaveDemoOptions}
                  disabled={isSavingDemoOptions}
                  className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl text-xs font-bold text-white bg-[#003EED] hover:bg-[#0033C7] shadow-xs transition disabled:opacity-50"
                >
                  <Save className="w-3.5 h-3.5" />
                  <span>{isSavingDemoOptions ? "Saving..." : "Save Dropdown Changes"}</span>
                </button>
              </div>

              <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
                {/* Column 1: Roles & Designations */}
                <div className="rounded-2xl border border-[#EDF0F3] bg-white p-6 shadow-sm space-y-4">
                  <div className="flex items-center justify-between pb-3 border-b border-[#EDF0F3]">
                    <div className="flex items-center gap-2">
                      <User className="w-4 h-4 text-[#003EED]" />
                      <h3 className="text-sm font-bold text-[#0E0E0F]">Roles &amp; Designations</h3>
                    </div>
                    <span className="text-2xs font-semibold text-[#8794A2]">
                      {demoRoles.length} Options
                    </span>
                  </div>

                  {/* Add Input */}
                  <div className="flex gap-2">
                    <input
                      type="text"
                      placeholder="e.g. Chief Medical Officer"
                      value={newRoleInput}
                      onChange={(e) => setNewRoleInput(e.target.value)}
                      onKeyDown={(e) => {
                        if (e.key === "Enter" && newRoleInput.trim()) {
                          e.preventDefault();
                          setDemoRoles([...demoRoles, newRoleInput.trim()]);
                          setNewRoleInput("");
                        }
                      }}
                      className="flex-1 px-3 py-1.5 rounded-xl border border-[#EDF0F3] text-xs text-[#0E0E0F] focus:outline-none focus:border-[#003EED]"
                    />
                    <button
                      type="button"
                      onClick={() => {
                        if (newRoleInput.trim()) {
                          setDemoRoles([...demoRoles, newRoleInput.trim()]);
                          setNewRoleInput("");
                        }
                      }}
                      className="px-3 py-1.5 rounded-xl text-xs font-bold text-white bg-[#003EED] hover:bg-[#0033C7] transition"
                    >
                      Add
                    </button>
                  </div>

                  {/* List */}
                  <div className="space-y-1.5 max-h-80 overflow-y-auto pr-1">
                    {demoRoles.map((role, idx) => (
                      <div
                        key={idx}
                        className="flex items-center justify-between p-2.5 rounded-xl border border-[#EDF0F3] bg-[#EDF0F3]/30 text-xs text-[#0E0E0F]"
                      >
                        <span className="font-medium">{role}</span>
                        <button
                          type="button"
                          onClick={() => setDemoRoles(demoRoles.filter((_, i) => i !== idx))}
                          className="p-1 rounded-lg text-[#8794A2] hover:text-[#EF4444] transition"
                        >
                          <X className="w-3.5 h-3.5" />
                        </button>
                      </div>
                    ))}
                  </div>
                </div>

                {/* Column 2: Test Workload Volumes */}
                <div className="rounded-2xl border border-[#EDF0F3] bg-white p-6 shadow-sm space-y-4">
                  <div className="flex items-center justify-between pb-3 border-b border-[#EDF0F3]">
                    <div className="flex items-center gap-2">
                      <Tag className="w-4 h-4 text-[#003EED]" />
                      <h3 className="text-sm font-bold text-[#0E0E0F]">
                        Estimated Daily Test Volumes
                      </h3>
                    </div>
                    <span className="text-2xs font-semibold text-[#8794A2]">
                      {demoVolumes.length} Options
                    </span>
                  </div>

                  {/* Add Input */}
                  <div className="flex gap-2">
                    <input
                      type="text"
                      placeholder="e.g. 5,000+ tests / day (National Reference Lab)"
                      value={newVolumeInput}
                      onChange={(e) => setNewVolumeInput(e.target.value)}
                      onKeyDown={(e) => {
                        if (e.key === "Enter" && newVolumeInput.trim()) {
                          e.preventDefault();
                          setDemoVolumes([...demoVolumes, newVolumeInput.trim()]);
                          setNewVolumeInput("");
                        }
                      }}
                      className="flex-1 px-3 py-1.5 rounded-xl border border-[#EDF0F3] text-xs text-[#0E0E0F] focus:outline-none focus:border-[#003EED]"
                    />
                    <button
                      type="button"
                      onClick={() => {
                        if (newVolumeInput.trim()) {
                          setDemoVolumes([...demoVolumes, newVolumeInput.trim()]);
                          setNewVolumeInput("");
                        }
                      }}
                      className="px-3 py-1.5 rounded-xl text-xs font-bold text-white bg-[#003EED] hover:bg-[#0033C7] transition"
                    >
                      Add
                    </button>
                  </div>

                  {/* List */}
                  <div className="space-y-1.5 max-h-80 overflow-y-auto pr-1">
                    {demoVolumes.map((vol, idx) => (
                      <div
                        key={idx}
                        className="flex items-center justify-between p-2.5 rounded-xl border border-[#EDF0F3] bg-[#EDF0F3]/30 text-xs text-[#0E0E0F]"
                      >
                        <span className="font-medium">{vol}</span>
                        <button
                          type="button"
                          onClick={() => setDemoVolumes(demoVolumes.filter((_, i) => i !== idx))}
                          className="p-1 rounded-lg text-[#8794A2] hover:text-[#EF4444] transition"
                        >
                          <X className="w-3.5 h-3.5" />
                        </button>
                      </div>
                    ))}
                  </div>
                </div>
              </div>
            </div>
          )}
        </div>

        {/* MODAL: Plan Add/Edit */}
        {isPlanModalOpen && (
          <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/40 backdrop-blur-xs">
            <div className="w-full max-w-lg rounded-2xl bg-white p-6 shadow-2xl border border-[#EDF0F3] space-y-4">
              <div className="flex items-center justify-between pb-3 border-b border-[#EDF0F3]">
                <h3 className="text-base font-bold text-[#0E0E0F]">
                  {editingPlan ? "Edit Subscription Plan" : "Create New Subscription Plan"}
                </h3>
                <button
                  onClick={() => setIsPlanModalOpen(false)}
                  className="text-[#8794A2] hover:text-[#0E0E0F]"
                >
                  <X className="w-4 h-4" />
                </button>
              </div>

              <form onSubmit={handleSavePlan} className="space-y-3 text-xs">
                <div>
                  <label className="block font-semibold text-[#0E0E0F] mb-1">
                    Plan Machine Code *
                  </label>
                  <input
                    type="text"
                    required
                    disabled={!!editingPlan}
                    placeholder="e.g. ENTERPRISE_PRO"
                    value={planForm.code}
                    onChange={(e) =>
                      setPlanForm({ ...planForm, code: e.target.value.toUpperCase() })
                    }
                    className="w-full px-3 py-2 rounded-xl border border-[#EDF0F3] text-xs font-mono uppercase text-[#0E0E0F] disabled:bg-[#EDF0F3]/50 focus:outline-none focus:border-[#003EED]"
                  />
                </div>

                <div>
                  <label className="block font-semibold text-[#0E0E0F] mb-1">
                    Human-Readable Plan Name *
                  </label>
                  <input
                    type="text"
                    required
                    placeholder="e.g. Enterprise Diagnostic Tier"
                    value={planForm.name}
                    onChange={(e) => setPlanForm({ ...planForm, name: e.target.value })}
                    className="w-full px-3 py-2 rounded-xl border border-[#EDF0F3] text-xs text-[#0E0E0F] focus:outline-none focus:border-[#003EED]"
                  />
                </div>

                <div>
                  <label className="block font-semibold text-[#0E0E0F] mb-1">
                    Monthly Baseline Price (₹) *
                  </label>
                  <input
                    type="number"
                    required
                    min={0}
                    value={planForm.base_price_monthly}
                    onChange={(e) =>
                      setPlanForm({ ...planForm, base_price_monthly: Number(e.target.value) })
                    }
                    className="w-full px-3 py-2 rounded-xl border border-[#EDF0F3] text-xs text-[#0E0E0F] focus:outline-none focus:border-[#003EED]"
                  />
                </div>

                <div>
                  <label className="block font-semibold text-[#0E0E0F] mb-1">Description</label>
                  <input
                    type="text"
                    placeholder="e.g. Full analyzer interfacing & multi-tenant billing"
                    value={planForm.description}
                    onChange={(e) => setPlanForm({ ...planForm, description: e.target.value })}
                    className="w-full px-3 py-2 rounded-xl border border-[#EDF0F3] text-xs text-[#0E0E0F] focus:outline-none focus:border-[#003EED]"
                  />
                </div>

                <div>
                  <label className="block font-semibold text-[#0E0E0F] mb-1">
                    Feature Tags (comma-separated)
                  </label>
                  <input
                    type="text"
                    placeholder="e.g. ASTM Sync, Barcode Accessioning, NABL Compliant"
                    value={planForm.features}
                    onChange={(e) => setPlanForm({ ...planForm, features: e.target.value })}
                    className="w-full px-3 py-2 rounded-xl border border-[#EDF0F3] text-xs text-[#0E0E0F] focus:outline-none focus:border-[#003EED]"
                  />
                </div>

                <div className="flex items-center gap-2 pt-1">
                  <input
                    type="checkbox"
                    id="planActive"
                    checked={planForm.is_active}
                    onChange={(e) => setPlanForm({ ...planForm, is_active: e.target.checked })}
                    className="w-4 h-4 rounded text-[#003EED] focus:ring-[#003EED]"
                  />
                  <label htmlFor="planActive" className="font-semibold text-xs text-[#0E0E0F]">
                    Active (Available for new laboratory onboarding &amp; renewals)
                  </label>
                </div>

                <div className="flex justify-end gap-2 pt-3 border-t border-[#EDF0F3]">
                  <button
                    type="button"
                    onClick={() => setIsPlanModalOpen(false)}
                    className="px-4 py-2 rounded-xl border border-[#EDF0F3] text-xs font-semibold text-[#8794A2] hover:text-[#0E0E0F]"
                  >
                    Cancel
                  </button>
                  <button
                    type="submit"
                    className="px-5 py-2 rounded-xl bg-[#003EED] hover:bg-[#0033C7] text-white text-xs font-bold shadow-xs"
                  >
                    Save Plan
                  </button>
                </div>
              </form>
            </div>
          </div>
        )}

        {/* MODAL: Duration Add/Edit */}
        {isDurationModalOpen && (
          <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/40 backdrop-blur-xs">
            <div className="w-full max-w-lg rounded-2xl bg-white p-6 shadow-2xl border border-[#EDF0F3] space-y-4">
              <div className="flex items-center justify-between pb-3 border-b border-[#EDF0F3]">
                <h3 className="text-base font-bold text-[#0E0E0F]">
                  {editingDuration ? "Edit Commitment Duration" : "Create New Duration Option"}
                </h3>
                <button
                  onClick={() => setIsDurationModalOpen(false)}
                  className="text-[#8794A2] hover:text-[#0E0E0F]"
                >
                  <X className="w-4 h-4" />
                </button>
              </div>

              <form onSubmit={handleSaveDuration} className="space-y-3 text-xs">
                <div>
                  <label className="block font-semibold text-[#0E0E0F] mb-1">Duration Code *</label>
                  <input
                    type="text"
                    required
                    disabled={!!editingDuration}
                    placeholder="e.g. MONTH_36"
                    value={durationForm.code}
                    onChange={(e) =>
                      setDurationForm({ ...durationForm, code: e.target.value.toUpperCase() })
                    }
                    className="w-full px-3 py-2 rounded-xl border border-[#EDF0F3] text-xs font-mono uppercase text-[#0E0E0F] disabled:bg-[#EDF0F3]/50 focus:outline-none focus:border-[#003EED]"
                  />
                </div>

                <div>
                  <label className="block font-semibold text-[#0E0E0F] mb-1">Display Label *</label>
                  <input
                    type="text"
                    required
                    placeholder="e.g. 36 Months (3 Years Triennial)"
                    value={durationForm.name}
                    onChange={(e) => setDurationForm({ ...durationForm, name: e.target.value })}
                    className="w-full px-3 py-2 rounded-xl border border-[#EDF0F3] text-xs text-[#0E0E0F] focus:outline-none focus:border-[#003EED]"
                  />
                </div>

                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label className="block font-semibold text-[#0E0E0F] mb-1">Months *</label>
                    <input
                      type="number"
                      required
                      min={1}
                      max={120}
                      value={durationForm.months}
                      onChange={(e) =>
                        setDurationForm({ ...durationForm, months: Number(e.target.value) })
                      }
                      className="w-full px-3 py-2 rounded-xl border border-[#EDF0F3] text-xs text-[#0E0E0F] focus:outline-none focus:border-[#003EED]"
                    />
                  </div>
                  <div>
                    <label className="block font-semibold text-[#0E0E0F] mb-1">Discount %</label>
                    <input
                      type="number"
                      min={0}
                      max={100}
                      step={0.5}
                      value={durationForm.discount_percentage}
                      onChange={(e) =>
                        setDurationForm({
                          ...durationForm,
                          discount_percentage: Number(e.target.value),
                        })
                      }
                      className="w-full px-3 py-2 rounded-xl border border-[#EDF0F3] text-xs text-[#0E0E0F] focus:outline-none focus:border-[#003EED]"
                    />
                  </div>
                </div>

                <div>
                  <label className="block font-semibold text-[#0E0E0F] mb-1">Sort Order *</label>
                  <input
                    type="number"
                    required
                    min={1}
                    value={durationForm.sort_order}
                    onChange={(e) =>
                      setDurationForm({ ...durationForm, sort_order: Number(e.target.value) })
                    }
                    className="w-full px-3 py-2 rounded-xl border border-[#EDF0F3] text-xs text-[#0E0E0F] focus:outline-none focus:border-[#003EED]"
                  />
                </div>

                <div className="flex items-center gap-2 pt-1">
                  <input
                    type="checkbox"
                    id="durActive"
                    checked={durationForm.is_active}
                    onChange={(e) =>
                      setDurationForm({ ...durationForm, is_active: e.target.checked })
                    }
                    className="w-4 h-4 rounded text-[#003EED] focus:ring-[#003EED]"
                  />
                  <label htmlFor="durActive" className="font-semibold text-xs text-[#0E0E0F]">
                    Active (Shown in commitment duration dropdowns)
                  </label>
                </div>

                <div className="flex justify-end gap-2 pt-3 border-t border-[#EDF0F3]">
                  <button
                    type="button"
                    onClick={() => setIsDurationModalOpen(false)}
                    className="px-4 py-2 rounded-xl border border-[#EDF0F3] text-xs font-semibold text-[#8794A2] hover:text-[#0E0E0F]"
                  >
                    Cancel
                  </button>
                  <button
                    type="submit"
                    className="px-5 py-2 rounded-xl bg-[#003EED] hover:bg-[#0033C7] text-white text-xs font-bold shadow-xs"
                  >
                    Save Duration
                  </button>
                </div>
              </form>
            </div>
          </div>
        )}

        {/* MODAL: Category Add/Edit */}
        {isCategoryModalOpen && (
          <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/40 backdrop-blur-xs">
            <div className="w-full max-w-lg rounded-2xl bg-white p-6 shadow-2xl border border-[#EDF0F3] space-y-4">
              <div className="flex items-center justify-between pb-3 border-b border-[#EDF0F3]">
                <h3 className="text-base font-bold text-[#0E0E0F]">
                  {editingCategory ? "Edit Diagnostic Category" : "Create New Category"}
                </h3>
                <button
                  onClick={() => setIsCategoryModalOpen(false)}
                  className="text-[#8794A2] hover:text-[#0E0E0F]"
                >
                  <X className="w-4 h-4" />
                </button>
              </div>

              <form onSubmit={handleSaveCategory} className="space-y-3 text-xs">
                <div>
                  <label className="block font-semibold text-[#0E0E0F] mb-1">Category Code *</label>
                  <input
                    type="text"
                    required
                    disabled={!!editingCategory}
                    placeholder="e.g. GENETICS_CYTOGENETICS"
                    value={categoryForm.code}
                    onChange={(e) =>
                      setCategoryForm({
                        ...categoryForm,
                        code: e.target.value.toUpperCase().replace(/\s+/g, "_"),
                      })
                    }
                    className="w-full px-3 py-2 rounded-xl border border-[#EDF0F3] text-xs font-mono uppercase text-[#0E0E0F] disabled:bg-[#EDF0F3]/50 focus:outline-none focus:border-[#003EED]"
                  />
                </div>

                <div>
                  <label className="block font-semibold text-[#0E0E0F] mb-1">
                    Category Title *
                  </label>
                  <input
                    type="text"
                    required
                    placeholder="e.g. Genetics & Cytogenetic Diagnostics"
                    value={categoryForm.name}
                    onChange={(e) => setCategoryForm({ ...categoryForm, name: e.target.value })}
                    className="w-full px-3 py-2 rounded-xl border border-[#EDF0F3] text-xs text-[#0E0E0F] focus:outline-none focus:border-[#003EED]"
                  />
                </div>

                <div>
                  <label className="block font-semibold text-[#0E0E0F] mb-1">Description</label>
                  <input
                    type="text"
                    placeholder="e.g. Karyotyping, FISH, and chromosomal microarray analysis"
                    value={categoryForm.description}
                    onChange={(e) =>
                      setCategoryForm({ ...categoryForm, description: e.target.value })
                    }
                    className="w-full px-3 py-2 rounded-xl border border-[#EDF0F3] text-xs text-[#0E0E0F] focus:outline-none focus:border-[#003EED]"
                  />
                </div>

                <div className="flex items-center gap-2 pt-1">
                  <input
                    type="checkbox"
                    id="catActive"
                    checked={categoryForm.is_active}
                    onChange={(e) =>
                      setCategoryForm({ ...categoryForm, is_active: e.target.checked })
                    }
                    className="w-4 h-4 rounded text-[#003EED] focus:ring-[#003EED]"
                  />
                  <label htmlFor="catActive" className="font-semibold text-xs text-[#0E0E0F]">
                    Active (Shown in laboratory category dropdown)
                  </label>
                </div>

                <div className="flex justify-end gap-2 pt-3 border-t border-[#EDF0F3]">
                  <button
                    type="button"
                    onClick={() => setIsCategoryModalOpen(false)}
                    className="px-4 py-2 rounded-xl border border-[#EDF0F3] text-xs font-semibold text-[#8794A2] hover:text-[#0E0E0F]"
                  >
                    Cancel
                  </button>
                  <button
                    type="submit"
                    className="px-5 py-2 rounded-xl bg-[#003EED] hover:bg-[#0033C7] text-white text-xs font-bold shadow-xs"
                  >
                    Save Category
                  </button>
                </div>
              </form>
            </div>
          </div>
        )}

        {/* MODAL: Discipline Add/Edit */}
        {isDisciplineModalOpen && (
          <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/40 backdrop-blur-xs">
            <div className="w-full max-w-lg rounded-2xl bg-white p-6 shadow-2xl border border-[#EDF0F3] space-y-4">
              <div className="flex items-center justify-between pb-3 border-b border-[#EDF0F3]">
                <h3 className="text-base font-bold text-[#0E0E0F]">
                  {editingDiscipline ? "Edit Testing Discipline" : "Create New Testing Discipline"}
                </h3>
                <button
                  onClick={() => setIsDisciplineModalOpen(false)}
                  className="text-[#8794A2] hover:text-[#0E0E0F]"
                >
                  <X className="w-4 h-4" />
                </button>
              </div>

              <form onSubmit={handleSaveDiscipline} className="space-y-3 text-xs">
                <div>
                  <label className="block font-semibold text-[#0E0E0F] mb-1">
                    Discipline Code *
                  </label>
                  <input
                    type="text"
                    required
                    disabled={!!editingDiscipline}
                    placeholder="e.g. MECHANICAL_CIVIL"
                    value={disciplineForm.code}
                    onChange={(e) =>
                      setDisciplineForm({
                        ...disciplineForm,
                        code: e.target.value.toUpperCase().replace(/\s+/g, "_"),
                      })
                    }
                    className="w-full px-3 py-2 rounded-xl border border-[#EDF0F3] text-xs font-mono uppercase text-[#0E0E0F] disabled:bg-[#EDF0F3]/50 focus:outline-none focus:border-[#003EED]"
                  />
                </div>

                <div>
                  <label className="block font-semibold text-[#0E0E0F] mb-1">
                    Discipline Name *
                  </label>
                  <input
                    type="text"
                    required
                    placeholder="e.g. Mechanical / Civil Construction"
                    value={disciplineForm.name}
                    onChange={(e) => setDisciplineForm({ ...disciplineForm, name: e.target.value })}
                    className="w-full px-3 py-2 rounded-xl border border-[#EDF0F3] text-xs text-[#0E0E0F] focus:outline-none focus:border-[#003EED]"
                  />
                </div>

                <div>
                  <label className="block font-semibold text-[#0E0E0F] mb-1">
                    Description &amp; Scope
                  </label>
                  <input
                    type="text"
                    placeholder="e.g. Structural, mechanical, geotechnical and construction material testing"
                    value={disciplineForm.description}
                    onChange={(e) =>
                      setDisciplineForm({ ...disciplineForm, description: e.target.value })
                    }
                    className="w-full px-3 py-2 rounded-xl border border-[#EDF0F3] text-xs text-[#0E0E0F] focus:outline-none focus:border-[#003EED]"
                  />
                </div>

                <div className="flex items-center gap-2 pt-1">
                  <input
                    type="checkbox"
                    id="discActive"
                    checked={disciplineForm.is_active}
                    onChange={(e) =>
                      setDisciplineForm({ ...disciplineForm, is_active: e.target.checked })
                    }
                    className="w-4 h-4 rounded text-[#003EED] focus:ring-[#003EED]"
                  />
                  <label htmlFor="discActive" className="font-semibold text-xs text-[#0E0E0F]">
                    Active (Available for master tests and catalog pricing)
                  </label>
                </div>

                <div className="flex justify-end gap-2 pt-3 border-t border-[#EDF0F3]">
                  <button
                    type="button"
                    onClick={() => setIsDisciplineModalOpen(false)}
                    className="px-4 py-2 rounded-xl border border-[#EDF0F3] text-xs font-semibold text-[#8794A2] hover:text-[#0E0E0F]"
                  >
                    Cancel
                  </button>
                  <button
                    type="submit"
                    className="px-5 py-2 rounded-xl bg-[#003EED] hover:bg-[#0033C7] text-white text-xs font-bold shadow-xs"
                  >
                    Save Discipline
                  </button>
                </div>
              </form>
            </div>
          </div>
        )}

        {/* MODAL: Department Add/Edit */}
        {isDepartmentModalOpen && (
          <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/40 backdrop-blur-xs">
            <div className="w-full max-w-lg rounded-2xl bg-white p-6 shadow-2xl border border-[#EDF0F3] space-y-4">
              <div className="flex items-center justify-between pb-3 border-b border-[#EDF0F3]">
                <h3 className="text-base font-bold text-[#0E0E0F]">
                  {editingDepartment ? "Edit Testing Department" : "Create New Testing Department"}
                </h3>
                <button
                  onClick={() => setIsDepartmentModalOpen(false)}
                  className="text-[#8794A2] hover:text-[#0E0E0F]"
                >
                  <X className="w-4 h-4" />
                </button>
              </div>

              <form onSubmit={handleSaveDepartment} className="space-y-3 text-xs">
                <div>
                  <label className="block font-semibold text-[#0E0E0F] mb-1">
                    Department Code *
                  </label>
                  <input
                    type="text"
                    required
                    disabled={!!editingDepartment}
                    placeholder="e.g. BUILDING_MATERIALS"
                    value={departmentForm.code}
                    onChange={(e) =>
                      setDepartmentForm({
                        ...departmentForm,
                        code: e.target.value.toUpperCase().replace(/\s+/g, "_"),
                      })
                    }
                    className="w-full px-3 py-2 rounded-xl border border-[#EDF0F3] text-xs font-mono uppercase text-[#0E0E0F] disabled:bg-[#EDF0F3]/50 focus:outline-none focus:border-[#003EED]"
                  />
                </div>

                <div>
                  <label className="block font-semibold text-[#0E0E0F] mb-1">
                    Department Name *
                  </label>
                  <input
                    type="text"
                    required
                    placeholder="e.g. Building Materials Division"
                    value={departmentForm.name}
                    onChange={(e) => setDepartmentForm({ ...departmentForm, name: e.target.value })}
                    className="w-full px-3 py-2 rounded-xl border border-[#EDF0F3] text-xs text-[#0E0E0F] focus:outline-none focus:border-[#003EED]"
                  />
                </div>

                <div>
                  <label className="block font-semibold text-[#0E0E0F] mb-1">
                    Description &amp; Department Details
                  </label>
                  <input
                    type="text"
                    placeholder="e.g. Concrete, aggregate, brick and soil mechanics section"
                    value={departmentForm.description}
                    onChange={(e) =>
                      setDepartmentForm({ ...departmentForm, description: e.target.value })
                    }
                    className="w-full px-3 py-2 rounded-xl border border-[#EDF0F3] text-xs text-[#0E0E0F] focus:outline-none focus:border-[#003EED]"
                  />
                </div>

                <div className="flex items-center gap-2 pt-1">
                  <input
                    type="checkbox"
                    id="deptActive"
                    checked={departmentForm.is_active}
                    onChange={(e) =>
                      setDepartmentForm({ ...departmentForm, is_active: e.target.checked })
                    }
                    className="w-4 h-4 rounded text-[#003EED] focus:ring-[#003EED]"
                  />
                  <label htmlFor="deptActive" className="font-semibold text-xs text-[#0E0E0F]">
                    Active (Default section seed &amp; master test department)
                  </label>
                </div>

                <div className="flex justify-end gap-2 pt-3 border-t border-[#EDF0F3]">
                  <button
                    type="button"
                    onClick={() => setIsDepartmentModalOpen(false)}
                    className="px-4 py-2 rounded-xl border border-[#EDF0F3] text-xs font-semibold text-[#8794A2] hover:text-[#0E0E0F]"
                  >
                    Cancel
                  </button>
                  <button
                    type="submit"
                    className="px-5 py-2 rounded-xl bg-[#003EED] hover:bg-[#0033C7] text-white text-xs font-bold shadow-xs"
                  >
                    Save Department
                  </button>
                </div>
              </form>
            </div>
          </div>
        )}

        {/* Confirmation Dialog: Generic Delete */}
        <ConfirmationDialog
          isOpen={!!deleteTarget}
          title={`Remove ${deleteTarget?.type.toUpperCase()}`}
          description={`Are you sure you want to remove or deactivate "${deleteTarget?.name}"? If it is already in use by laboratories or subscriptions, it will be safely deactivated.`}
          confirmText="Confirm Delete"
          variant="danger"
          onConfirm={handleDeleteConfirm}
          onClose={() => setDeleteTarget(null)}
        />

        {/* Confirmation Dialog: Reset MFA */}
        <ConfirmationDialog
          isOpen={isMfaResetDialogOpen}
          title="Reset Authenticator (MFA) Configuration"
          description="Are you sure you want to reset your TOTP 2FA secret? Upon your next sign-in, you will be required to re-enroll your authenticator app."
          confirmText="Reset MFA"
          variant="danger"
          onConfirm={handleResetMfaConfirm}
          onClose={() => setIsMfaResetDialogOpen(false)}
        />

        {/* Confirmation Dialog: Revoke Sessions */}
        <ConfirmationDialog
          isOpen={isRevokeSessionsDialogOpen}
          title="Revoke All Other Active Sessions"
          description="Are you sure you want to revoke all other active refresh sessions for the Super Administrator account? You will remain logged into this current browser session."
          confirmText="Revoke Other Sessions"
          variant="danger"
          onConfirm={handleRevokeSessionsConfirm}
          onClose={() => setIsRevokeSessionsDialogOpen(false)}
        />
      </DashboardShell>
    </SuperAdminGuard>
  );
}
