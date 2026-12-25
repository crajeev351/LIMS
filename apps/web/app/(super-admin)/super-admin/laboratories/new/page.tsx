"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import {
  Building2,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  CreditCard,
  FileCheck,
  Mail,
  MapPin,
  Phone,
  ShieldCheck,
  User,
} from "lucide-react";
import { api } from "@/services/api";
import { useSuperAdminAuth } from "@/modules/auth/SuperAdminAuthProvider";
import { SuperAdminGuard } from "@/modules/auth/SuperAdminGuard";
import { DashboardShell } from "@/components/layout/DashboardShell";
import { superAdminNavItems } from "@/modules/super-admin/navigation";
import { FormInput } from "@/components/ui/FormInput";
import { FormSelect } from "@/components/ui/FormSelect";
import { FormTextarea } from "@/components/ui/FormTextarea";
import { useToast } from "@/components/ui/Toast";
import { CopyOnceLicenseModal } from "@/components/super-admin/CopyOnceLicenseModal";
import type {
  LaboratoryTypeLookup,
  SubscriptionDurationLookup,
  SubscriptionPlanLookup,
} from "@lims/shared-types";

// Validation Schema mirroring backend Pydantic rules
const addLaboratorySchema = z.object({
  // Section 1: Lab Information
  name: z.string().min(2, "Operating name must be at least 2 characters").max(150),
  legal_name: z.string().min(2, "Legal name must be at least 2 characters").max(200),
  lab_type_id: z.string().uuid("Please select a laboratory category"),
  gst_number: z
    .string()
    .regex(
      /^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z]{1}[1-9A-Z]{1}Z[0-9A-Z]{1}$/,
      "Invalid 15-character GSTIN format"
    )
    .optional()
    .or(z.literal("")),
  pan_number: z
    .string()
    .regex(/^[A-Z]{5}[0-9]{4}[A-Z]{1}$/, "Invalid 10-character PAN format")
    .optional()
    .or(z.literal("")),
  contact_number: z.string().min(7, "Must contain at least 7 digits").max(15),
  official_email: z.string().email("Valid corporate email required"),
  website: z
    .string()
    .url("Valid URL starting with http:// or https://")
    .optional()
    .or(z.literal("")),
  address_line1: z.string().min(3, "Street address is required").max(255),
  address_line2: z.string().max(255).optional().or(z.literal("")),
  city: z.string().min(2, "City is required").max(100),
  state: z.string().min(2, "State is required").max(100),
  pincode: z.string().regex(/^[1-9][0-9]{5}$/, "Invalid 6-digit Indian PIN code"),
  country: z.string().default("India"),

  // Section 2: Primary Administrator
  admin_name: z.string().min(2, "Administrator full name is required").max(100),
  admin_designation: z.string().max(100).optional().or(z.literal("")),
  admin_email: z.string().email("Valid administrator activation email required"),
  admin_phone: z.string().min(7, "Administrator phone must be at least 7 digits").max(15),

  // Section 3: Subscription & Billing
  plan_id: z.string().uuid("Please select a subscription plan"),
  duration_option_id: z.string().uuid("Please select a duration"),
  discount_amount: z.string().optional().or(z.literal("0")),
  payment_status: z.enum(["PENDING", "PAID"]).default("PAID"),
  payment_method: z.string().optional().or(z.literal("")),
  payment_reference: z.string().optional().or(z.literal("")),
  internal_notes: z.string().max(1000).optional().or(z.literal("")),
});

type AddLaboratoryFormValues = z.infer<typeof addLaboratorySchema>;

