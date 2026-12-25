"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import {
  AlertTriangle,
  Building2,
  Check,
  Copy,
  ExternalLink,
  Filter,
  KeyRound,
  Mail,
  Plus,
  RefreshCw,
  Search,
  ShieldAlert,
  ShieldCheck,
  ShieldOff,
  Wallet,
} from "lucide-react";
import { CustomerBillingTabs } from "@/components/billing/CustomerBillingTabs";
import { useLabAuth } from "@/modules/auth/LabAuthProvider";
import { LabGuard } from "@/modules/auth/LabGuard";
import { DashboardShell } from "@/components/layout/DashboardShell";
import { labNavItems } from "@/modules/lab/navigation";
import { useToast } from "@/components/ui/Toast";
import { DataTable, type Column } from "@/components/ui/DataTable";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { api } from "@/services/api";

interface CustomerRow {
  id: string;
  customer_code: string;
  name: string;
  organization_name?: string;
  customer_type: string;
  category: string;
  masked_gstin?: string;
  masked_mobile?: string;
  city?: string;
  state?: string;
  status: string;
  is_active: boolean;
  created_at: string;
  portal_access_status?: string;
  portal_account_email?: string | null;
}

interface PortalInvitationSummary {
  id: string;
  email: string;
  invitation_type: string;
  status: string;
  expires_at: string;
  accepted_at?: string | null;
  personal_message?: string | null;
  created_at: string;
}

interface PortalAccountSummary {
  id: string;
  customer_id: string;
  email: string;
  contact_name: string;
  status: string;
  is_active: boolean;
  activated_at?: string | null;
  last_login_at?: string | null;
  created_at: string;
  updated_at: string;
  latest_invitation?: PortalInvitationSummary | null;
}

interface PortalAccessState {
  customer_id: string;
  customer_code: string;
  customer_name: string;
  suggested_email?: string | null;
  suggested_contact_name?: string | null;
  accounts: PortalAccountSummary[];
}

interface PortalInviteResult {
  invitation_id: string;
  portal_account_id: string;
  customer_id: string;
  email: string;
  contact_name: string;
  invitation_type: string;
  status: string;
  expires_at: string;
  activation_url: string;
  email_sent: boolean;
  email_error?: string | null;
}

