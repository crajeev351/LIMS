"use client";

import { useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import {
  Building2,
  Calendar,
  CheckCircle2,
  ChevronLeft,
  CreditCard,
  FileEdit,
  History,
  KeyRound,
  MapPin,
  PowerOff,
  RefreshCw,
  Send,
  User,
} from "lucide-react";
import { api } from "@/services/api";
import { useSuperAdminAuth } from "@/modules/auth/SuperAdminAuthProvider";
import { SuperAdminGuard } from "@/modules/auth/SuperAdminGuard";
import { DashboardShell } from "@/components/layout/DashboardShell";
import { superAdminNavItems } from "@/modules/super-admin/navigation";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { ConfirmationDialog } from "@/components/ui/ConfirmationDialog";
import { CopyOnceLicenseModal } from "@/components/super-admin/CopyOnceLicenseModal";
import { LoadingSpinner } from "@/components/ui/LoadingState";
import { ErrorState } from "@/components/ui/ErrorState";
import { useToast } from "@/components/ui/Toast";

export default function LaboratoryDetailPage() {
  const params = useParams();
  const labId = String(params.id);
  const { admin, logout } = useSuperAdminAuth();
  const { success: toastSuccess, error: toastError } = useToast();

  const [activeTab, setActiveTab] = useState<
    "profile" | "licenses" | "subscription" | "payments" | "events"
  >("profile");

  // Dialog & Modal states
  const [isSuspendDialogOpen, setIsSuspendDialogOpen] = useState(false);
  const [isReactivateDialogOpen, setIsReactivateDialogOpen] = useState(false);
  const [isRevokeDialogOpen, setIsRevokeDialogOpen] = useState(false);
  const [targetLicenseId, setTargetLicenseId] = useState<string | null>(null);

  // Issued Key Modal State
  const [copyModalData, setCopyModalData] = useState<{
    isOpen: boolean;
    rawKey?: string | null;
    formattedKey?: string | null;
  }>({ isOpen: false });

  const {
    data: lab,
    isLoading,
    isError,
    error,
    refetch,
  } = useQuery({
    queryKey: ["super-admin", "laboratory", labId],
    queryFn: () => api.getLaboratory(labId),
  });

  const handleSuspend = async (options?: { reason?: string; confirmationPassword?: string }) => {
    try {
      await api.suspendLaboratory(labId, {
        reason: options?.reason || "Administrative gating",
        confirmation_password: options?.confirmationPassword,
      });
      toastSuccess("Laboratory Suspended", "Active sessions revoked and operational access gated.");
      setIsSuspendDialogOpen(false);
      refetch();
    } catch (err: any) {
      toastError("Suspension Failed", err?.message || "Failed to suspend laboratory");
      throw err;
    }
  };

  const handleReactivate = async (options?: { reason?: string; confirmationPassword?: string }) => {
    try {
      await api.reactivateLaboratory(labId, {
        reason: options?.reason || "Administrative review resolved",
        confirmation_password: options?.confirmationPassword,
      });
      toastSuccess("Laboratory Reactivated", "Operational access restored.");
      setIsReactivateDialogOpen(false);
      refetch();
    } catch (err: any) {
      toastError("Reactivation Failed", err?.message || "Failed to reactivate laboratory");
      throw err;
    }
  };

  const handleResendActivation = async () => {
    try {
      const res = await api.resendActivation(labId, { display_raw_key: true });
      toastSuccess("Activation Resent", "A new 16-digit license key was generated and dispatched.");
      if (res.raw_key) {
        setCopyModalData({
          isOpen: true,
          rawKey: res.raw_key,
          formattedKey: res.formatted_key || res.raw_key.replace(/(\d{4})(?=\d)/g, "$1 "),
        });
      }
      refetch();
    } catch (err: any) {
      toastError("Failed to Resend Activation", err?.message || "Operation failed");
    }
  };

  const handleRevokeLicense = async (options?: { reason?: string }) => {
    if (!targetLicenseId) return;
    try {
      await api.revokeLicense(targetLicenseId, {
        reason: options?.reason || "Revoked by Super Admin",
        confirm: true,
      });
      toastSuccess("License Revoked", "The license key has been permanently invalidated.");
      setIsRevokeDialogOpen(false);
      setTargetLicenseId(null);
      refetch();
    } catch (err: any) {
      toastError("Revocation Failed", err?.message || "Failed to revoke key");
      throw err;
    }
  };

  if (isLoading) {
    return (
      <SuperAdminGuard>
        <DashboardShell
          portalType="super-admin"
          portalTitle="Platform Super Admin"
          navItems={superAdminNavItems}
          onLogout={logout}
        >
          <div className="py-20 flex justify-center">
            <LoadingSpinner size="lg" label="Loading laboratory master record..." />
          </div>
        </DashboardShell>
      </SuperAdminGuard>
    );
  }

  if (isError || !lab) {
    return (
      <SuperAdminGuard>
        <DashboardShell
          portalType="super-admin"
          portalTitle="Platform Super Admin"
          navItems={superAdminNavItems}
          onLogout={logout}
        >
          <ErrorState
            title="Laboratory Record Not Found"
            message={
              error instanceof Error
                ? error.message
                : "The requested laboratory does not exist or has been removed."
            }
            onRetry={() => refetch()}
          />
        </DashboardShell>
      </SuperAdminGuard>
    );
  }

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
          {/* Back Button & Breadcrumb */}
          <div className="flex items-center gap-2">
            <Link
              href="/super-admin/laboratories"
              className="inline-flex items-center gap-1.5 text-xs font-semibold text-[#8794A2] hover:text-[#0E0E0F] transition"
            >
              <ChevronLeft className="w-4 h-4" />
              <span>Laboratories</span>
            </Link>
            <span className="text-slate-300">/</span>
            <span className="text-xs font-bold text-[#0E0E0F]">{lab.name}</span>
          </div>

          {/* Header Card */}
          <div className="glass-card p-6 rounded-2xl flex flex-col sm:flex-row sm:items-center justify-between gap-4">
            <div className="flex items-start gap-4">
              <div className="w-12 h-12 rounded-2xl bg-primary-50 text-[#0033C7] flex items-center justify-center shrink-0 border border-primary-200 shadow-sm">
                <Building2 className="w-6 h-6" />
              </div>
              <div>
                <div className="flex items-center gap-2.5">
                  <h1 className="text-xl font-bold tracking-tight text-[#0E0E0F]">{lab.name}</h1>
                  <StatusBadge status={lab.status} />
                </div>
                <p className="text-xs text-[#8794A2] mt-0.5">
                  Legal Entity:{" "}
                  <span className="font-semibold text-[#0E0E0F]">{lab.legal_name}</span> • Category:{" "}
                  <span className="font-semibold text-[#0E0E0F]">
                    {lab.lab_type?.name || "Clinical Laboratory"}
                  </span>
                </p>
                <div className="flex flex-wrap items-center gap-3 text-2xs text-[#8794A2] mt-2">
                  <span>
                    Tenant ID:{" "}
                    <strong className="text-[#8794A2] font-mono">
                      {lab.tenant?.slug || lab.id.slice(0, 8)}
                    </strong>
                  </span>
                  <span>•</span>
                  <span>Registered: {new Date(lab.created_at).toLocaleDateString()}</span>
                  {lab.gst_number && (
                    <>
                      <span>•</span>
                      <span>
                        GST: <strong className="text-[#8794A2] font-mono">{lab.gst_number}</strong>
                      </span>
                    </>
                  )}
                </div>
              </div>
            </div>

            {/* Action Buttons */}
            <div className="flex flex-wrap items-center gap-2">
              <Link
                href={`/super-admin/laboratories/${lab.id}/edit`}
                className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl border border-[#EDF0F3] bg-white text-xs font-semibold text-[#0E0E0F] hover:bg-[#EDF0F3]/40 shadow-2xs transition"
              >
                <FileEdit className="w-3.5 h-3.5 text-[#8794A2]" />
                <span>Edit Profile</span>
              </Link>

              {lab.status === "ACTIVE" ? (
                <button
                  type="button"
                  onClick={() => setIsSuspendDialogOpen(true)}
                  className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl border border-[#EF4444]/30 bg-white text-xs font-semibold text-[#EF4444] hover:bg-[#EF4444]/10 shadow-2xs transition"
                >
                  <PowerOff className="w-3.5 h-3.5" />
                  <span>Suspend Access</span>
                </button>
              ) : lab.status === "SUSPENDED" ? (
                <button
                  type="button"
                  onClick={() => setIsReactivateDialogOpen(true)}
                  className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl border border-[#10B981]/30 bg-white text-xs font-semibold text-[#047857] hover:bg-[#10B981]/10 shadow-2xs transition"
                >
                  <CheckCircle2 className="w-3.5 h-3.5" />
                  <span>Reactivate Access</span>
                </button>
              ) : null}

              <button
                type="button"
                onClick={handleResendActivation}
                className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl font-semibold text-xs text-white bg-[#003EED] hover:bg-[#0033C7] shadow-sm transition"
              >
                <Send className="w-3.5 h-3.5" />
                <span>Resend Activation Key</span>
              </button>
            </div>
          </div>

          {/* Navigation Tabs */}
          <div className="flex items-center gap-1 border-b border-[#EDF0F3]">
            {[
              {
                id: "profile",
                label: "Facility Profile",
                icon: <Building2 className="w-3.5 h-3.5" />,
              },
              { id: "licenses", label: "License Keys", icon: <KeyRound className="w-3.5 h-3.5" /> },
              {
                id: "subscription",
                label: "Subscription",
                icon: <Calendar className="w-3.5 h-3.5" />,
              },
              {
                id: "payments",
                label: "Payments Ledger",
                icon: <CreditCard className="w-3.5 h-3.5" />,
              },
              { id: "events", label: "Event History", icon: <History className="w-3.5 h-3.5" /> },
            ].map((tab) => (
              <button
                key={tab.id}
                type="button"
                onClick={() => setActiveTab(tab.id as any)}
                className={`inline-flex items-center gap-2 px-4 py-3 text-xs font-bold border-b-2 transition -mb-px ${
                  activeTab === tab.id
                    ? "border-[#003EED] text-[#003EED] bg-white/40 rounded-t-lg"
                    : "border-transparent text-[#8794A2] hover:text-[#0E0E0F] hover:border-[#EDF0F3]"
                }`}
              >
                {tab.icon}
                <span>{tab.label}</span>
              </button>
            ))}
          </div>

          {/* TAB 1: Profile Details */}
          {activeTab === "profile" && (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-6 animate-in fade-in">
              {/* Premises & Legal Info */}
              <div className="glass-card p-6 rounded-2xl space-y-4">
                <h3 className="text-xs font-bold uppercase tracking-wider text-[#8794A2] flex items-center gap-2">
                  <MapPin className="w-4 h-4 text-[#003EED]" />
                  Physical Registered Premises
                </h3>
                <div className="space-y-2 text-xs">
                  <p className="text-[#0E0E0F] font-semibold">{lab.address_line1}</p>
                  {lab.address_line2 && <p className="text-[#8794A2]">{lab.address_line2}</p>}
                  <p className="text-[#0E0E0F]">
                    {lab.city}, {lab.state} -{" "}
                    <span className="font-mono font-bold">{lab.pincode}</span>
                  </p>
                  <p className="text-[#8794A2]">{lab.country}</p>
                </div>

                <div className="pt-3 border-t border-[#EDF0F3] space-y-2 text-xs">
                  <div className="flex justify-between py-1">
                    <span className="text-[#8794A2]">Official Email:</span>
                    <span className="font-semibold text-[#0E0E0F]">{lab.official_email}</span>
                  </div>
                  <div className="flex justify-between py-1">
                    <span className="text-[#8794A2]">Primary Phone:</span>
                    <span className="font-semibold text-[#0E0E0F]">{lab.contact_number}</span>
                  </div>
                  {lab.website && (
                    <div className="flex justify-between py-1">
                      <span className="text-[#8794A2]">Website:</span>
                      <a
                        href={lab.website}
                        target="_blank"
                        rel="noreferrer"
                        className="font-semibold text-[#003EED] hover:underline"
                      >
                        {lab.website}
                      </a>
                    </div>
                  )}
                </div>
              </div>

              {/* Primary Administrator */}
              <div className="glass-card p-6 rounded-2xl space-y-4">
                <h3 className="text-xs font-bold uppercase tracking-wider text-[#8794A2] flex items-center gap-2">
                  <User className="w-4 h-4 text-[#003EED]" />
                  Designated Primary Administrator
                </h3>
                {lab.primary_contact ? (
                  <div className="space-y-3">
                    <div className="p-4 rounded-xl border border-[#EDF0F3] bg-[#EDF0F3]/40 space-y-1">
                      <p className="text-sm font-bold text-[#0E0E0F]">
                        {lab.primary_contact.full_name}
                      </p>
                      <p className="text-xs text-[#8794A2]">
                        {lab.primary_contact.designation || "Director"}
                      </p>
                    </div>

                    <div className="space-y-2 text-xs">
                      <div className="flex justify-between py-1">
                        <span className="text-[#8794A2]">Activation Recipient Email:</span>
                        <span className="font-semibold text-[#0E0E0F]">
                          {lab.primary_contact.email}
                        </span>
                      </div>
                      <div className="flex justify-between py-1">
                        <span className="text-[#8794A2]">Mobile Phone:</span>
                        <span className="font-semibold text-[#0E0E0F]">
                          {lab.primary_contact.phone}
                        </span>
                      </div>
                      <div className="flex justify-between py-1">
                        <span className="text-[#8794A2]">Authorized Role:</span>
                        <span className="font-semibold text-[#0E0E0F]">LAB_ADMIN (Primary)</span>
                      </div>
                    </div>
                  </div>
                ) : (
                  <p className="text-xs text-[#8794A2]">No primary administrator designated.</p>
                )}
              </div>
            </div>
          )}

          {/* TAB 2: License Keys */}
          {activeTab === "licenses" && (
            <div className="glass-card p-6 rounded-2xl space-y-4 animate-in fade-in">
              <div className="flex items-center justify-between">
                <div>
                  <h3 className="text-sm font-bold text-[#0E0E0F]">Single-Use License Keys</h3>
                  <p className="text-xs text-[#8794A2]">
                    Activation keys issued for this laboratory tenant. Plaintext keys are never
                    stored on disk.
                  </p>
                  <p className="text-2xs text-[#8794A2] mt-0.5">
                    Activation keys are securely dispatched to the registered primary administrator
                    email via SMTP.
                  </p>
                </div>
                <button
                  type="button"
                  onClick={handleResendActivation}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-semibold text-white bg-[#003EED] hover:bg-[#0033C7] shadow-sm transition"
                >
                  <KeyRound className="w-3.5 h-3.5" />
                  <span>Issue Fresh Key</span>
                </button>
              </div>

              <div className="divide-y divide-slate-100">
                {lab.licenses && lab.licenses.length > 0 ? (
                  lab.licenses.map((lic) => (
                    <div key={lic.id} className="py-3.5 flex items-center justify-between gap-4">
                      <div className="space-y-1">
                        <div className="flex items-center gap-2">
                          <span className="text-xs font-mono font-bold text-[#0E0E0F]">
                            ID: {lic.id.slice(0, 8)}...
                          </span>
                          <StatusBadge status={lic.status} size="sm" />
                        </div>
                        <p className="text-2xs text-[#8794A2]">
                          Recipient:{" "}
                          <span className="font-medium text-[#0E0E0F]">{lic.registered_email}</span>{" "}
                          • Issued: {new Date(lic.issued_at).toLocaleString()}
                        </p>
                        <p className="text-2xs text-[#8794A2]">
                          Redemption Deadline: {new Date(lic.expires_at).toLocaleString()}
                        </p>
                      </div>

                      {lic.status === "SENT" && (
                        <button
                          type="button"
                          onClick={() => {
                            setTargetLicenseId(lic.id);
                            setIsRevokeDialogOpen(true);
                          }}
                          className="px-2.5 py-1 text-2xs font-semibold text-[#EF4444] border border-[#EF4444]/30 bg-white hover:bg-[#EF4444]/10 rounded-lg transition"
                        >
                          Revoke Key
                        </button>
                      )}
                    </div>
                  ))
                ) : (
                  <div className="py-6 text-center text-xs text-[#8794A2]">
                    No license keys issued yet for this laboratory.
                  </div>
                )}
              </div>
            </div>
          )}

          {/* TAB 3: Subscription */}
          {activeTab === "subscription" && (
            <div className="glass-card p-6 rounded-2xl space-y-6 animate-in fade-in">
              <div className="flex items-center justify-between">
                <div>
                  <h3 className="text-sm font-bold text-[#0E0E0F]">Subscription Status & Terms</h3>
                  <p className="text-xs text-[#8794A2]">
                    Current active commercial commitment and operational entitlement.
                  </p>
                </div>
                <Link
                  href="/super-admin/renewals"
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-semibold text-white bg-[#003EED] hover:bg-[#0033C7] shadow-sm transition"
                >
                  <RefreshCw className="w-3.5 h-3.5" />
                  <span>Renew Subscription</span>
                </Link>
              </div>

              {lab.subscription ? (
                <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
                  <div className="p-4 rounded-xl border border-[#EDF0F3] bg-[#EDF0F3]/40 space-y-1">
                    <span className="text-2xs font-bold uppercase tracking-wider text-[#8794A2]">
                      Plan Tier
                    </span>
                    <p className="text-sm font-bold text-[#0E0E0F]">
                      {lab.subscription.plan_name || "Enterprise Tier"}
                    </p>
                    <p className="text-2xs text-[#8794A2]">
                      {lab.subscription.duration_name || "Annual Term"}
                    </p>
                  </div>
                  <div className="p-4 rounded-xl border border-[#EDF0F3] bg-[#EDF0F3]/40 space-y-1">
                    <span className="text-2xs font-bold uppercase tracking-wider text-[#8794A2]">
                      Status
                    </span>
                    <div className="pt-0.5">
                      <StatusBadge status={lab.subscription.status} />
                    </div>
                    <p className="text-2xs text-[#8794A2]">
                      {lab.subscription.is_trial ? "Evaluation Period" : "Commercial License"}
                    </p>
                  </div>
                  <div className="p-4 rounded-xl border border-[#EDF0F3] bg-[#EDF0F3]/40 space-y-1">
                    <span className="text-2xs font-bold uppercase tracking-wider text-[#8794A2]">
                      Expiration Cutoff
                    </span>
                    <p className="text-sm font-bold text-[#0E0E0F]">
                      {lab.subscription.end_date
                        ? new Date(lab.subscription.end_date).toLocaleDateString()
                        : "Awaiting Activation"}
                    </p>
                    <p className="text-2xs text-[#8794A2]">
                      Deadline:{" "}
                      {new Date(lab.subscription.activation_deadline).toLocaleDateString()}
                    </p>
                  </div>
                </div>
              ) : (
                <p className="text-xs text-[#8794A2]">No active subscription configured.</p>
              )}
            </div>
          )}

          {/* TAB 4: Payments Ledger */}
          {activeTab === "payments" && (
            <div className="glass-card p-6 rounded-2xl space-y-4 animate-in fade-in">
              <div className="flex items-center justify-between">
                <div>
                  <h3 className="text-sm font-bold text-[#0E0E0F]">
                    Financial Ledger & Transactions
                  </h3>
                  <p className="text-xs text-[#8794A2]">
                    Payment realization history, UTR references, and GST invoices for this facility.
                  </p>
                </div>
              </div>

              <div className="divide-y divide-slate-100">
                {lab.transactions && lab.transactions.length > 0 ? (
                  lab.transactions.map((tx) => (
                    <div key={tx.id} className="py-3.5 flex items-center justify-between gap-4">
                      <div className="space-y-1 text-xs">
                        <div className="flex items-center gap-2">
                          <span className="font-bold text-[#0E0E0F]">{tx.transaction_type}</span>
                          <StatusBadge status={tx.payment_status} size="sm" />
                        </div>
                        <p className="text-2xs text-[#8794A2]">
                          Ref: <span className="font-mono">{tx.payment_reference || "N/A"}</span> •
                          Method: {tx.payment_method || "Direct Settlement"}
                        </p>
                      </div>

                      <div className="text-right">
                        <span className="text-sm font-extrabold text-[#0E0E0F] block">
                          ₹
                          {parseFloat(tx.total_amount).toLocaleString("en-IN", {
                            minimumFractionDigits: 2,
                          })}
                        </span>
                        <span className="text-2xs text-[#8794A2]">
                          GST: ₹
                          {parseFloat(tx.tax_amount).toLocaleString("en-IN", {
                            minimumFractionDigits: 2,
                          })}
                        </span>
                      </div>
                    </div>
                  ))
                ) : (
                  <div className="py-6 text-center text-xs text-[#8794A2]">
                    No transactions recorded for this laboratory yet.
                  </div>
                )}
              </div>
            </div>
          )}

          {/* TAB 5: Events */}
          {activeTab === "events" && (
            <div className="glass-card p-6 rounded-2xl space-y-4 animate-in fade-in">
              <h3 className="text-sm font-bold text-[#0E0E0F]">Audit & Lifecycle Event History</h3>
              <div className="divide-y divide-slate-100 text-xs">
                {lab.events && lab.events.length > 0 ? (
                  lab.events.map((ev) => (
                    <div key={ev.id} className="py-3 flex items-start justify-between gap-4">
                      <div className="space-y-0.5">
                        <span className="font-bold text-[#0E0E0F] block">{ev.event_type}</span>
                        <p className="text-[#8794A2]">{ev.description}</p>
                      </div>
                      <span className="text-2xs text-[#8794A2] shrink-0">
                        {new Date(ev.created_at).toLocaleString()}
                      </span>
                    </div>
                  ))
                ) : (
                  <div className="py-6 text-center text-xs text-[#8794A2]">
                    No event timeline entries recorded yet.
                  </div>
                )}
              </div>
            </div>
          )}
        </div>

        {/* Suspend Confirmation Dialog */}
        <ConfirmationDialog
          isOpen={isSuspendDialogOpen}
          title={`Suspend Laboratory: ${lab.name}`}
          description="Suspending this laboratory immediately halts clinical operational access across all user sessions and invalidates the Redis gatekeeper cache. Database records are safeguarded."
          confirmText="Confirm & Suspend Laboratory"
          variant="danger"
          requireReason={true}
          reasonPlaceholder="Specify the administrative reason for suspension..."
          requirePassword={true}
          onConfirm={handleSuspend}
          onClose={() => setIsSuspendDialogOpen(false)}
        />

        {/* Reactivate Confirmation Dialog */}
        <ConfirmationDialog
          isOpen={isReactivateDialogOpen}
          title={`Reactivate Laboratory: ${lab.name}`}
          description="Reactivation will restore operational access for authorized users, provided that the subscription remains unexpired."
          confirmText="Confirm & Restore Access"
          variant="primary"
          requireReason={true}
          reasonPlaceholder="Specify the justification for restoring access..."
          requirePassword={true}
          onConfirm={handleReactivate}
          onClose={() => setIsReactivateDialogOpen(false)}
        />

        {/* Revoke License Dialog */}
        <ConfirmationDialog
          isOpen={isRevokeDialogOpen}
          title="Revoke Unredeemed License Key"
          description="Are you sure you want to permanently revoke this activation key? The laboratory will not be able to activate using this key."
          confirmText="Confirm Permanent Revocation"
          variant="danger"
          requireReason={true}
          reasonPlaceholder="Enter reason for revoking this license key..."
          onConfirm={handleRevokeLicense}
          onClose={() => {
            setIsRevokeDialogOpen(false);
            setTargetLicenseId(null);
          }}
        />

        {/* Copy-Once Modal */}
        <CopyOnceLicenseModal
          isOpen={copyModalData.isOpen}
          onClose={() => setCopyModalData({ isOpen: false, rawKey: null, formattedKey: null })}
          rawKey={copyModalData.rawKey}
          formattedKey={copyModalData.formattedKey}
          laboratoryName={lab.name}
          adminEmail={lab.primary_contact?.email || lab.official_email}
        />
      </DashboardShell>
    </SuperAdminGuard>
  );
}
