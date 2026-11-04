"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { Building2, ChevronLeft, Mail, MapPin, Phone, Save } from "lucide-react";
import { api } from "@/services/api";
import { useSuperAdminAuth } from "@/modules/auth/SuperAdminAuthProvider";
import { SuperAdminGuard } from "@/modules/auth/SuperAdminGuard";
import { DashboardShell } from "@/components/layout/DashboardShell";
import { superAdminNavItems } from "@/modules/super-admin/navigation";
import { FormInput } from "@/components/ui/FormInput";
import { FormTextarea } from "@/components/ui/FormTextarea";
import { LoadingSpinner } from "@/components/ui/LoadingState";
import { ErrorState } from "@/components/ui/ErrorState";
import { useToast } from "@/components/ui/Toast";

const editLaboratorySchema = z.object({
  name: z.string().min(2, "Operating name must be at least 2 characters").max(150),
  legal_name: z.string().min(2, "Legal name must be at least 2 characters").max(200),
  contact_number: z.string().min(7, "Must contain at least 7 digits").max(15),
  official_email: z.string().email("Valid corporate email required"),
  website: z.string().url("Valid URL").optional().or(z.literal("")),
  address_line1: z.string().min(3, "Street address is required").max(255),
  address_line2: z.string().max(255).optional().or(z.literal("")),
  city: z.string().min(2, "City is required").max(100),
  state: z.string().min(2, "State is required").max(100),
  pincode: z.string().regex(/^[1-9][0-9]{5}$/, "Invalid 6-digit Indian PIN code"),
  internal_notes: z.string().max(1000).optional().or(z.literal("")),
});

type EditLaboratoryFormValues = z.infer<typeof editLaboratorySchema>;