export default function AddLaboratoryPage() {
  const router = useRouter();
  const { admin, logout } = useSuperAdminAuth();
  const { success: toastSuccess, error: toastError } = useToast();

  const [step, setStep] = useState<1 | 2 | 3 | 4>(1);
  const [isSubmitting, setIsSubmitting] = useState(false);

  // Lookups data
  const [labTypes, setLabTypes] = useState<LaboratoryTypeLookup[]>([]);
  const [durations, setDurations] = useState<SubscriptionDurationLookup[]>([]);
  const [plans, setPlans] = useState<SubscriptionPlanLookup[]>([]);

  // Issued Key Modal State
  const [issuedLicense, setIssuedLicense] = useState<{
    isOpen: boolean;
    rawKey?: string | null;
    formattedKey?: string | null;
    laboratoryName: string;
    adminEmail: string;
    laboratoryId?: string;
  }>({
    isOpen: false,
    laboratoryName: "",
    adminEmail: "",
  });

  const {
    register,
    handleSubmit,
    watch,
    trigger,
    setError,
    formState: { errors },
  } = useForm<AddLaboratoryFormValues>({
    resolver: zodResolver(addLaboratorySchema),
    defaultValues: {
      country: "India",
      payment_status: "PAID",
      discount_amount: "0",
    },
    mode: "onBlur",
  });

  useEffect(() => {
    async function fetchLookups() {
      try {
        const [typesData, durationsData, plansData] = await Promise.all([
          api.getLaboratoryTypes(),
          api.getSubscriptionDurations(),
          api.getSubscriptionPlans(),
        ]);
        setLabTypes(typesData);
        setDurations(durationsData);
        setPlans(plansData);
      } catch (err: any) {
        toastError("Failed to load options", err?.message || "Could not fetch platform categories");
      }
    }
    fetchLookups();
  }, []);

  // Form values watching for live summary calculation
  const watchedValues = watch();

  const selectedPlan = plans.find((p) => p.id === watchedValues.plan_id);
  const selectedDuration = durations.find((d) => d.id === watchedValues.duration_option_id);

  // Live Pricing Calculation
  const parsedMonthly = selectedPlan?.base_price_monthly
    ? parseFloat(String(selectedPlan.base_price_monthly))
    : 0;
  const baseMonthly = Number.isFinite(parsedMonthly) && parsedMonthly > 0 ? parsedMonthly : 10000;

  const rawMonths = Number(selectedDuration?.months ?? selectedDuration?.duration_months);
  const months = Number.isFinite(rawMonths) && rawMonths > 0 ? rawMonths : 12;

  const rawDiscountPct = parseFloat(
    String(selectedDuration?.discount_percentage ?? selectedDuration?.discount_percent ?? "0")
  );
  const durationDiscountPct = Number.isFinite(rawDiscountPct) ? rawDiscountPct : 0;

  const baseTotal = baseMonthly * months;

  const rawManualDiscount = parseFloat(watchedValues.discount_amount || "0");
  const manualDiscount = Number.isFinite(rawManualDiscount) ? rawManualDiscount : 0;

  const discountInput =
    manualDiscount > 0 ? manualDiscount : (baseTotal * durationDiscountPct) / 100;
  const subtotal = Math.max(0, baseTotal - discountInput);
  const taxRatePct = Number(
    (selectedPlan as any)?.tax_rate_percent ?? (selectedPlan as any)?.tax_percentage ?? 0
  );
  const gstTax = (subtotal * taxRatePct) / 100;
  const grandTotal = subtotal + gstTax;

  const handleNextStep = async () => {
    let fieldsToValidate: (keyof AddLaboratoryFormValues)[] = [];
    if (step === 1) {
      fieldsToValidate = [
        "name",
        "legal_name",
        "lab_type_id",
        "contact_number",
        "official_email",
        "address_line1",
        "city",
        "state",
        "pincode",
      ];
    } else if (step === 2) {
      fieldsToValidate = ["admin_name", "admin_email", "admin_phone"];
    } else if (step === 3) {
      fieldsToValidate = ["plan_id", "duration_option_id", "payment_status"];
    }

    const isValid = await trigger(fieldsToValidate);
    if (isValid) {
      setStep((prev) => (prev < 4 ? ((prev + 1) as any) : prev));
    }
  };

  const onSubmit = async (data: AddLaboratoryFormValues) => {
    setIsSubmitting(true);
    try {
      const payload: any = {
        name: data.name.trim(),
        legal_name: data.legal_name.trim(),
        lab_type_id: data.lab_type_id,
        gst_number: data.gst_number ? data.gst_number.trim().toUpperCase() : undefined,
        pan_number: data.pan_number ? data.pan_number.trim().toUpperCase() : undefined,
        contact_number: data.contact_number.trim(),
        official_email: data.official_email.trim().toLowerCase(),
        website: data.website || undefined,
        address_line1: data.address_line1.trim(),
        address_line2: data.address_line2 || undefined,
        city: data.city.trim(),
        state: data.state.trim(),
        pincode: data.pincode.trim(),
        country: data.country || "India",
        admin_name: data.admin_name.trim(),
        admin_designation: data.admin_designation || undefined,
        admin_email: data.admin_email.trim().toLowerCase(),
        admin_phone: data.admin_phone.trim(),
        plan_id: data.plan_id,
        duration_option_id: data.duration_option_id,
        discount_amount: data.discount_amount || "0",
        payment_status: data.payment_status,
        payment_method: data.payment_method || undefined,
        payment_reference: data.payment_reference || undefined,
        internal_notes: data.internal_notes || undefined,
      };

      const res = await api.createLaboratory(payload);

      // Automatically issue single-use activation license key
      let licenseRes: any = null;
      try {
        licenseRes = await api.issueLicense(res.id, {
          display_raw_key: true,
          send_email: true,
        });
      } catch (licenseErr: any) {
        console.error("Failed to automatically issue license key:", licenseErr);
      }

      toastSuccess(
        "Laboratory Onboarded Successfully",
        `Created tenant "${data.name}" and dispatched activation credentials.`
      );

      // If server returned raw key, display copy-once modal
      if (licenseRes?.raw_key) {
        setIssuedLicense({
          isOpen: true,
          rawKey: licenseRes.raw_key,
          formattedKey:
            licenseRes.formatted_key || licenseRes.raw_key.replace(/(\d{4})(?=\d)/g, "$1 "),
          laboratoryName: data.name,
          adminEmail: data.admin_email,
          laboratoryId: res.id,
        });
      } else {
        router.push(`/super-admin/laboratories/${res.id}`);
      }
    } catch (err: any) {
      // Map server-side validation error fields if available
      if (err?.envelope?.error?.details && Array.isArray(err.envelope.error.details)) {
        err.envelope.error.details.forEach((d: any) => {
          const field = d.loc?.[d.loc.length - 1];
          if (field) {
            setError(field as any, { message: d.msg });
          }
        });
      }
      toastError("Onboarding Failed", err?.message || "Failed to onboard laboratory");
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleModalClose = () => {
    const targetLabId = issuedLicense.laboratoryId;
    setIssuedLicense({
      isOpen: false,
      laboratoryName: "",
      adminEmail: "",
      laboratoryId: undefined,
    });
    if (targetLabId) {
      router.push(`/super-admin/laboratories/${targetLabId}`);
    } else {
      router.push("/super-admin/laboratories");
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
        <div className="max-w-4xl mx-auto space-y-5">
          {/* Page Header */}
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
            <div>
              <div className="flex items-center gap-2.5">
                <h1 className="text-[22px] font-bold tracking-tight text-ink">
                  Provision Laboratory Tenant
                </h1>
                <span className="px-2 py-0.5 rounded-md text-[10.5px] font-mono font-semibold bg-status-info-tint text-primary border border-primary/15">
                  NEW
                </span>
              </div>
              <p className="text-[13px] text-ink-muted mt-0.5">
                Configure ISO/IEC 17025 tenant workspace, primary administrator, subscription
                quotas, and GST billing profile.
              </p>
            </div>
            <button
              type="button"
              onClick={() => router.push("/super-admin/laboratories")}
              className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border border-line-strong bg-surface text-[13px] font-medium text-ink hover:bg-surface-muted/60 transition-colors shrink-0"
            >
              <ChevronLeft className="w-4 h-4 text-ink-muted" />
              <span>Back to Listing</span>
            </button>
          </div>

          {/* Flat Stepper Progress Bar */}
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5">
            {[
              { num: 1, label: "Laboratory Info", icon: <Building2 className="w-3.5 h-3.5" /> },
              { num: 2, label: "Primary Admin", icon: <User className="w-3.5 h-3.5" /> },
              { num: 3, label: "Subscription", icon: <CreditCard className="w-3.5 h-3.5" /> },
              { num: 4, label: "Review & Confirm", icon: <FileCheck className="w-3.5 h-3.5" /> },
            ].map((s) => (
              <button
                key={s.num}
                type="button"
                onClick={() => setStep(s.num as any)}
                className={`p-3 rounded-xl border text-left transition-colors flex items-center gap-2.5 ${
                  step === s.num
                    ? "bg-status-info-tint border-primary/30 text-primary"
                    : step > s.num
                      ? "bg-status-success-tint border-status-success/25 text-status-success-ink"
                      : "bg-surface border-line text-ink-muted hover:border-line-strong"
                }`}
              >
                <div
                  className={`w-6 h-6 rounded-md flex items-center justify-center text-xs font-bold shrink-0 tabular-nums ${
                    step === s.num
                      ? "bg-primary text-white"
                      : step > s.num
                        ? "bg-status-success text-white"
                        : "bg-surface-muted text-ink-muted"
                  }`}
                >
                  {step > s.num ? <CheckCircle2 className="w-3.5 h-3.5" /> : s.num}
                </div>
                <div className="min-w-0">
                  <span className="text-[10px] font-mono font-semibold uppercase tracking-wider block">
                    SECTION 0{s.num}
                  </span>
                  <span className="text-xs font-semibold text-ink block truncate">{s.label}</span>
                </div>
              </button>
            ))}
          </div>

          {/* Flat Form Container */}
          <div className="bg-surface border border-line rounded-xl p-6 space-y-6">
            <form
              onSubmit={handleSubmit(onSubmit, (err) =>
                console.log("FORM INVALID:", JSON.stringify(err))
              )}
              className="space-y-6"
            >
              {/* STEP 1: Laboratory Information */}
              {step === 1 && (
                <div className="space-y-5">
                  <div className="border-b border-line pb-3 flex items-start justify-between gap-3">
                    <div>
                      <h3 className="text-sm font-semibold text-ink flex items-center gap-2">
                        <Building2 className="w-4 h-4 text-ink-subtle" />
                        Operating Laboratory Details
                      </h3>
                      <p className="text-xs text-ink-muted mt-0.5">
                        Enter the commercial and registered legal identity of the facility.
                      </p>
                    </div>
                    <span className="text-[10.5px] font-mono font-semibold text-ink-subtle uppercase tracking-wider shrink-0">
                      SECTION 01
                    </span>
                  </div>

                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                    <FormInput
                      label="Laboratory Trade Name *"
                      placeholder="e.g., Apex Molecular Diagnostics"
                      error={errors.name?.message}
                      {...register("name")}
                    />
                    <FormInput
                      label="Registered Legal Entity Name *"
                      placeholder="e.g., Apex Diagnostics Private Limited"
                      error={errors.legal_name?.message}
                      {...register("legal_name")}
                    />
                  </div>

                  <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
                    <FormSelect
                      label="Laboratory Category *"
                      error={errors.lab_type_id?.message}
                      options={[
                        { label: "Select Category...", value: "" },
                        ...labTypes.map((t) => ({ label: t.name, value: t.id })),
                      ]}
                      {...register("lab_type_id")}
                    />
                    <FormInput
                      label="Official Email Address *"
                      type="email"
                      placeholder="contact@apexlab.in"
                      leftIcon={<Mail className="w-4 h-4" />}
                      error={errors.official_email?.message}
                      {...register("official_email")}
                    />
                    <FormInput
                      label="Primary Contact Number *"
                      placeholder="9876543210"
                      leftIcon={<Phone className="w-4 h-4" />}
                      error={errors.contact_number?.message}
                      {...register("contact_number")}
                    />
                  </div>

                  <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
                    <FormInput
                      label="India GSTIN (15 Chars)"
                      placeholder="27ABCDE1234F1Z5"
                      error={errors.gst_number?.message}
                      {...register("gst_number")}
                    />
                    <FormInput
                      label="India PAN (10 Chars)"
                      placeholder="ABCDE1234F"
                      error={errors.pan_number?.message}
                      {...register("pan_number")}
                    />
                    <FormInput
                      label="Official Website"
                      placeholder="https://apexdiagnostics.com"
                      error={errors.website?.message}
                      {...register("website")}
                    />
                  </div>

                  <div className="border-t border-line pt-4">
                    <h4 className="text-xs font-semibold uppercase tracking-wider text-ink-muted flex items-center gap-1.5 mb-3">
                      <MapPin className="w-3.5 h-3.5 text-ink-subtle" />
                      Physical Registered Premises
                    </h4>
                    <div className="space-y-4">
                      <FormInput
                        label="Address Line 1 *"
                        placeholder="Building, Street, Sector"
                        error={errors.address_line1?.message}
                        {...register("address_line1")}
                      />
                      <FormInput
                        label="Address Line 2 (Optional)"
                        placeholder="Landmark, Suite"
                        error={errors.address_line2?.message}
                        {...register("address_line2")}
                      />
                      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
                        <FormInput
                          label="City *"
                          placeholder="Mumbai"
                          error={errors.city?.message}
                          {...register("city")}
                        />
                        <FormInput
                          label="State *"
                          placeholder="Maharashtra"
                          error={errors.state?.message}
                          {...register("state")}
                        />
                        <FormInput
                          label="PIN Code *"
                          placeholder="400001"
                          error={errors.pincode?.message}
                          {...register("pincode")}
                        />
                      </div>
                    </div>
                  </div>
                </div>
              )}

              {/* STEP 2: Primary Administrator Details */}
              {step === 2 && (
                <div className="space-y-5">
                  <div className="border-b border-line pb-3 flex items-start justify-between gap-3">
                    <div>
                      <h3 className="text-sm font-semibold text-ink flex items-center gap-2">
                        <User className="w-4 h-4 text-ink-subtle" />
                        Primary Laboratory Administrator
                      </h3>
                      <p className="text-xs text-ink-muted mt-0.5">
                        This user receives the single-use 16-digit license activation key and
                        performs initial laboratory onboarding.
                      </p>
                    </div>
                    <span className="text-[10.5px] font-mono font-semibold text-ink-subtle uppercase tracking-wider shrink-0">
                      SECTION 02
                    </span>
                  </div>

                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                    <FormInput
                      label="Administrator Full Name *"
                      placeholder="Dr. Robert J. Smith"
                      leftIcon={<User className="w-4 h-4" />}
                      error={errors.admin_name?.message}
                      {...register("admin_name")}
                    />
                    <FormInput
                      label="Designation / Professional Title"
                      placeholder="Director & Chief Pathologist"
                      error={errors.admin_designation?.message}
                      {...register("admin_designation")}
                    />
                  </div>

                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                    <FormInput
                      label="Activation Email Address *"
                      type="email"
                      placeholder="director@apexlab.in"
                      leftIcon={<Mail className="w-4 h-4" />}
                      error={errors.admin_email?.message}
                      helperText="Activation link and 16-digit license will be dispatched to this email."
                      {...register("admin_email")}
                    />
                    <FormInput
                      label="Administrator Mobile Phone *"
                      placeholder="9876543210"
                      leftIcon={<Phone className="w-4 h-4" />}
                      error={errors.admin_phone?.message}
                      helperText="Used for two-factor recovery and urgent compliance verification."
                      {...register("admin_phone")}
                    />
                  </div>
                </div>
              )}

              {/* STEP 3: Subscription & License Configuration */}
              {step === 3 && (
                <div className="space-y-5">
                  <div className="border-b border-line pb-3 flex items-start justify-between gap-3">
                    <div>
                      <h3 className="text-sm font-semibold text-ink flex items-center gap-2">
                        <CreditCard className="w-4 h-4 text-ink-subtle" />
                        Subscription Terms &amp; Billing Setup
                      </h3>
                      <p className="text-xs text-ink-muted mt-0.5">
                        Select subscription tier, commitment period, and initialize financial
                        settlement.
                      </p>
                    </div>
                    <span className="text-[10.5px] font-mono font-semibold text-ink-subtle uppercase tracking-wider shrink-0">
                      SECTION 03
                    </span>
                  </div>

                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                    <FormSelect
                      label="Subscription Plan *"
                      error={errors.plan_id?.message}
                      options={[
                        { label: "Select Plan...", value: "" },
                        ...plans.map((p) => ({
                          label: `${p.name} (₹${parseFloat(
                            p.base_price_monthly
                          ).toLocaleString()}/mo)`,
                          value: p.id,
                        })),
                      ]}
                      {...register("plan_id")}
                    />

                    <FormSelect
                      label="Commitment Duration *"
                      error={errors.duration_option_id?.message}
                      options={[
                        { label: "Select Duration...", value: "" },
                        ...durations.map((d) => {
                          const m = d.months ?? d.duration_months ?? 1;
                          const pct = d.discount_percentage ?? d.discount_percent ?? "0";
                          return {
                            label: `${d.name} (${m} Months - ${pct}% off)`,
                            value: d.id,
                          };
                        }),
                      ]}
                      {...register("duration_option_id")}
                    />
                  </div>

                  <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
                    <FormInput
                      label="Discount Amount Override (₹)"
                      type="number"
                      placeholder="0"
                      error={errors.discount_amount?.message}
                      {...register("discount_amount")}
                    />

                    <FormSelect
                      label="Initial Settlement Status *"
                      error={errors.payment_status?.message}
                      options={[
                        { label: "Pending Verification", value: "PENDING" },
                        { label: "Realized / Paid", value: "PAID" },
                      ]}
                      {...register("payment_status")}
                    />

                    <FormSelect
                      label="Payment Method"
                      options={[
                        { label: "Select Channel...", value: "" },
                        { label: "Bank Transfer (NEFT/RTGS/IMPS)", value: "BANK_TRANSFER" },
                        { label: "UPI Corporate", value: "UPI" },
                        { label: "Credit Card", value: "CREDIT_CARD" },
                        { label: "Bank Cheque", value: "CHEQUE" },
                        { label: "Demand Draft", value: "DEMAND_DRAFT" },
                      ]}
                      {...register("payment_method")}
                    />
                  </div>

                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                    <FormInput
                      label="Transaction Reference / UTR"
                      placeholder="e.g. UTR-20261104-98421"
                      error={errors.payment_reference?.message}
                      {...register("payment_reference")}
                    />
                    <FormTextarea
                      label="Confidential Internal Notes"
                      placeholder="Special commercial terms, contract references, or onboarding instructions..."
                      error={errors.internal_notes?.message}
                      {...register("internal_notes")}
                    />
                  </div>
                </div>
              )}

              {/* STEP 4: Review Summary & Pricing Calculation */}
              {step === 4 && (
                <div className="space-y-5">
                  <div className="border-b border-line pb-3 flex items-start justify-between gap-3">
                    <div>
                      <h3 className="text-sm font-semibold text-ink flex items-center gap-2">
                        <FileCheck className="w-4 h-4 text-ink-subtle" />
                        Onboarding Review &amp; Financial Breakdown
                      </h3>
                      <p className="text-xs text-ink-muted mt-0.5">
                        Verify all entries prior to issuing the single-use cryptographic license
                        key.
                      </p>
                    </div>
                    <span className="text-[10.5px] font-mono font-semibold text-ink-subtle uppercase tracking-wider shrink-0">
                      SECTION 04
                    </span>
                  </div>

                  {/* Summary Cards Grid */}
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                    <div className="p-4 rounded-xl border border-line bg-surface-subtle space-y-1.5">
                      <span className="text-[10.5px] font-semibold uppercase tracking-wider text-ink-subtle block">
                        Facility Master
                      </span>
                      <p className="text-sm font-bold text-ink">{watchedValues.name || "—"}</p>
                      <p className="text-xs text-ink-muted">{watchedValues.legal_name || "—"}</p>
                      <p className="text-xs text-ink-muted mt-1">
                        {watchedValues.city}, {watchedValues.state} — {watchedValues.pincode}
                      </p>
                      <p className="text-xs text-ink-muted">
                        Official: {watchedValues.official_email}
                      </p>
                    </div>

                    <div className="p-4 rounded-xl border border-line bg-surface-subtle space-y-1.5">
                      <span className="text-[10.5px] font-semibold uppercase tracking-wider text-ink-subtle block">
                        Designated Administrator
                      </span>
                      <p className="text-sm font-bold text-ink">
                        {watchedValues.admin_name || "—"}
                      </p>
                      <p className="text-xs text-ink-muted">
                        {watchedValues.admin_designation || "Lab Admin"}
                      </p>
                      <p className="text-xs text-primary font-medium mt-1">
                        Key Recipient: {watchedValues.admin_email}
                      </p>
                      <p className="text-xs text-ink-muted tabular-nums">
                        Phone: {watchedValues.admin_phone}
                      </p>
                    </div>
                  </div>

                  {/* Pricing Breakdown Card */}
                  <div className="p-5 rounded-xl border border-line bg-surface space-y-3">
                    <h4 className="text-xs font-semibold uppercase tracking-wider text-ink-muted">
                      Calculated Commercial Settlement (INR)
                    </h4>
                    <div className="divide-y divide-line text-xs tabular-nums">
                      <div className="py-2 flex items-center justify-between">
                        <span className="text-ink-muted">
                          {selectedPlan?.name || "Selected Plan"} ({months} Months Base)
                        </span>
                        <span className="font-semibold text-ink">
                          ₹{(baseTotal || 0).toLocaleString("en-IN", { minimumFractionDigits: 2 })}
                        </span>
                      </div>
                      <div className="py-2 flex items-center justify-between text-status-success-ink">
                        <span>Commercial Discount Applied</span>
                        <span className="font-semibold">
                          -₹
                          {(discountInput || 0).toLocaleString("en-IN", {
                            minimumFractionDigits: 2,
                          })}
                        </span>
                      </div>
                      <div className="py-2 flex items-center justify-between">
                        <span className="text-ink-muted">Taxable Net Subtotal</span>
                        <span className="font-semibold text-ink">
                          ₹{(subtotal || 0).toLocaleString("en-IN", { minimumFractionDigits: 2 })}
                        </span>
                      </div>
                      <div className="py-2 flex items-center justify-between">
                        <span className="text-ink-muted">
                          Goods and Services Tax ({taxRatePct}% GST)
                        </span>
                        <span className="font-semibold text-ink">
                          ₹{(gstTax || 0).toLocaleString("en-IN", { minimumFractionDigits: 2 })}
                        </span>
                      </div>
                      <div className="pt-3 pb-1 flex items-center justify-between text-sm">
                        <span className="font-bold text-ink">Total Invoice Amount</span>
                        <span className="text-base font-bold text-primary">
                          ₹{(grandTotal || 0).toLocaleString("en-IN", { minimumFractionDigits: 2 })}
                        </span>
                      </div>
                    </div>
                  </div>

                  <div className="p-3.5 rounded-lg border border-primary/20 bg-status-info-tint flex items-start gap-2.5 text-xs text-ink">
                    <ShieldCheck className="w-4 h-4 text-primary shrink-0 mt-0.5" />
                    <div>
                      <span className="font-semibold block text-ink">
                        Security Invariant Notice
                      </span>
                      <span className="text-ink-muted">
                        Submitting this form atomically creates the isolated PostgreSQL RLS tenant
                        context, records the initial transaction, and dispatches an unguessable
                        16-digit license key to the administrator.
                      </span>
                    </div>
                  </div>
                </div>
              )}

              {/* Form Navigation Controls */}
              <div className="flex items-center justify-between pt-4 border-t border-line">
                {step > 1 ? (
                  <button
                    type="button"
                    onClick={() => setStep((prev) => (prev - 1) as any)}
                    disabled={isSubmitting}
                    className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg font-medium text-[13px] text-ink bg-surface border border-line-strong hover:bg-surface-muted/60 transition-colors"
                  >
                    <ChevronLeft className="w-4 h-4 text-ink-muted" />
                    <span>Previous Step</span>
                  </button>
                ) : (
                  <div />
                )}

                {step < 4 ? (
                  <button
                    type="button"
                    onClick={handleNextStep}
                    className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg font-semibold text-[13px] text-white bg-primary hover:bg-primary-700 transition-colors"
                  >
                    <span>Proceed to Next Step</span>
                    <ChevronRight className="w-4 h-4" />
                  </button>
                ) : (
                  <button
                    type="submit"
                    disabled={isSubmitting}
                    className="inline-flex items-center gap-1.5 px-5 py-2 rounded-lg font-semibold text-[13px] text-white bg-primary hover:bg-primary-700 transition-colors disabled:opacity-50"
                  >
                    <CheckCircle2 className="w-4 h-4" />
                    <span>
                      {isSubmitting ? "Onboarding Laboratory..." : "Confirm & Issue License Key"}
                    </span>
                  </button>
                )}
              </div>
            </form>
          </div>
        </div>

        {/* Copy-Once Modal */}
        <CopyOnceLicenseModal
          isOpen={issuedLicense.isOpen}
          onClose={handleModalClose}
          rawKey={issuedLicense.rawKey}
          formattedKey={issuedLicense.formattedKey}
          laboratoryName={issuedLicense.laboratoryName}
          adminEmail={issuedLicense.adminEmail}
        />
      </DashboardShell>
    </SuperAdminGuard>
  );
}