export default function LabCustomersPage() {
  const { user, logout } = useLabAuth();
  const { success: toastSuccess, error: toastError } = useToast();

  const combinedRole = `${String(user?.role || "")} ${String(user?.roleName || "")}`.toUpperCase();
  const isLabAdmin =
    combinedRole.includes("LAB_ADMIN") ||
    combinedRole.includes("TENANT_ADMIN") ||
    combinedRole.includes("SUPER_ADMIN") ||
    combinedRole.includes("LAB ADMINISTRATOR");

  const [customers, setCustomers] = useState<CustomerRow[]>([]);
  const [totalCount, setTotalCount] = useState(0);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(20);
  const [searchQuery, setSearchQuery] = useState("");
  const [typeFilter, setTypeFilter] = useState("");
  const [isLoading, setIsLoading] = useState(true);
  const [customerTypeOptions, setCustomerTypeOptions] = useState<
    Array<{ code: string; display_name: string }>
  >([]);
  const [customerCategoryOptions, setCustomerCategoryOptions] = useState<
    Array<{ code: string; display_name: string }>
  >([]);

  // New Customer Modal
  const [isModalOpen, setIsModalOpen] = useState(false);
  const [customerName, setCustomerName] = useState("");
  const [organizationName, setOrganizationName] = useState("");
  const [customerType, setCustomerType] = useState("COMPANY");
  const [category, setCategory] = useState("REGULAR_CLIENT");
  const [gstin, setGstin] = useState("");
  const [pan, setPan] = useState("");
  const [mobile, setMobile] = useState("");
  const [email, setEmail] = useState("");
  const [billingAddress, setBillingAddress] = useState("");
  const [city, setCity] = useState("");
  const [state, setState] = useState("");
  const [sendPortalInvite, setSendPortalInvite] = useState(false);
  const [isSaving, setIsSaving] = useState(false);

  // Duplicate Warning
  const [duplicateWarning, setDuplicateWarning] = useState<string | null>(null);
  const [overrideDuplicate, setOverrideDuplicate] = useState(false);
  const [overrideJustification, setOverrideJustification] = useState("");

  // Customer Portal Access Modal State
  const [portalModalCustomer, setPortalModalCustomer] = useState<CustomerRow | null>(null);
  const [portalState, setPortalState] = useState<PortalAccessState | null>(null);
  const [isLoadingPortal, setIsLoadingPortal] = useState(false);
  const [portalEmail, setPortalEmail] = useState("");
  const [portalContactName, setPortalContactName] = useState("");
  const [portalPersonalMessage, setPortalPersonalMessage] = useState("");
  const [portalExpiresHours, setPortalExpiresHours] = useState(72);
  const [portalInvitationType, setPortalInvitationType] = useState<"ONBOARDING" | "PASSWORD_RESET">(
    "ONBOARDING"
  );
  const [isSendingInvite, setIsSendingInvite] = useState(false);
  const [isUpdatingPortalStatus, setIsUpdatingPortalStatus] = useState(false);
  const [latestInviteResult, setLatestInviteResult] = useState<PortalInviteResult | null>(null);
  const [copiedLink, setCopiedLink] = useState(false);
  const [billingDrawerCustomer, setBillingDrawerCustomer] = useState<CustomerRow | null>(null);

  const loadData = async () => {
    try {
      setIsLoading(true);
      const params = new URLSearchParams();
      params.set("limit", String(pageSize));
      params.set("offset", String((page - 1) * pageSize));
      if (searchQuery.trim()) params.set("search", searchQuery.trim());
      if (typeFilter) params.set("customer_type", typeFilter);

      const res = (await api.get(`/api/v1/lab/customers?${params.toString()}`)) as any;
      if (res?.items) {
        setCustomers(res.items);
        setTotalCount(res.total || res.items.length);
      } else {
        setCustomers([]);
        setTotalCount(0);
      }
    } catch (err: any) {
      toastError(err.message || "Failed to load customers.");
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    let cancelled = false;
    api
      .get("/api/v1/lab/customers/master-data")
      .then((res: any) => {
        if (cancelled || !res) return;
        const types = Array.isArray(res.customer_types) ? res.customer_types : [];
        const cats = Array.isArray(res.customer_categories) ? res.customer_categories : [];
        setCustomerTypeOptions(types);
        setCustomerCategoryOptions(cats);
        if (types.length > 0) {
          setCustomerType((prev) =>
            types.some((t: any) => t.code === prev) ? prev : types[0].code
          );
        }
        if (cats.length > 0) {
          setCategory((prev) => (cats.some((c: any) => c.code === prev) ? prev : cats[0].code));
        }
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    loadData();
  }, [page, pageSize, typeFilter]);

  const handleSearch = (e: React.FormEvent) => {
    e.preventDefault();
    setPage(1);
    loadData();
  };

  const checkDuplicates = async () => {
    if (!customerName.trim() && !organizationName.trim() && !gstin.trim() && !mobile.trim()) return;
    try {
      const res = (await api.post("/api/v1/lab/customers/check-duplicate", {
        name: customerName.trim() || organizationName.trim() || undefined,
        gstin: gstin.trim() || undefined,
        mobile: mobile.trim() || undefined,
      })) as any;
      if (res?.has_potential_duplicate) {
        setDuplicateWarning(
          `Potential duplicate detected: ${res.matches?.[0]?.name} (${res.matches?.[0]?.customer_code}) with score ${res.matches?.[0]?.confidence_score}%.`
        );
      } else {
        setDuplicateWarning(null);
      }
    } catch {}
  };

  const handleCreateCustomer = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!customerName.trim()) {
      toastError("Customer name is required.");
      return;
    }

    try {
      setIsSaving(true);
      const payload = {
        name: customerName.trim(),
        organization_name: organizationName.trim() || undefined,
        customer_type: customerType,
        category,
        gstin: gstin.trim() || undefined,
        pan: pan.trim() || undefined,
        mobile: mobile.trim() || undefined,
        email: email.trim() || undefined,
        billing_address: billingAddress.trim() || undefined,
        city: city.trim() || undefined,
        state: state.trim() || undefined,
        ...(overrideDuplicate
          ? {
              override_duplicate_warning: true,
              override_justification: overrideJustification.trim(),
            }
          : {}),
      };

      const res = (await api.post("/api/v1/lab/customers", payload)) as any;
      toastSuccess(`Customer created: ${res.name} (${res.customer_code})`);

      if (isLabAdmin && sendPortalInvite && email.trim() && res?.id) {
        try {
          const inviteRes = (await api.post(
            `/api/v1/lab/customers/${res.id}/portal-access/invite`,
            {
              email: email.trim(),
              contact_name: customerName.trim(),
              expires_in_hours: 72,
              invitation_type: "ONBOARDING",
            }
          )) as PortalInviteResult;
          if (inviteRes.email_sent) {
            toastSuccess(`Customer Portal password-setup link emailed to ${inviteRes.email}.`);
          } else {
            toastSuccess(
              "Customer created & portal setup link generated (open Manage Portal to copy link)."
            );
          }
        } catch (inviteErr: any) {
          toastError(inviteErr?.message || "Customer created, but failed to dispatch portal link.");
        }
      }

      setIsModalOpen(false);
      resetForm();
      loadData();
    } catch (err: any) {
      const msg = err?.message || "Failed to create customer.";
      if (String(msg).includes("DUPLICATE_WARNING")) {
        setDuplicateWarning(msg);
      }
      toastError(msg);
    } finally {
      setIsSaving(false);
    }
  };

  const resetForm = () => {
    setCustomerName("");
    setOrganizationName("");
    setCustomerType("COMPANY");
    setCategory("CONTRACTOR");
    setGstin("");
    setPan("");
    setMobile("");
    setEmail("");
    setBillingAddress("");
    setCity("");
    setState("");
    setSendPortalInvite(false);
    setDuplicateWarning(null);
    setOverrideDuplicate(false);
    setOverrideJustification("");
  };

  const fetchPortalAccessState = async (customerId: string, fallbackName: string) => {
    try {
      setIsLoadingPortal(true);
      const stateRes = (await api.get(
        `/api/v1/lab/customers/${customerId}/portal-access`
      )) as PortalAccessState;
      setPortalState(stateRes);
      const existing = stateRes.accounts?.[0];
      setPortalEmail(existing?.email || stateRes.suggested_email || "");
      setPortalContactName(
        existing?.contact_name || stateRes.suggested_contact_name || fallbackName
      );
      setPortalInvitationType(existing?.status === "ACTIVE" ? "PASSWORD_RESET" : "ONBOARDING");
    } catch (err: any) {
      toastError(err?.message || "Failed to load customer portal access status.");
    } finally {
      setIsLoadingPortal(false);
    }
  };

  const openPortalModal = (row: CustomerRow) => {
    setPortalModalCustomer(row);
    setPortalState(null);
    setLatestInviteResult(null);
    setCopiedLink(false);
    setPortalPersonalMessage("");
    setPortalExpiresHours(72);
    void fetchPortalAccessState(row.id, row.name);
  };

  const handleSendPortalInvite = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!portalModalCustomer) return;
    if (!portalEmail.trim()) {
      toastError("Customer email address is required to send login link.");
      return;
    }

    try {
      setIsSendingInvite(true);
      const inviteRes = (await api.post(
        `/api/v1/lab/customers/${portalModalCustomer.id}/portal-access/invite`,
        {
          email: portalEmail.trim(),
          contact_name: portalContactName.trim() || undefined,
          personal_message: portalPersonalMessage.trim() || undefined,
          expires_in_hours: portalExpiresHours,
          invitation_type: portalInvitationType,
        }
      )) as PortalInviteResult;

      setLatestInviteResult(inviteRes);
      setCopiedLink(false);
      if (inviteRes.email_sent) {
        toastSuccess(`Password-setup link emailed to ${inviteRes.email}.`);
      } else {
        toastSuccess("Setup link generated! Copy the link below to share with the customer.");
      }

      await fetchPortalAccessState(portalModalCustomer.id, portalModalCustomer.name);
      loadData();
    } catch (err: any) {
      toastError(err?.message || "Failed to generate customer portal login link.");
    } finally {
      setIsSendingInvite(false);
    }
  };

  const handleUpdatePortalStatus = async (action: "suspend" | "reactivate" | "revoke") => {
    if (!portalModalCustomer) return;
    try {
      setIsUpdatingPortalStatus(true);
      await api.post(`/api/v1/lab/customers/${portalModalCustomer.id}/portal-access/${action}`, {
        reason: `Updated by Lab Admin via Customer Directory (${action})`,
      });
      const verb =
        action === "suspend" ? "suspended" : action === "reactivate" ? "reactivated" : "revoked";
      toastSuccess(`Customer portal access ${verb}.`);
      await fetchPortalAccessState(portalModalCustomer.id, portalModalCustomer.name);
      loadData();
    } catch (err: any) {
      toastError(err?.message || `Failed to ${action} customer portal access.`);
    } finally {
      setIsUpdatingPortalStatus(false);
    }
  };

  const handleCopyActivationUrl = async () => {
    if (!latestInviteResult?.activation_url) return;
    try {
      await navigator.clipboard.writeText(latestInviteResult.activation_url);
      setCopiedLink(true);
      setTimeout(() => setCopiedLink(false), 2000);
    } catch {
      toastError("Unable to copy automatically — please copy from the text box.");
    }
  };

  const columns: Column<CustomerRow>[] = [
    {
      header: "Customer Code",
      key: "customer_code",
      render: (row: CustomerRow) => (
        <span className="font-mono text-xs font-bold text-primary">{row.customer_code}</span>
      ),
    },
    {
      header: "Customer Name",
      key: "name",
      render: (row: CustomerRow) => (
        <div>
          <div className="text-xs font-bold text-ink">{row.name}</div>
          {row.organization_name && (
            <div className="text-[11px] font-medium text-ink-muted">{row.organization_name}</div>
          )}
          <div className="text-[10px] text-ink-subtle capitalize">
            {row.customer_type?.toLowerCase()} • {row.category?.toLowerCase()}
          </div>
        </div>
      ),
    },
    {
      header: "GSTIN / Tax ID",
      key: "masked_gstin",
      render: (row: CustomerRow) => (
        <span className="font-mono text-xs text-ink-muted">{row.masked_gstin || "—"}</span>
      ),
    },
    {
      header: "Mobile / Phone",
      key: "masked_mobile",
      render: (row: CustomerRow) => (
        <span className="font-mono text-xs text-ink-muted">{row.masked_mobile || "—"}</span>
      ),
    },
    {
      header: "Location",
      key: "city",
      render: (row: CustomerRow) => (
        <span className="text-xs text-ink-muted">
          {row.city ? `${row.city}, ${row.state || ""}` : "—"}
        </span>
      ),
    },
    {
      header: "Status",
      key: "status",
      render: (row: CustomerRow) => <StatusBadge status={row.status} />,
    },
    ...(isLabAdmin
      ? [
          {
            header: "Portal Access",
            key: "portal_access_status",
            render: (row: CustomerRow) => (
              <div className="space-y-0.5">
                <StatusBadge status={row.portal_access_status || "NOT_INVITED"} size="sm" />
                {row.portal_account_email && (
                  <div className="text-[10px] text-ink-muted font-medium truncate max-w-[170px]">
                    {row.portal_account_email}
                  </div>
                )}
              </div>
            ),
          },
        ]
      : []),
    {
      header: "Billing & Ledger",
      key: "billing_tabs",
      render: (row: CustomerRow) => (
        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={() => setBillingDrawerCustomer(row)}
            className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border border-status-success/25 bg-status-success-tint/70 text-status-success-ink hover:bg-status-success-tint text-xs font-semibold whitespace-nowrap"
          >
            <Wallet className="w-3.5 h-3.5" />
            <span>Billing Tabs</span>
          </button>
          <Link
            href={`/lab/customers/${row.id}`}
            className="inline-flex items-center px-2 py-1.5 rounded-lg border border-line bg-white text-ink-muted hover:bg-surface-subtle text-xs font-semibold"
            title="Open Customer Profile Page"
          >
            <ExternalLink className="w-3.5 h-3.5" />
          </Link>
        </div>
      ),
    },
    ...(isLabAdmin
      ? [
          {
            header: "Portal Login",
            key: "actions",
            render: (row: CustomerRow) => {
              const portalStatus = row.portal_access_status || "NOT_INVITED";
              const isManage = portalStatus === "ACTIVE" || portalStatus === "SUSPENDED";
              const isResend = portalStatus === "INVITED";
              return (
                <button
                  type="button"
                  onClick={() => openPortalModal(row)}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-primary/20 bg-status-info-tint/70 text-primary hover:bg-status-info-tint text-xs font-semibold transition-colors whitespace-nowrap"
                >
                  <Mail className="w-3.5 h-3.5" />
                  <span>
                    {isManage ? "Manage Portal" : isResend ? "Resend / Manage" : "Send Login"}
                  </span>
                </button>
              );
            },
          },
        ]
      : []),
  ];

  return (
    <LabGuard>
      <DashboardShell
        portalType="lab"
        portalTitle="Laboratory Portal"
        navItems={labNavItems}
        userFullName={user?.fullName || "Lab Staff"}
        userEmail={user?.email || ""}
        userRole="Staff"
        onLogout={logout}
      >
        <div className="space-y-6">
          {/* Header */}
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
            <div>
              <h1 className="text-2xl font-bold text-ink flex items-center gap-2">
                <Building2 className="w-7 h-7 text-primary" />
                Customer Account Directory
              </h1>
              <p className="text-xs text-ink-muted mt-1">
                Commercial client organizations, builders, government bodies, and contact persons.
              </p>
            </div>

            <button
              type="button"
              onClick={() => {
                resetForm();
                setIsModalOpen(true);
              }}
              className="flex items-center space-x-1.5 px-4 py-2.5 bg-primary text-white text-xs font-bold rounded-xl hover:bg-primary-700 min-h-[44px]"
            >
              <Plus className="w-4 h-4" />
              <span>Register Customer</span>
            </button>
          </div>

          {/* Search & Filter Bar */}
          <div className="bg-white border border-line rounded-2xl p-4 flex flex-col md:flex-row items-stretch md:items-center gap-4">
            <form onSubmit={handleSearch} className="flex-1 flex items-center gap-2">
              <div className="relative flex-1">
                <Search className="w-4 h-4 absolute left-3 top-3 text-ink-subtle" />
                <input
                  type="text"
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                  placeholder="Search customer name, code, blind index GSTIN, or mobile..."
                  className="w-full pl-9 pr-4 py-2 border border-line-strong rounded-xl text-sm min-h-[44px]"
                />
              </div>
              <button
                type="submit"
                className="px-4 py-2 bg-ink text-white text-xs font-bold rounded-xl hover:bg-ink min-h-[44px]"
              >
                Search
              </button>
            </form>

            <div className="flex items-center space-x-2">
              <Filter className="w-4 h-4 text-ink-subtle" />
              <select
                value={typeFilter}
                onChange={(e) => {
                  setTypeFilter(e.target.value);
                  setPage(1);
                }}
                className="px-3 py-2 border border-line-strong rounded-xl text-xs font-semibold text-ink-muted bg-white min-h-[44px]"
              >
                <option value="">All Customer Types</option>
                {customerTypeOptions.map((ct) => (
                  <option key={ct.code} value={ct.code}>
                    {ct.display_name}
                  </option>
                ))}
              </select>
            </div>
          </div>

          {/* Table */}
          <div className="bg-white border border-line rounded-2xl p-4">
            <DataTable
              columns={columns}
              data={customers}
              isLoading={isLoading}
              currentPage={page}
              totalPages={Math.ceil(totalCount / pageSize) || 1}
              pageSize={pageSize}
              totalItems={totalCount}
              onPageChange={setPage}
              onPageSizeChange={setPageSize}
            />
          </div>
        </div>

        {/* Modal: Register Customer */}
        {isModalOpen && (
          <div className="fixed inset-0 bg-black/50  z-50 flex items-center justify-center p-4">
            <div className="bg-white rounded-2xl max-w-2xl w-full p-6 shadow-xl space-y-4 max-h-[90vh] overflow-y-auto">
              <h3 className="text-lg font-bold text-ink flex items-center gap-2">
                <Building2 className="w-5 h-5 text-primary" />
                Register Commercial Customer Account
              </h3>

              {duplicateWarning && (
                <div className="bg-status-warning-tint border border-signal-yellow/50 rounded-xl p-3 space-y-2.5 text-xs text-status-warning-ink">
                  <div className="flex items-start space-x-2">
                    <AlertTriangle className="w-4 h-4 text-status-warning-ink flex-shrink-0 mt-0.5" />
                    <span>{duplicateWarning}</span>
                  </div>
                  <label className="flex items-center gap-2 font-semibold cursor-pointer">
                    <input
                      type="checkbox"
                      checked={overrideDuplicate}
                      onChange={(e) => setOverrideDuplicate(e.target.checked)}
                      className="rounded border-signal-yellow text-status-warning-ink focus:ring-signal-yellow"
                    />
                    <span>Create anyway (confirm not a duplicate)</span>
                  </label>
                  {overrideDuplicate && (
                    <input
                      type="text"
                      value={overrideJustification}
                      onChange={(e) => setOverrideJustification(e.target.value)}
                      minLength={5}
                      required
                      placeholder="Reason to override (min 5 chars, e.g. Distinct subsidiary account)"
                      className="w-full px-3 py-2 bg-white border border-signal-yellow/50 rounded-lg text-xs text-ink"
                    />
                  )}
                </div>
              )}

              <form onSubmit={handleCreateCustomer} className="space-y-4 pt-2">
                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                  <div>
                    <label className="block text-xs font-semibold text-ink-muted uppercase mb-1">
                      Customer Name *
                    </label>
                    <input
                      type="text"
                      value={customerName}
                      onChange={(e) => setCustomerName(e.target.value)}
                      onBlur={checkDuplicates}
                      placeholder="e.g. Rajesh Sharma"
                      className="w-full px-3 py-2 border border-line-strong rounded-xl text-sm min-h-[44px]"
                      required
                    />
                  </div>

                  <div>
                    <div className="flex items-center justify-between mb-1">
                      <label className="block text-xs font-semibold text-ink-muted uppercase">
                        Organization Name
                      </label>
                      <span className="text-[11px] text-ink-subtle">Optional</span>
                    </div>
                    <input
                      type="text"
                      value={organizationName}
                      onChange={(e) => setOrganizationName(e.target.value)}
                      onBlur={checkDuplicates}
                      placeholder="e.g. Apex Infrastructure & Construction Ltd"
                      className="w-full px-3 py-2 border border-line-strong rounded-xl text-sm min-h-[44px]"
                    />
                  </div>

                  <div>
                    <label className="block text-xs font-semibold text-ink-muted uppercase mb-1">
                      Customer Type
                    </label>
                    <select
                      value={customerType}
                      onChange={(e) => setCustomerType(e.target.value)}
                      className="w-full px-3 py-2.5 border border-line-strong rounded-xl text-sm min-h-[44px]"
                    >
                      {customerTypeOptions.length === 0 ? (
                        <option value="">Loading customer types...</option>
                      ) : (
                        customerTypeOptions.map((ct) => (
                          <option key={ct.code} value={ct.code}>
                            {ct.display_name}
                          </option>
                        ))
                      )}
                    </select>
                  </div>

                  <div>
                    <label className="block text-xs font-semibold text-ink-muted uppercase mb-1">
                      Category
                    </label>
                    <select
                      value={category}
                      onChange={(e) => setCategory(e.target.value)}
                      className="w-full px-3 py-2.5 border border-line-strong rounded-xl text-sm min-h-[44px]"
                    >
                      {customerCategoryOptions.length === 0 ? (
                        <option value="">Loading categories...</option>
                      ) : (
                        customerCategoryOptions.map((cat) => (
                          <option key={cat.code} value={cat.code}>
                            {cat.display_name}
                          </option>
                        ))
                      )}
                    </select>
                  </div>

                  <div>
                    <label className="block text-xs font-semibold text-ink-muted uppercase mb-1">
                      GSTIN (15 Digits)
                    </label>
                    <input
                      type="text"
                      value={gstin}
                      onChange={(e) => setGstin(e.target.value.toUpperCase())}
                      onBlur={checkDuplicates}
                      placeholder="e.g. 27AABCU9603R1ZM"
                      className="w-full px-3 py-2 border border-line-strong rounded-xl text-sm font-mono uppercase min-h-[44px]"
                    />
                  </div>

                  <div>
                    <label className="block text-xs font-semibold text-ink-muted uppercase mb-1">
                      PAN (10 Digits)
                    </label>
                    <input
                      type="text"
                      value={pan}
                      onChange={(e) => setPan(e.target.value.toUpperCase())}
                      placeholder="e.g. AABCU9603R"
                      className="w-full px-3 py-2 border border-line-strong rounded-xl text-sm font-mono uppercase min-h-[44px]"
                    />
                  </div>

                  <div>
                    <label className="block text-xs font-semibold text-ink-muted uppercase mb-1">
                      Primary Mobile Number
                    </label>
                    <input
                      type="tel"
                      value={mobile}
                      onChange={(e) => setMobile(e.target.value)}
                      onBlur={checkDuplicates}
                      placeholder="+91 9876543210"
                      className="w-full px-3 py-2 border border-line-strong rounded-xl text-sm min-h-[44px]"
                    />
                  </div>

                  <div>
                    <label className="block text-xs font-semibold text-ink-muted uppercase mb-1">
                      Billing Email
                    </label>
                    <input
                      type="email"
                      value={email}
                      onChange={(e) => setEmail(e.target.value)}
                      placeholder="billing@customer.com"
                      className="w-full px-3 py-2 border border-line-strong rounded-xl text-sm min-h-[44px]"
                    />
                  </div>

                  <div className="md:col-span-2">
                    <label className="block text-xs font-semibold text-ink-muted uppercase mb-1">
                      Billing Address
                    </label>
                    <textarea
                      rows={2}
                      value={billingAddress}
                      onChange={(e) => setBillingAddress(e.target.value)}
                      placeholder="Street address, Industrial area, Pincode"
                      className="w-full px-3 py-2 border border-line-strong rounded-xl text-sm"
                    />
                  </div>

                  <div>
                    <label className="block text-xs font-semibold text-ink-muted uppercase mb-1">
                      City
                    </label>
                    <input
                      type="text"
                      value={city}
                      onChange={(e) => setCity(e.target.value)}
                      placeholder="e.g. Bengaluru"
                      className="w-full px-3 py-2 border border-line-strong rounded-xl text-sm min-h-[44px]"
                    />
                  </div>

                  <div>
                    <label className="block text-xs font-semibold text-ink-muted uppercase mb-1">
                      State
                    </label>
                    <input
                      type="text"
                      value={state}
                      onChange={(e) => setState(e.target.value)}
                      placeholder="e.g. Karnataka"
                      className="w-full px-3 py-2 border border-line-strong rounded-xl text-sm min-h-[44px]"
                    />
                  </div>
                </div>

                {isLabAdmin && (
                  <div className="rounded-xl border border-primary/15 bg-status-info-tint/70 p-3.5">
                    <label className="flex items-start gap-2.5 cursor-pointer">
                      <input
                        type="checkbox"
                        checked={sendPortalInvite}
                        disabled={!email.trim()}
                        onChange={(e) => setSendPortalInvite(e.target.checked)}
                        className="mt-0.5 rounded border-line-strong text-primary focus:ring-primary/15"
                      />
                      <span className="text-xs leading-relaxed text-ink-muted">
                        <span className="font-semibold text-ink block">
                          Send Customer Portal login invitation after saving
                        </span>
                        {email.trim()
                          ? "Dispatches a single-use cryptographic link (72h expiry) to the Billing Email so the customer can set their own password securely."
                          : "Enter a Billing Email above to automatically dispatch a Customer Portal password-setup link."}
                      </span>
                    </label>
                  </div>
                )}

                <div className="flex items-center justify-end space-x-3 pt-4 border-t">
                  <button
                    type="button"
                    onClick={() => setIsModalOpen(false)}
                    className="px-4 py-2 border border-line-strong text-ink-muted rounded-xl text-xs font-semibold hover:bg-surface-subtle min-h-[44px]"
                  >
                    Cancel
                  </button>
                  <button
                    type="submit"
                    disabled={isSaving}
                    className="px-5 py-2 bg-primary text-white rounded-xl text-xs font-bold hover:bg-primary-700 min-h-[44px]"
                  >
                    {isSaving ? "Registering..." : "Create Customer Account"}
                  </button>
                </div>
              </form>
            </div>
          </div>
        )}

        {/* Modal: Send / Manage Customer Portal Login */}
        {isLabAdmin && portalModalCustomer && (
          <div className="fixed inset-0 bg-black/50  z-50 flex items-center justify-center p-4">
            <div className="bg-white rounded-2xl max-w-2xl w-full p-6 shadow-xl space-y-5 max-h-[92vh] overflow-y-auto">
              <div className="flex items-start justify-between gap-4 border-b border-line pb-4">
                <div>
                  <h3 className="text-lg font-bold text-ink flex items-center gap-2">
                    <KeyRound className="w-5 h-5 text-primary" />
                    Customer Portal Login Access
                  </h3>
                  <p className="text-xs text-ink-muted mt-0.5">
                    {portalModalCustomer.name} •{" "}
                    <span className="font-mono font-semibold text-primary">
                      {portalModalCustomer.customer_code}
                    </span>
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => setPortalModalCustomer(null)}
                  className="px-2.5 py-1 rounded-lg text-xs font-semibold text-ink-muted hover:bg-surface-muted/80 hover:text-ink-muted"
                >
                  Close
                </button>
              </div>

              <div className="rounded-xl border border-status-success/25 bg-status-success-tint/70 p-3.5 flex items-start gap-2.5 text-xs text-status-success-ink">
                <ShieldCheck className="w-4 h-4 text-status-success shrink-0 mt-0.5" />
                <div>
                  <span className="font-semibold">
                    Single-Use Password-Setup Link (No Plaintext Email Passwords):
                  </span>{" "}
                  Customers receive an email with a SHA-256 single-use activation link to create
                  their own password stored with Argon2id hashing.
                </div>
              </div>

              {isLoadingPortal ? (
                <div className="py-8 flex items-center justify-center gap-2 text-xs text-ink-muted">
                  <RefreshCw className="w-4 h-4 animate-spin text-primary" />
                  Loading customer portal state...
                </div>
              ) : (
                <>
                  {portalState?.accounts && portalState.accounts.length > 0 && (
                    <div className="rounded-xl border border-line bg-canvas/80 p-4 space-y-3">
                      {(() => {
                        const acc = portalState.accounts[0];
                        if (!acc) return null;
                        return (
                          <>
                            <div className="flex flex-wrap items-center justify-between gap-2">
                              <div>
                                <div className="text-xs font-bold text-ink">
                                  {acc.contact_name}{" "}
                                  <span className="font-normal text-ink-muted">({acc.email})</span>
                                </div>
                                <div className="text-[11px] text-ink-muted mt-0.5">
                                  {acc.activated_at
                                    ? `Activated: ${new Date(acc.activated_at).toLocaleString()}`
                                    : "Awaiting customer password setup"}
                                  {acc.last_login_at
                                    ? ` • Last login: ${new Date(
                                        acc.last_login_at
                                      ).toLocaleString()}`
                                    : ""}
                                </div>
                              </div>
                              <StatusBadge status={acc.status} size="sm" />
                            </div>

                            {acc.latest_invitation && (
                              <div className="text-[11px] text-ink-muted bg-white border border-line rounded-lg px-3 py-2 flex flex-wrap items-center justify-between gap-2">
                                <span>
                                  Latest Invite:{" "}
                                  <strong className="text-ink">
                                    {acc.latest_invitation.invitation_type}
                                  </strong>{" "}
                                  ({acc.latest_invitation.status})
                                </span>
                                <span>
                                  Expires:{" "}
                                  {new Date(acc.latest_invitation.expires_at).toLocaleString()}
                                </span>
                              </div>
                            )}

                            <div className="flex flex-wrap items-center gap-2 pt-1">
                              {(acc.status === "ACTIVE" || acc.status === "INVITED") && (
                                <button
                                  type="button"
                                  disabled={isUpdatingPortalStatus}
                                  onClick={() => handleUpdatePortalStatus("suspend")}
                                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-signal-yellow/50 bg-status-warning-tint text-status-warning-ink hover:bg-status-warning-tint text-xs font-semibold disabled:opacity-60"
                                >
                                  <ShieldAlert className="w-3.5 h-3.5" />
                                  Suspend Login
                                </button>
                              )}
                              {(acc.status === "SUSPENDED" || acc.status === "REVOKED") && (
                                <button
                                  type="button"
                                  disabled={isUpdatingPortalStatus}
                                  onClick={() => handleUpdatePortalStatus("reactivate")}
                                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-status-success/35 bg-status-success-tint text-status-success-ink hover:bg-status-success-tint text-xs font-semibold disabled:opacity-60"
                                >
                                  <ShieldCheck className="w-3.5 h-3.5" />
                                  Reactivate Login
                                </button>
                              )}
                              {acc.status !== "REVOKED" && (
                                <button
                                  type="button"
                                  disabled={isUpdatingPortalStatus}
                                  onClick={() => handleUpdatePortalStatus("revoke")}
                                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-status-error/25 bg-status-error-tint text-status-error-ink hover:bg-status-error-tint text-xs font-semibold disabled:opacity-60"
                                >
                                  <ShieldOff className="w-3.5 h-3.5" />
                                  Revoke Access
                                </button>
                              )}
                            </div>
                          </>
                        );
                      })()}
                    </div>
                  )}

                  <form onSubmit={handleSendPortalInvite} className="space-y-3">
                    <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                      <div>
                        <label className="block text-xs font-semibold text-ink-muted uppercase mb-1">
                          Customer Login Email <span className="text-status-error">*</span>
                        </label>
                        <input
                          type="email"
                          required
                          value={portalEmail}
                          onChange={(e) => setPortalEmail(e.target.value)}
                          placeholder="client@company.com"
                          className="w-full px-3 py-2 border border-line-strong rounded-xl text-sm min-h-[42px]"
                        />
                      </div>

                      <div>
                        <label className="block text-xs font-semibold text-ink-muted uppercase mb-1">
                          Contact Name
                        </label>
                        <input
                          type="text"
                          value={portalContactName}
                          onChange={(e) => setPortalContactName(e.target.value)}
                          placeholder="Primary customer contact"
                          className="w-full px-3 py-2 border border-line-strong rounded-xl text-sm min-h-[42px]"
                        />
                      </div>

                      <div>
                        <label className="block text-xs font-semibold text-ink-muted uppercase mb-1">
                          Invitation Purpose
                        </label>
                        <select
                          value={portalInvitationType}
                          onChange={(e) =>
                            setPortalInvitationType(
                              e.target.value as "ONBOARDING" | "PASSWORD_RESET"
                            )
                          }
                          className="w-full px-3 py-2 border border-line-strong rounded-xl text-sm bg-white min-h-[42px]"
                        >
                          <option value="ONBOARDING">Initial Login & Set Password</option>
                          <option value="PASSWORD_RESET">Password Reset Setup Link</option>
                        </select>
                      </div>

                      <div>
                        <label className="block text-xs font-semibold text-ink-muted uppercase mb-1">
                          Link Validity
                        </label>
                        <select
                          value={portalExpiresHours}
                          onChange={(e) => setPortalExpiresHours(Number(e.target.value))}
                          className="w-full px-3 py-2 border border-line-strong rounded-xl text-sm bg-white min-h-[42px]"
                        >
                          <option value={24}>24 Hours</option>
                          <option value={72}>72 Hours (Recommended)</option>
                          <option value={168}>7 Days</option>
                        </select>
                      </div>
                    </div>

                    <div>
                      <label className="block text-xs font-semibold text-ink-muted uppercase mb-1">
                        Optional Message to Customer
                      </label>
                      <textarea
                        rows={2}
                        value={portalPersonalMessage}
                        onChange={(e) => setPortalPersonalMessage(e.target.value)}
                        placeholder="Welcome to our Customer Portal — use this link to set up your password and track sample progress."
                        className="w-full px-3 py-2 border border-line-strong rounded-xl text-sm"
                      />
                    </div>

                    <div className="flex items-center justify-end gap-2 pt-2">
                      <button
                        type="button"
                        onClick={() => setPortalModalCustomer(null)}
                        className="px-4 py-2 border border-line-strong text-ink-muted rounded-xl text-xs font-semibold hover:bg-surface-subtle min-h-[42px]"
                      >
                        Cancel
                      </button>
                      <button
                        type="submit"
                        disabled={isSendingInvite}
                        className="inline-flex items-center gap-2 px-5 py-2 bg-primary text-white rounded-xl text-xs font-bold hover:bg-primary-700 min-h-[42px] disabled:opacity-60"
                      >
                        <Mail className="w-4 h-4" />
                        <span>
                          {isSendingInvite
                            ? "Dispatching Setup Link..."
                            : portalState?.accounts?.length
                              ? "Send New Setup Link"
                              : "Send Login Request"}
                        </span>
                      </button>
                    </div>
                  </form>

                  {latestInviteResult && (
                    <div
                      className={`rounded-xl border p-4 space-y-2.5 ${
                        latestInviteResult.email_sent
                          ? "border-status-success/25 bg-status-success-tint/60"
                          : "border-signal-yellow/40 bg-status-warning-tint/80"
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-xs font-bold text-ink">
                          {latestInviteResult.email_sent
                            ? `Setup email dispatched to ${latestInviteResult.email}`
                            : "Setup link generated (SMTP unavailable — copy & share link directly)"}
                        </span>
                        <span className="text-[10px] font-mono text-ink-muted">
                          Expires {new Date(latestInviteResult.expires_at).toLocaleString()}
                        </span>
                      </div>

                      {!latestInviteResult.email_sent && latestInviteResult.email_error && (
                        <p className="text-[11px] text-status-warning-ink">
                          SMTP note: {latestInviteResult.email_error}
                        </p>
                      )}

                      <div className="flex items-center gap-2">
                        <input
                          type="text"
                          readOnly
                          value={latestInviteResult.activation_url}
                          className="flex-1 px-3 py-2 bg-white border border-line-strong rounded-lg font-mono text-xs text-ink-muted"
                        />
                        <button
                          type="button"
                          onClick={handleCopyActivationUrl}
                          className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border border-line-strong bg-white hover:bg-surface-subtle text-xs font-semibold text-ink-muted"
                        >
                          {copiedLink ? (
                            <>
                              <Check className="w-3.5 h-3.5 text-status-success" />
                              Copied
                            </>
                          ) : (
                            <>
                              <Copy className="w-3.5 h-3.5" />
                              Copy
                            </>
                          )}
                        </button>
                        <a
                          href={latestInviteResult.activation_url}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg bg-ink hover:bg-ink text-xs font-semibold text-white"
                        >
                          <span>Open</span>
                          <ExternalLink className="w-3.5 h-3.5" />
                        </a>
                      </div>
                    </div>
                  )}
                </>
              )}
            </div>
          </div>
        )}

        {/* Modal: Customer Billing, Invoices, Payments, Ledger & Credit Tabs */}
        {billingDrawerCustomer && (
          <div className="fixed inset-0 bg-black/50  z-50 flex items-center justify-center p-4">
            <div className="bg-white rounded-2xl max-w-5xl w-full p-6 shadow-xl space-y-4 max-h-[90vh] overflow-y-auto">
              <div className="flex items-center justify-between border-b border-line pb-3">
                <div>
                  <h3 className="text-lg font-bold text-ink">
                    {billingDrawerCustomer.customer_code} — {billingDrawerCustomer.name}
                  </h3>
                  <p className="text-xs text-ink-muted">
                    Invoices, Payments, Authoritative Ledger Statement &amp; Credit Controls
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => setBillingDrawerCustomer(null)}
                  className="px-3 py-1.5 rounded-lg border border-line-strong text-xs font-semibold text-ink-muted hover:bg-surface-subtle"
                >
                  Close
                </button>
              </div>
              <CustomerBillingTabs customerId={billingDrawerCustomer.id} />
            </div>
          </div>
        )}
      </DashboardShell>
    </LabGuard>
  );
}