export default function EditLaboratoryPage() {
  const params = useParams();
  const labId = String(params.id);
  const router = useRouter();
  const { admin, logout } = useSuperAdminAuth();
  const { success: toastSuccess, error: toastError } = useToast();

  const [isLoadingLab, setIsLoadingLab] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [isSaving, setIsSaving] = useState(false);

  const {
    register,
    handleSubmit,
    reset,
    formState: { errors },
  } = useForm<EditLaboratoryFormValues>({
    resolver: zodResolver(editLaboratorySchema),
  });

  useEffect(() => {
    async function loadLab() {
      try {
        const lab = await api.getLaboratory(labId);
        reset({
          name: lab.name,
          legal_name: lab.legal_name,
          contact_number: lab.contact_number,
          official_email: lab.official_email,
          website: lab.website || "",
          address_line1: lab.address_line1,
          address_line2: lab.address_line2 || "",
          city: lab.city,
          state: lab.state,
          pincode: lab.pincode,
          internal_notes: lab.internal_notes || "",
        });
      } catch (err: any) {
        setLoadError(err?.message || "Failed to load laboratory record");
      } finally {
        setIsLoadingLab(false);
      }
    }
    loadLab();
  }, [labId, reset]);

  const onSubmit = async (data: EditLaboratoryFormValues) => {
    setIsSaving(true);
    try {
      await api.updateLaboratory(labId, {
        name: data.name.trim(),
        legal_name: data.legal_name.trim(),
        contact_number: data.contact_number.trim(),
        official_email: data.official_email.trim().toLowerCase(),
        website: data.website || undefined,
        address_line1: data.address_line1.trim(),
        address_line2: data.address_line2 || undefined,
        city: data.city.trim(),
        state: data.state.trim(),
        pincode: data.pincode.trim(),
        internal_notes: data.internal_notes || undefined,
      });

      toastSuccess("Profile Updated", "Laboratory details have been successfully saved.");
      router.push(`/super-admin/laboratories/${labId}`);
    } catch (err: any) {
      toastError("Update Failed", err?.message || "Could not save laboratory changes");
    } finally {
      setIsSaving(false);
    }
  };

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
        <div className="max-w-3xl mx-auto space-y-6">
          {/* Header */}
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Link
                href={`/super-admin/laboratories/${labId}`}
                className="inline-flex items-center gap-1.5 text-xs font-semibold text-slate-500 hover:text-slate-800 transition"
              >
                <ChevronLeft className="w-4 h-4" />
                <span>Cancel</span>
              </Link>
              <span className="text-slate-300">/</span>
              <h2 className="text-lg font-bold text-slate-900">Edit Facility Profile</h2>
            </div>
          </div>

          {isLoadingLab ? (
            <div className="py-20 flex justify-center">
              <LoadingSpinner size="lg" label="Loading profile fields..." />
            </div>
          ) : loadError ? (
            <ErrorState title="Error Loading Record" message={loadError} />
          ) : (
            <div className="glass-card p-6 sm:p-8 space-y-6">
              <form onSubmit={handleSubmit(onSubmit)} className="space-y-6">
                <div className="border-b border-slate-100 pb-3">
                  <h3 className="text-sm font-bold text-slate-900 flex items-center gap-2">
                    <Building2 className="w-4 h-4 text-primary-600" />
                    Corporate & Trade Identity
                  </h3>
                  <p className="text-xs text-slate-500 mt-0.5">
                    Update commercial name, contact channels, and physical premises.
                  </p>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                  <FormInput
                    label="Laboratory Trade Name *"
                    error={errors.name?.message}
                    {...register("name")}
                  />
                  <FormInput
                    label="Registered Legal Entity Name *"
                    error={errors.legal_name?.message}
                    {...register("legal_name")}
                  />
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
                  <FormInput
                    label="Official Email Address *"
                    type="email"
                    leftIcon={<Mail className="w-4 h-4" />}
                    error={errors.official_email?.message}
                    {...register("official_email")}
                  />
                  <FormInput
                    label="Contact Telephone *"
                    leftIcon={<Phone className="w-4 h-4" />}
                    error={errors.contact_number?.message}
                    {...register("contact_number")}
                  />
                  <FormInput
                    label="Website URL"
                    error={errors.website?.message}
                    {...register("website")}
                  />
                </div>

                <div className="border-t border-slate-100 pt-3">
                  <h4 className="text-xs font-bold uppercase tracking-wider text-slate-500 flex items-center gap-1.5 mb-3">
                    <MapPin className="w-3.5 h-3.5" />
                    Physical Address
                  </h4>
                  <div className="space-y-4">
                    <FormInput
                      label="Street Address Line 1 *"
                      error={errors.address_line1?.message}
                      {...register("address_line1")}
                    />
                    <FormInput
                      label="Address Line 2 (Optional)"
                      error={errors.address_line2?.message}
                      {...register("address_line2")}
                    />
                    <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
                      <FormInput
                        label="City *"
                        error={errors.city?.message}
                        {...register("city")}
                      />
                      <FormInput
                        label="State *"
                        error={errors.state?.message}
                        {...register("state")}
                      />
                      <FormInput
                        label="Postal PIN Code *"
                        error={errors.pincode?.message}
                        {...register("pincode")}
                      />
                    </div>
                  </div>
                </div>

                <div className="border-t border-slate-100 pt-3">
                  <FormTextarea
                    label="Confidential Internal Notes"
                    placeholder="Internal administrative comments..."
                    error={errors.internal_notes?.message}
                    {...register("internal_notes")}
                  />
                </div>

                <div className="flex items-center justify-end gap-3 pt-4 border-t border-slate-100">
                  <button
                    type="button"
                    onClick={() => router.push(`/super-admin/laboratories/${labId}`)}
                    disabled={isSaving}
                    className="px-4 py-2 rounded-xl text-xs font-semibold text-slate-600 hover:bg-slate-100 transition"
                  >
                    Cancel
                  </button>
                  <button
                    type="submit"
                    disabled={isSaving}
                    className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl text-xs font-bold text-white bg-primary-600 hover:bg-primary-700 shadow-sm transition disabled:opacity-50"
                  >
                    <Save className="w-4 h-4" />
                    <span>{isSaving ? "Saving Changes..." : "Save Changes"}</span>
                  </button>
                </div>
              </form>
            </div>
          )}
        </div>
      </DashboardShell>
    </SuperAdminGuard>
  );
}
