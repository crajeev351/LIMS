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
        <div className="space-y-5">
          {/* Breadcrumb */}
          <div className="flex items-center gap-2 text-xs">
            <Link
              href="/super-admin/laboratories"
              className="inline-flex items-center gap-1 font-medium text-ink-muted hover:text-ink transition-colors"
            >
              <ChevronLeft className="w-3.5 h-3.5" />
              <span>Laboratories</span>
            </Link>
            <span className="text-line-strong">/</span>
            <span className="font-semibold text-ink">{lab.name}</span>
          </div>

          {/* Stitch Flat Header Row */}
          <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-4">
            <div className="space-y-1.5">
              <div className="flex flex-wrap items-center gap-2.5">
                <h1 className="text-[22px] font-bold tracking-tight text-ink">{lab.name}</h1>
                <StatusBadge status={lab.status} />
              </div>
              <div className="flex flex-wrap items-center gap-2.5 text-xs text-ink-muted">
                <span className="font-mono font-semibold text-primary tabular-nums">
                  {lab.tenant?.slug || lab.id.slice(0, 8)}
                </span>
                <span className="text-line-strong">•</span>
                <span>{lab.legal_name}</span>
                <span className="text-line-strong">•</span>
                <span>{lab.lab_type?.name || "Clinical Laboratory"}</span>
                {lab.gst_number && (
                  <>
                    <span className="text-line-strong">•</span>
                    <span className="font-mono tabular-nums">GST: {lab.gst_number}</span>
                  </>
                )}
              </div>
            </div>

            {/* Action Buttons */}
            <div className="flex flex-wrap items-center gap-2 shrink-0">
              <Link
                href={`/super-admin/laboratories/${lab.id}/edit`}
                className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border border-line-strong bg-surface text-[13px] font-medium text-ink hover:bg-surface-muted/60 transition-colors"
              >
                <FileEdit className="w-3.5 h-3.5 text-ink-muted" />
                <span>Edit Profile</span>
              </Link>

              {lab.status === "ACTIVE" ? (
                <button
                  type="button"
                  onClick={() => setIsSuspendDialogOpen(true)}
                  className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border border-status-error/25 bg-surface text-[13px] font-medium text-status-error hover:bg-status-error-tint transition-colors"
                >
                  <PowerOff className="w-3.5 h-3.5" />
                  <span>Suspend Access</span>
                </button>
              ) : lab.status === "SUSPENDED" ? (
                <button
                  type="button"
                  onClick={() => setIsReactivateDialogOpen(true)}
                  className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border border-status-success/25 bg-surface text-[13px] font-medium text-status-success-ink hover:bg-status-success-tint transition-colors"
                >
                  <CheckCircle2 className="w-3.5 h-3.5" />
                  <span>Reactivate Access</span>
                </button>
              ) : null}

              <button
                type="button"
                onClick={handleResendActivation}
                className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg font-semibold text-[13px] text-white bg-primary hover:bg-primary-700 transition-colors"
              >
                <Send className="w-3.5 h-3.5" />
                <span>Resend Activation Key</span>
              </button>
            </div>
          </div>

          {/* Flat Underline Navigation Tabs */}
          <div className="flex items-center gap-1 border-b border-line overflow-x-auto">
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
                className={`inline-flex items-center gap-1.5 px-3.5 py-2.5 text-[13px] font-medium border-b-2 transition-colors -mb-px shrink-0 ${
                  activeTab === tab.id
                    ? "border-primary text-primary font-semibold"
                    : "border-transparent text-ink-muted hover:text-ink hover:border-line-strong"
                }`}
              >
                {tab.icon}
                <span>{tab.label}</span>
              </button>
            ))}
          </div>

          {/* Unified 4-Col Hairline Summary Strip */}
          <div className="bg-surface border border-line rounded-xl overflow-hidden grid grid-cols-2 lg:grid-cols-4 divide-y lg:divide-y-0 lg:divide-x divide-line">
            <div className="p-4">
              <div className="text-[11px] font-semibold uppercase tracking-wider text-ink-muted">
                Plan Tier
              </div>
              <div className="mt-1 text-lg font-bold text-ink truncate">
                {lab.subscription?.plan_name || "Unassigned"}
              </div>
              <div className="mt-0.5 text-[11.5px] text-ink-muted">
                {lab.subscription?.duration_name || "No active term"}
              </div>
            </div>
            <div className="p-4">
              <div className="text-[11px] font-semibold uppercase tracking-wider text-ink-muted">
                Licenses Issued
              </div>
              <div className="mt-1 text-lg font-bold text-primary tabular-nums">
                {lab.licenses?.length ?? 0}
              </div>
              <div className="mt-0.5 text-[11.5px] text-ink-muted">Single-use activation keys</div>
            </div>
            <div className="p-4">
              <div className="text-[11px] font-semibold uppercase tracking-wider text-ink-muted">
                Transactions
              </div>
              <div className="mt-1 text-lg font-bold text-ink tabular-nums">
                {lab.transactions?.length ?? 0}
              </div>
              <div className="mt-0.5 text-[11.5px] text-ink-muted">Recorded ledger entries</div>
            </div>
            <div className="p-4">
              <div className="text-[11px] font-semibold uppercase tracking-wider text-ink-muted">
                Renewal / Cutoff
              </div>
              <div className="mt-1 text-lg font-bold text-ink tabular-nums">
                {lab.subscription?.end_date
                  ? new Date(lab.subscription.end_date).toLocaleDateString()
                  : "Pending"}
              </div>
              <div className="mt-0.5 text-[11.5px] text-ink-muted">
                Registered {new Date(lab.created_at).toLocaleDateString()}
              </div>
            </div>
          </div>

          {/* TAB 1: Profile Details */}
          {activeTab === "profile" && (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              {/* Premises & Legal Info */}
              <div className="bg-surface border border-line rounded-xl p-5 space-y-4">
                <h3 className="text-xs font-semibold uppercase tracking-wider text-ink-muted flex items-center gap-2">
                  <MapPin className="w-4 h-4 text-ink-subtle" />
                  Facility &amp; Registered Premises
                </h3>
                <div className="space-y-1 text-[13px]">
                  <p className="text-ink font-medium">{lab.address_line1}</p>
                  {lab.address_line2 && <p className="text-ink-muted">{lab.address_line2}</p>}
                  <p className="text-ink">
                    {lab.city}, {lab.state} —{" "}
                    <span className="font-mono font-semibold tabular-nums">{lab.pincode}</span>
                  </p>
                  <p className="text-ink-muted text-xs">{lab.country}</p>
                </div>

                <div className="pt-3 border-t border-line grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
                  <div>
                    <span className="text-[10.5px] uppercase tracking-wider font-semibold text-ink-subtle block">
                      Official Email
                    </span>
                    <span className="font-medium text-ink break-all">{lab.official_email}</span>
                  </div>
                  <div>
                    <span className="text-[10.5px] uppercase tracking-wider font-semibold text-ink-subtle block">
                      Primary Phone
                    </span>
                    <span className="font-mono font-medium text-ink tabular-nums">
                      {lab.contact_number}
                    </span>
                  </div>
                  {lab.website && (
                    <div className="sm:col-span-2">
                      <span className="text-[10.5px] uppercase tracking-wider font-semibold text-ink-subtle block">
                        Website
                      </span>
                      <a
                        href={lab.website}
                        target="_blank"
                        rel="noreferrer"
                        className="font-medium text-primary hover:underline"
                      >
                        {lab.website}
                      </a>
                    </div>
                  )}
                </div>
              </div>

              {/* Primary Administrator */}
              <div className="bg-surface border border-line rounded-xl p-5 space-y-4">
                <h3 className="text-xs font-semibold uppercase tracking-wider text-ink-muted flex items-center gap-2">
                  <User className="w-4 h-4 text-ink-subtle" />
                  Primary Admin &amp; Contact
                </h3>
                {lab.primary_contact ? (
                  <div className="space-y-4">
                    <div className="p-3.5 rounded-lg border border-line bg-surface-subtle space-y-0.5">
                      <p className="text-sm font-semibold text-ink">
                        {lab.primary_contact.full_name}
                      </p>
                      <p className="text-xs text-ink-muted">
                        {lab.primary_contact.designation || "Director"}
                      </p>
                    </div>

                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
                      <div>
                        <span className="text-[10.5px] uppercase tracking-wider font-semibold text-ink-subtle block">
                          Activation Email
                        </span>
                        <span className="font-medium text-primary break-all">
                          {lab.primary_contact.email}
                        </span>
                      </div>
                      <div>
                        <span className="text-[10.5px] uppercase tracking-wider font-semibold text-ink-subtle block">
                          Mobile Phone
                        </span>
                        <span className="font-mono font-medium text-ink tabular-nums">
                          {lab.primary_contact.phone}
                        </span>
                      </div>
                      <div>
                        <span className="text-[10.5px] uppercase tracking-wider font-semibold text-ink-subtle block">
                          Authorized Role
                        </span>
                        <span className="font-mono font-medium text-ink">LAB_ADMIN (Primary)</span>
                      </div>
                    </div>
                  </div>
                ) : (
                  <p className="text-xs text-ink-muted">No primary administrator designated.</p>
                )}
              </div>
            </div>
          )}

          {/* TAB 2: License Keys */}
          {activeTab === "licenses" && (
            <div className="bg-surface border border-line rounded-xl p-5 space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <h3 className="text-sm font-semibold text-ink">Single-Use License Keys</h3>
                  <p className="text-xs text-ink-muted mt-0.5">
                    Activation keys issued for this laboratory tenant. Plaintext keys are never
                    stored on disk and are dispatched via SMTP.
                  </p>
                </div>
                <button
                  type="button"
                  onClick={handleResendActivation}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold text-white bg-primary hover:bg-primary-700 transition-colors"
                >
                  <KeyRound className="w-3.5 h-3.5" />
                  <span>Issue Fresh Key</span>
                </button>
              </div>

              <div className="divide-y divide-line border-t border-line">
                {lab.licenses && lab.licenses.length > 0 ? (
                  lab.licenses.map((lic) => (
                    <div key={lic.id} className="py-3 flex items-center justify-between gap-4">
                      <div className="space-y-0.5">
                        <div className="flex items-center gap-2">
                          <span className="text-xs font-mono font-semibold text-ink tabular-nums">
                            {lic.id.slice(0, 8)}…
                          </span>
                          <StatusBadge status={lic.status} size="sm" />
                        </div>
                        <p className="text-[11px] text-ink-muted">
                          Recipient:{" "}
                          <span className="font-medium text-ink">{lic.registered_email}</span> •
                          Issued: {new Date(lic.issued_at).toLocaleString()}
                        </p>
                        <p className="text-[11px] text-ink-subtle tabular-nums">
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
                          className="px-2.5 py-1 text-xs font-medium text-status-error border border-status-error/25 bg-surface hover:bg-status-error-tint rounded-lg transition-colors"
                        >
                          Revoke Key
                        </button>
                      )}
                    </div>
                  ))
                ) : (
                  <div className="py-8 text-center text-xs text-ink-muted">
                    No license keys issued yet for this laboratory.
                  </div>
                )}
              </div>
            </div>
          )}

          {/* TAB 3: Subscription */}
          {activeTab === "subscription" && (
            <div className="bg-surface border border-line rounded-xl p-5 space-y-5">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <h3 className="text-sm font-semibold text-ink">
                    Subscription Status &amp; Terms
                  </h3>
                  <p className="text-xs text-ink-muted mt-0.5">
                    Current active commercial commitment and operational entitlement.
                  </p>
                </div>
                <Link
                  href="/super-admin/renewals"
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold text-white bg-primary hover:bg-primary-700 transition-colors"
                >
                  <RefreshCw className="w-3.5 h-3.5" />
                  <span>Renew Subscription</span>
                </Link>
              </div>

              {lab.subscription ? (
                <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                  <div className="p-4 rounded-lg border border-line bg-surface-subtle space-y-1">
                    <span className="text-[10.5px] font-semibold uppercase tracking-wider text-ink-subtle">
                      Plan Tier
                    </span>
                    <p className="text-sm font-bold text-ink">
                      {lab.subscription.plan_name || "Enterprise Tier"}
                    </p>
                    <p className="text-xs text-ink-muted">
                      {lab.subscription.duration_name || "Annual Term"}
                    </p>
                  </div>
                  <div className="p-4 rounded-lg border border-line bg-surface-subtle space-y-1">
                    <span className="text-[10.5px] font-semibold uppercase tracking-wider text-ink-subtle">
                      Status
                    </span>
                    <div className="pt-0.5">
                      <StatusBadge status={lab.subscription.status} />
                    </div>
                    <p className="text-xs text-ink-muted">
                      {lab.subscription.is_trial ? "Evaluation Period" : "Commercial License"}
                    </p>
                  </div>
                  <div className="p-4 rounded-lg border border-line bg-surface-subtle space-y-1">
                    <span className="text-[10.5px] font-semibold uppercase tracking-wider text-ink-subtle">
                      Expiration Cutoff
                    </span>
                    <p className="text-sm font-bold text-ink tabular-nums">
                      {lab.subscription.end_date
                        ? new Date(lab.subscription.end_date).toLocaleDateString()
                        : "Awaiting Activation"}
                    </p>
                    <p className="text-xs text-ink-muted tabular-nums">
                      Deadline:{" "}
                      {new Date(lab.subscription.activation_deadline).toLocaleDateString()}
                    </p>
                  </div>
                </div>
              ) : (
                <p className="text-xs text-ink-muted">No active subscription configured.</p>
              )}
            </div>
          )}

          {/* TAB 4: Payments Ledger */}
          {activeTab === "payments" && (
            <div className="bg-surface border border-line rounded-xl p-5 space-y-4">
              <div>
                <h3 className="text-sm font-semibold text-ink">
                  Financial Ledger &amp; Transactions
                </h3>
                <p className="text-xs text-ink-muted mt-0.5">
                  Payment realization history, UTR references, and GST invoices for this facility.
                </p>
              </div>

              <div className="divide-y divide-line border-t border-line">
                {lab.transactions && lab.transactions.length > 0 ? (
                  lab.transactions.map((tx) => (
                    <div key={tx.id} className="py-3 flex items-center justify-between gap-4">
                      <div className="space-y-0.5 text-xs">
                        <div className="flex items-center gap-2">
                          <span className="font-semibold text-ink">{tx.transaction_type}</span>
                          <StatusBadge status={tx.payment_status} size="sm" />
                        </div>
                        <p className="text-[11px] text-ink-muted">
                          Ref:{" "}
                          <span className="font-mono tabular-nums">
                            {tx.payment_reference || "N/A"}
                          </span>{" "}
                          • Method: {tx.payment_method || "Direct Settlement"}
                        </p>
                      </div>

                      <div className="text-right tabular-nums">
                        <span className="text-sm font-bold text-ink block">
                          ₹
                          {parseFloat(tx.total_amount).toLocaleString("en-IN", {
                            minimumFractionDigits: 2,
                          })}
                        </span>
                        <span className="text-[11px] text-ink-muted">
                          GST: ₹
                          {parseFloat(tx.tax_amount).toLocaleString("en-IN", {
                            minimumFractionDigits: 2,
                          })}
                        </span>
                      </div>
                    </div>
                  ))
                ) : (
                  <div className="py-8 text-center text-xs text-ink-muted">
                    No transactions recorded for this laboratory yet.
                  </div>
                )}
              </div>
            </div>
          )}

          {/* TAB 5: Events */}
          {activeTab === "events" && (
            <div className="bg-surface border border-line rounded-xl p-5 space-y-4">
              <h3 className="text-sm font-semibold text-ink">
                Audit &amp; Lifecycle Event History
              </h3>
              <div className="divide-y divide-line border-t border-line text-xs">
                {lab.events && lab.events.length > 0 ? (
                  lab.events.map((ev) => (
                    <div key={ev.id} className="py-3 flex items-start justify-between gap-4">
                      <div className="space-y-0.5">
                        <span className="font-mono font-semibold text-ink block">
                          {ev.event_type}
                        </span>
                        <p className="text-ink-muted">{ev.description}</p>
                      </div>
                      <span className="text-[11px] text-ink-subtle shrink-0 tabular-nums">
                        {new Date(ev.created_at).toLocaleString()}
                      </span>
                    </div>
                  ))
                ) : (
                  <div className="py-8 text-center text-xs text-ink-muted">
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
