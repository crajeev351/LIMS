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
  payment_status: z.enum(["PENDING", "PAID"]).default("PENDING"),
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
      payment_status: "PENDING",
      discount_amount: "0",
    },
    mode: "onBlur",
  });

  useEffect(() => {
    async function fetchLookups() {
      try {
        const [typesData, durationsData, plansData] = await Promise.all([
          api.getLaboratoryTypes().catch(() => [
            {
              id: "11111111-1111-1111-1111-111111111111",
              name: "Clinical Pathology",
              code: "CLINICAL",
            },
            {
              id: "22222222-2222-2222-2222-222222222222",
              name: "Molecular Diagnostics",
              code: "MOLECULAR",
            },
          ]),
          api.getSubscriptionDurations().catch(() => [
            {
              id: "33333333-3333-3333-3333-333333333333",
              name: "1 Year Commitment",
              duration_months: 12,
              discount_percent: "10.00",
            },
            {
              id: "44444444-4444-4444-4444-444444444444",
              name: "2 Year Commitment",
              duration_months: 24,
              discount_percent: "20.00",
            },
          ]),
          api.getSubscriptionPlans().catch(() => [
            {
              id: "55555555-5555-5555-5555-555555555555",
              name: "Clinical Enterprise",
              code: "ENTERPRISE",
              base_price_monthly: "15000.00",
            },
            {
              id: "66666666-6666-6666-6666-666666666666",
              name: "Diagnostic Standard",
              code: "STANDARD",
              base_price_monthly: "8000.00",
            },
          ]),
        ]);
        setLabTypes(typesData);
        setDurations(durationsData);
        setPlans(plansData);
      } catch {
        // Handled via defaults
      }
    }
    fetchLookups();
  }, []);

  // Form values watching for live summary calculation
  const watchedValues = watch();

  const selectedPlan = plans.find((p) => p.id === watchedValues.plan_id);
  const selectedDuration = durations.find((d) => d.id === watchedValues.duration_option_id);

  // Live Pricing Calculation
  const baseMonthly = selectedPlan ? parseFloat(selectedPlan.base_price_monthly) : 10000;
  const months = selectedDuration ? selectedDuration.duration_months : 12;
  const baseTotal = baseMonthly * months;
  const discountInput = parseFloat(watchedValues.discount_amount || "0") || 0;
  const subtotal = Math.max(0, baseTotal - discountInput);
  const gstTax = subtotal * 0.18;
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

      toastSuccess(
        "Laboratory Onboarded Successfully",
        `Created tenant "${data.name}" and queued activation email.`
      );

      // If server returned raw key, display copy-once modal
      if (res.raw_license_key) {
        setTimeout(() => {
          setIssuedLicense({
            isOpen: true,
            rawKey: res.raw_license_key,
            formattedKey: res.raw_license_key
              ? res.raw_license_key.replace(/(\d{4})(?=\d)/g, "$1 ")
              : null,
            laboratoryName: data.name,
            adminEmail: data.admin_email,
          });
        }, 50);
      } else {
        router.push("/super-admin/laboratories");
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
    setIssuedLicense({ isOpen: false, laboratoryName: "", adminEmail: "" });
    router.push("/super-admin/laboratories");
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
        <div className="max-w-4xl mx-auto space-y-6">
          {/* Page Header */}
          <div className="flex items-center justify-between">
            <div>
              <h2 className="text-xl font-bold tracking-tight text-slate-900">
                Onboard New Laboratory
              </h2>
              <p className="text-xs text-slate-500 mt-0.5">
                Register a new diagnostic facility, configure subscription terms, and issue an
                activation key.
              </p>
            </div>
            <button
              type="button"
              onClick={() => router.push("/super-admin/laboratories")}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-slate-200 bg-white text-xs font-semibold text-slate-700 hover:bg-slate-50 shadow-2xs transition"
            >
              <ChevronLeft className="w-4 h-4" />
              <span>Back to Listing</span>
            </button>
          </div>

          {/* Stepper Progress Bar */}
          <div className="grid grid-cols-4 gap-2 sm:gap-4">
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
                className={`p-3 rounded-xl border text-left transition flex items-center gap-2.5 ${
                  step === s.num
                    ? "bg-white border-primary-500 shadow-sm ring-1 ring-primary-500"
                    : step > s.num
                      ? "bg-emerald-50/50 border-emerald-200 text-emerald-800"
                      : "bg-white/60 border-slate-200/80 text-slate-400"
                }`}
              >
                <div
                  className={`w-6 h-6 rounded-lg flex items-center justify-center text-xs font-bold ${
                    step === s.num
                      ? "bg-primary-600 text-white"
                      : step > s.num
                        ? "bg-emerald-600 text-white"
                        : "bg-slate-100 text-slate-500"
                  }`}
                >
                  {step > s.num ? <CheckCircle2 className="w-3.5 h-3.5" /> : s.num}
                </div>
                <div className="hidden sm:block">
                  <span className="text-2xs font-bold uppercase tracking-wider block">
                    Step 0{s.num}
                  </span>
                  <span className="text-xs font-semibold text-slate-800">{s.label}</span>
                </div>
              </button>
            ))}
          </div>

          {/* Wizard Form Container */}
          <div className="glass-card p-6 sm:p-8 space-y-6">
            <form
              onSubmit={handleSubmit(onSubmit, (err) =>
                console.log("FORM INVALID:", JSON.stringify(err))
              )}
              className="space-y-6"
            >
              {/* STEP 1: Laboratory Information */}
              {step === 1 && (
                <div className="space-y-5 animate-in fade-in">
                  <div className="border-b border-slate-100 pb-3">
                    <h3 className="text-sm font-bold text-slate-900 flex items-center gap-2">
                      <Building2 className="w-4 h-4 text-primary-600" />
                      Section 1: Operating Laboratory Details
                    </h3>
                    <p className="text-xs text-slate-500 mt-0.5">
                      Enter the commercial and registered legal identity of the facility.
                    </p>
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

                  <div className="border-t border-slate-100 pt-3">
                    <h4 className="text-xs font-bold uppercase tracking-wider text-slate-500 flex items-center gap-1.5 mb-3">
                      <MapPin className="w-3.5 h-3.5" />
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
                <div className="space-y-5 animate-in fade-in">
                  <div className="border-b border-slate-100 pb-3">
                    <h3 className="text-sm font-bold text-slate-900 flex items-center gap-2">
                      <User className="w-4 h-4 text-primary-600" />
                      Section 2: Primary Laboratory Administrator
                    </h3>
                    <p className="text-xs text-slate-500 mt-0.5">
                      This user receives the single-use 16-digit license activation key and performs
                      initial laboratory onboarding.
                    </p>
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
                <div className="space-y-5 animate-in fade-in">
                  <div className="border-b border-slate-100 pb-3">
                    <h3 className="text-sm font-bold text-slate-900 flex items-center gap-2">
                      <CreditCard className="w-4 h-4 text-primary-600" />
                      Section 3: Subscription Terms & Billing Setup
                    </h3>
                    <p className="text-xs text-slate-500 mt-0.5">
                      Select subscription tier, commitment period, and initialize financial
                      settlement.
                    </p>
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
                        ...durations.map((d) => ({
                          label: `${d.name} (${d.duration_months} Months - ${d.discount_percent}% off)`,
                          value: d.id,
                        })),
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
                <div className="space-y-6 animate-in fade-in">
                  <div className="border-b border-slate-100 pb-3">
                    <h3 className="text-sm font-bold text-slate-900 flex items-center gap-2">
                      <FileCheck className="w-4 h-4 text-primary-600" />
                      Section 4: Onboarding Review & Financial Breakdown
                    </h3>
                    <p className="text-xs text-slate-500 mt-0.5">
                      Verify all entries prior to issuing the single-use cryptographic license key.
                    </p>
                  </div>

                  {/* Summary Cards Grid */}
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                    <div className="p-4 rounded-xl border border-slate-200 bg-slate-50/60 space-y-2">
                      <span className="text-2xs font-bold uppercase tracking-wider text-slate-400 block">
                        Facility Master
                      </span>
                      <p className="text-sm font-bold text-slate-900">
                        {watchedValues.name || "—"}
                      </p>
                      <p className="text-xs text-slate-500">{watchedValues.legal_name || "—"}</p>
                      <p className="text-xs text-slate-600 mt-1">
                        {watchedValues.city}, {watchedValues.state} - {watchedValues.pincode}
                      </p>
                      <p className="text-xs text-slate-600">
                        Official: {watchedValues.official_email}
                      </p>
                    </div>

                    <div className="p-4 rounded-xl border border-slate-200 bg-slate-50/60 space-y-2">
                      <span className="text-2xs font-bold uppercase tracking-wider text-slate-400 block">
                        Designated Administrator
                      </span>
                      <p className="text-sm font-bold text-slate-900">
                        {watchedValues.admin_name || "—"}
                      </p>
                      <p className="text-xs text-slate-500">
                        {watchedValues.admin_designation || "Lab Admin"}
                      </p>
                      <p className="text-xs text-primary-700 font-semibold mt-1">
                        Key Recipient: {watchedValues.admin_email}
                      </p>
                      <p className="text-xs text-slate-600">Phone: {watchedValues.admin_phone}</p>
                    </div>
                  </div>

                  {/* Pricing Breakdown Card */}
                  <div className="p-5 rounded-2xl border border-slate-200 bg-gradient-to-br from-white to-slate-50/80 shadow-2xs space-y-3">
                    <h4 className="text-xs font-bold uppercase tracking-wider text-slate-500">
                      Calculated Commercial Settlement (INR)
                    </h4>
                    <div className="divide-y divide-slate-100 text-xs">
                      <div className="py-2 flex items-center justify-between">
                        <span className="text-slate-600">
                          {selectedPlan?.name || "Selected Plan"} ({months} Months Base)
                        </span>
                        <span className="font-semibold text-slate-900">
                          ₹{baseTotal.toLocaleString("en-IN", { minimumFractionDigits: 2 })}
                        </span>
                      </div>
                      <div className="py-2 flex items-center justify-between text-emerald-700">
                        <span>Commercial Discount Applied</span>
                        <span className="font-semibold">
                          -₹{discountInput.toLocaleString("en-IN", { minimumFractionDigits: 2 })}
                        </span>
                      </div>
                      <div className="py-2 flex items-center justify-between">
                        <span className="text-slate-600">Taxable Net Subtotal</span>
                        <span className="font-semibold text-slate-900">
                          ₹{subtotal.toLocaleString("en-IN", { minimumFractionDigits: 2 })}
                        </span>
                      </div>
                      <div className="py-2 flex items-center justify-between">
                        <span className="text-slate-600">Goods and Services Tax (18% GST)</span>
                        <span className="font-semibold text-slate-900">
                          ₹{gstTax.toLocaleString("en-IN", { minimumFractionDigits: 2 })}
                        </span>
                      </div>
                      <div className="pt-3 pb-1 flex items-center justify-between text-sm">
                        <span className="font-bold text-slate-900">Total Invoice Amount</span>
                        <span className="text-base font-extrabold text-primary-700">
                          ₹{grandTotal.toLocaleString("en-IN", { minimumFractionDigits: 2 })}
                        </span>
                      </div>
                    </div>
                  </div>

                  <div className="p-4 rounded-xl border border-blue-200 bg-blue-50/60 flex items-start gap-3 text-xs text-blue-900">
                    <ShieldCheck className="w-5 h-5 text-primary-600 shrink-0 mt-0.5" />
                    <div>
                      <span className="font-bold block text-blue-950">
                        Security Invariant Notice
                      </span>
                      Submitting this form atomically creates the isolated PostgreSQL RLS tenant
                      context, records the initial transaction, and dispatches an unguessable
                      16-digit license key to the administrator.
                    </div>
                  </div>
                </div>
              )}

              {/* Form Navigation Controls */}
              <div className="flex items-center justify-between pt-4 border-t border-slate-100">
                {step > 1 ? (
                  <button
                    type="button"
                    onClick={() => setStep((prev) => (prev - 1) as any)}
                    disabled={isSubmitting}
                    className="inline-flex items-center gap-1.5 px-4 py-2.5 rounded-xl font-semibold text-xs text-slate-700 bg-white border border-slate-300 hover:bg-slate-50 transition"
                  >
                    <ChevronLeft className="w-4 h-4" />
                    <span>Previous Step</span>
                  </button>
                ) : (
                  <div />
                )}

                {step < 4 ? (
                  <button
                    type="button"
                    onClick={handleNextStep}
                    className="inline-flex items-center gap-1.5 px-5 py-2.5 rounded-xl font-semibold text-xs text-white bg-primary-600 hover:bg-primary-700 shadow-sm transition"
                  >
                    <span>Proceed to Next Step</span>
                    <ChevronRight className="w-4 h-4" />
                  </button>
                ) : (
                  <button
                    type="submit"
                    disabled={isSubmitting}
                    className="inline-flex items-center gap-2 px-6 py-2.5 rounded-xl font-bold text-xs text-white bg-emerald-600 hover:bg-emerald-700 shadow-md shadow-emerald-600/20 transition disabled:opacity-50"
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
