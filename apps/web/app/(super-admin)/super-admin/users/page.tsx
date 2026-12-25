"use client";

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  CalendarCheck,
  Clock,
  FlaskConical,
  Globe,
  Laptop,
  Mail,
  MessageCircle,
  Monitor,
  RefreshCw,
  Search,
  Smartphone,
  Tablet,
  Trash2,
} from "lucide-react";
import { api } from "@/services/api";
import { useSuperAdminAuth } from "@/modules/auth/SuperAdminAuthProvider";
import { SuperAdminGuard } from "@/modules/auth/SuperAdminGuard";
import { DashboardShell } from "@/components/layout/DashboardShell";
import { superAdminNavItems } from "@/modules/super-admin/navigation";
import { DataTable, type Column } from "@/components/ui/DataTable";
import { ConfirmationDialog } from "@/components/ui/ConfirmationDialog";
import { useToast } from "@/components/ui/Toast";
import type { DemoBookingLeadItem } from "@lims/shared-types";

export default function DemoLeadsPage() {
  const { admin, logout } = useSuperAdminAuth();
  const { success: toastSuccess, error: toastError } = useToast();

  // Leads Pagination & Filtering
  const [leadsPage, setLeadsPage] = useState(1);
  const [leadsPageSize, setLeadsPageSize] = useState(10);
  const [leadStatusFilter, setLeadStatusFilter] = useState<string>("ALL");
  const [leadSearchQuery, setLeadSearchQuery] = useState("");

  // Action Target
  const [deleteLeadTarget, setDeleteLeadTarget] = useState<DemoBookingLeadItem | null>(null);

  // Fetch Demo Booking Leads
  const {
    data: leadsData,
    isLoading: isLeadsLoading,
    refetch: refetchLeads,
    isFetching: isLeadsFetching,
  } = useQuery({
    queryKey: [
      "super-admin",
      "demo-leads",
      {
        page: leadsPage,
        pageSize: leadsPageSize,
        status: leadStatusFilter,
        search: leadSearchQuery,
      },
    ],
    queryFn: () =>
      api.getDemoLeads({
        page: leadsPage,
        page_size: leadsPageSize,
        status: leadStatusFilter,
        search: leadSearchQuery.trim() || undefined,
      }),
  });

  // Lead status update handler
  const handleUpdateLeadStatus = async (leadId: string, newStatus: string) => {
    try {
      await api.updateDemoLeadStatus(leadId, newStatus);
      toastSuccess("Status Updated", `Lead status changed to ${newStatus}.`);
      refetchLeads();
    } catch (err: any) {
      toastError("Update Failed", err?.message || "Could not update lead status.");
    }
  };

  // Lead delete handler
  const handleDeleteLeadConfirm = async () => {
    if (!deleteLeadTarget) return;
    try {
      await api.deleteDemoLead(deleteLeadTarget.id);
      toastSuccess("Lead Deleted", `Removed inquiry for ${deleteLeadTarget.full_name}.`);
      refetchLeads();
    } catch (err: any) {
      toastError("Delete Failed", err?.message || "Could not delete lead.");
    } finally {
      setDeleteLeadTarget(null);
    }
  };

  // Status Badge Helper
  const renderStatusBadge = (status: string) => {
    const config: Record<string, { bg: string; text: string; border: string }> = {
      NEW: { bg: "bg-primary/10", text: "text-primary", border: "border-primary/30" },
      SCHEDULED: {
        bg: "bg-status-success/10",
        text: "text-status-success",
        border: "border-status-success/30",
      },
      CONTACTED: { bg: "bg-surface-muted", text: "text-ink", border: "border-line-strong/30" },
      CONVERTED: {
        bg: "bg-status-success/20",
        text: "text-status-success",
        border: "border-status-success/40",
      },
      ARCHIVED: { bg: "bg-surface-muted", text: "text-ink-subtle", border: "border-line" },
    };
    const c = config[status] ?? config.NEW!;
    return (
      <span
        className={`inline-flex items-center px-2 py-0.5 rounded-full text-2xs font-bold border ${c.bg} ${c.text} ${c.border}`}
      >
        {status}
      </span>
    );
  };

  // Device Category Badge Helper
  const renderDeviceBadge = (deviceType?: string | null) => {
    const type = (deviceType || "PC / Desktop").toLowerCase();
    if (type.includes("phone") || type.includes("mobile")) {
      return (
        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-2xs font-semibold bg-status-success-tint text-status-success-ink border border-status-success/25">
          <Smartphone className="w-3 h-3 text-status-success" />
          Mobile Phone
        </span>
      );
    }
    if (type.includes("tablet") || type.includes("ipad")) {
      return (
        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-2xs font-semibold bg-status-info-tint text-primary border border-primary/20">
          <Tablet className="w-3 h-3 text-primary" />
          Tablet
        </span>
      );
    }
    if (type.includes("laptop")) {
      return (
        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-2xs font-semibold bg-status-info-tint text-primary border border-primary/20">
          <Laptop className="w-3 h-3 text-primary" />
          Laptop
        </span>
      );
    }
    return (
      <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-2xs font-semibold bg-surface-muted text-ink border border-line-strong/30">
        <Monitor className="w-3 h-3 text-primary" />
        PC / Desktop
      </span>
    );
  };

  // Columns Configuration for Live Demo Requests
  const leadColumns: Column<DemoBookingLeadItem>[] = [
    {
      key: "contact",
      header: "Lead Contact",
      render: (lead: DemoBookingLeadItem) => {
        // WhatsApp link helper: cleans digits and appends Indian country code 91 if 10-digit number
        const digits = lead.phone.replace(/\D/g, "");
        const formattedPhone = digits.length === 10 ? `91${digits}` : digits;
        const waMessage = encodeURIComponent(
          `Hi ${lead.full_name}, reaching out from Imperium LIMS regarding your live demo walkthrough inquiry for ${lead.lab_name}.`
        );
        const waUrl = `https://wa.me/${formattedPhone}?text=${waMessage}`;

        // Gmail web compose URL with pre-filled subject
        const gmailSubject = encodeURIComponent(
          `Imperium LIMS — Live Demo Walkthrough for ${lead.lab_name}`
        );
        const gmailUrl = `https://mail.google.com/mail/?view=cm&fs=1&to=${encodeURIComponent(
          lead.email
        )}&su=${gmailSubject}`;

        return (
          <div className="space-y-1">
            <div className="font-bold text-xs text-ink">{lead.full_name}</div>
            <div className="flex items-center gap-1.5 text-2xs text-ink-subtle">
              <Mail className="w-3 h-3 text-primary" />
              <a
                href={gmailUrl}
                target="_blank"
                rel="noopener noreferrer"
                title="Compose email in Gmail (Web)"
                className="hover:text-primary hover:underline"
              >
                {lead.email}
              </a>
            </div>
            <div className="flex items-center gap-1.5 text-2xs text-ink-subtle">
              <MessageCircle className="w-3 h-3 text-status-success" />
              <a
                href={waUrl}
                target="_blank"
                rel="noopener noreferrer"
                title="Send WhatsApp message"
                className="hover:text-status-success hover:underline"
              >
                {lead.phone}
              </a>
            </div>
          </div>
        );
      },
    },
    {
      key: "lab",
      header: "Laboratory / Center",
      render: (lead: DemoBookingLeadItem) => (
        <div className="space-y-0.5">
          <div className="font-semibold text-xs text-ink flex items-center gap-1.5">
            <FlaskConical className="w-3.5 h-3.5 text-primary" />
            {lead.lab_name}
          </div>
          <div className="text-2xs text-ink-subtle">
            Role: <span className="font-medium text-ink">{lead.role_designation}</span>
          </div>
          <div className="text-2xs text-ink-subtle">
            Volume: <span className="font-medium text-ink">{lead.daily_test_volume}</span>
          </div>
        </div>
      ),
    },
    {
      key: "walkthrough",
      header: "Preferred Walkthrough",
      render: (lead: DemoBookingLeadItem) => (
        <div className="space-y-0.5 text-2xs">
          <div className="flex items-center gap-1 text-ink font-semibold">
            <CalendarCheck className="w-3 h-3 text-primary" />
            {lead.preferred_date || "Flexible / Any Day"}
          </div>
          <div className="flex items-center gap-1 text-ink-subtle">
            <Clock className="w-3 h-3 text-ink-subtle" />
            {lead.preferred_time_slot || "Any convenient time"}
          </div>
          {lead.specific_needs && (
            <div
              className="text-2xs text-ink-subtle italic max-w-xs truncate"
              title={lead.specific_needs}
            >
              &quot;{lead.specific_needs}&quot;
            </div>
          )}
        </div>
      ),
    },
    {
      key: "source",
      header: "Source",
      render: (lead: DemoBookingLeadItem) => (
        <div className="space-y-1">
          <div>{renderDeviceBadge(lead.device_type)}</div>
          <div className="text-2xs text-ink-subtle flex items-center gap-1 font-medium">
            <span className="text-ink">{lead.screen_resolution || "1920 × 1080"}</span>
          </div>
          <div className="text-2xs text-ink-subtle flex items-center gap-1 font-mono">
            <Globe className="w-3 h-3 text-primary" />
            <span>{lead.ip_address || "127.0.0.1"}</span>
          </div>
        </div>
      ),
    },
    {
      key: "status",
      header: "Status",
      render: (lead: DemoBookingLeadItem) => (
        <div className="space-y-1">
          <div>{renderStatusBadge(lead.status)}</div>
          <select
            value={lead.status}
            onChange={(e) => handleUpdateLeadStatus(lead.id, e.target.value)}
            className="text-2xs px-1.5 py-0.5 rounded border border-line bg-white text-ink focus:outline-none focus:border-primary"
          >
            <option value="NEW">Set NEW</option>
            <option value="CONTACTED">Set CONTACTED</option>
            <option value="SCHEDULED">Set SCHEDULED</option>
            <option value="CONVERTED">Set CONVERTED</option>
            <option value="ARCHIVED">Set ARCHIVED</option>
          </select>
        </div>
      ),
    },
    {
      key: "date",
      header: "Inquiry Date",
      render: (lead: DemoBookingLeadItem) => (
        <div className="text-2xs text-ink-subtle">
          {new Date(lead.created_at).toLocaleDateString("en-IN", {
            day: "2-digit",
            month: "short",
            year: "numeric",
          })}
          <div className="text-[10px]">
            {new Date(lead.created_at).toLocaleTimeString("en-IN", {
              hour: "2-digit",
              minute: "2-digit",
            })}
          </div>
        </div>
      ),
    },
    {
      key: "action",
      header: "Action",
      render: (lead: DemoBookingLeadItem) => (
        <button
          onClick={() => setDeleteLeadTarget(lead)}
          className="p-1.5 rounded-lg text-ink-subtle hover:text-status-error hover:bg-status-error/10 transition"
          title="Delete Inquiry"
        >
          <Trash2 className="w-3.5 h-3.5" />
        </button>
      ),
    },
  ];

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
          {/* Page Header */}
          <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
            <div>
              <div className="flex items-center gap-2">
                <span className="px-2.5 py-0.5 rounded-full text-[11px] font-semibold bg-surface-muted text-primary border border-line">
                  Inbound Growth &amp; Client Inquiries
                </span>
              </div>
              <h1 className="text-2xl font-bold tracking-tight text-ink mt-1">
                Live Demo Leads &amp; Inquiries
              </h1>
              <p className="text-sm text-ink-subtle mt-0.5">
                Manage prospective client walkthrough requests captured directly from the platform
                landing page.
              </p>
            </div>

            <div className="flex items-center gap-3">
              <button
                onClick={() => refetchLeads()}
                disabled={isLeadsFetching}
                className="inline-flex items-center gap-2 px-3.5 py-2 rounded-xl text-xs font-semibold text-ink bg-white border border-line hover:bg-surface-muted  transition-colors disabled:opacity-50"
              >
                <RefreshCw
                  className={`w-3.5 h-3.5 ${
                    isLeadsFetching ? "animate-spin text-primary" : "text-ink-subtle"
                  }`}
                />
                <span>Refresh</span>
              </button>
            </div>
          </div>

          {/* Quick Metrics */}
          <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
            <div className="p-4 rounded-xl border border-line bg-white ">
              <span className="text-xs font-semibold text-ink-subtle">Total Demo Inquiries</span>
              <p className="text-2xl font-bold text-ink mt-1">{leadsData?.total || 0}</p>
            </div>
            <div className="p-4 rounded-xl border border-line bg-white ">
              <span className="text-xs font-semibold text-primary">New Leads</span>
              <p className="text-2xl font-bold text-primary mt-1">
                {leadsData?.items.filter((l) => l.status === "NEW").length || 0}
              </p>
            </div>
            <div className="p-4 rounded-xl border border-line bg-white ">
              <span className="text-xs font-semibold text-status-success">
                Scheduled Walkthroughs
              </span>
              <p className="text-2xl font-bold text-status-success mt-1">
                {leadsData?.items.filter((l) => l.status === "SCHEDULED").length || 0}
              </p>
            </div>
            <div className="p-4 rounded-xl border border-line bg-white ">
              <span className="text-xs font-semibold text-ink-subtle">Contacted / Converted</span>
              <p className="text-2xl font-bold text-ink mt-1">
                {leadsData?.items.filter(
                  (l) => l.status === "CONTACTED" || l.status === "CONVERTED"
                ).length || 0}
              </p>
            </div>
          </div>

          {/* Table Container */}
          <div className="space-y-4">
            {/* Filter & Search Bar */}
            <div className="flex flex-col sm:flex-row items-stretch sm:items-center justify-between gap-3">
              <div className="relative flex-1 max-w-md">
                <Search className="w-4 h-4 text-ink-subtle absolute left-3 top-1/2 -translate-y-1/2" />
                <input
                  type="text"
                  placeholder="Search by name, email, phone, or laboratory..."
                  value={leadSearchQuery}
                  onChange={(e) => {
                    setLeadSearchQuery(e.target.value);
                    setLeadsPage(1);
                  }}
                  className="w-full pl-9 pr-4 py-2 rounded-xl border border-line bg-white text-xs text-ink placeholder:text-ink-subtle focus:outline-none focus:border-primary"
                />
              </div>

              <div className="flex items-center gap-2">
                <span className="text-xs font-semibold text-ink-subtle">Filter Status:</span>
                <select
                  value={leadStatusFilter}
                  onChange={(e) => {
                    setLeadStatusFilter(e.target.value);
                    setLeadsPage(1);
                  }}
                  className="px-3 py-2 rounded-xl border border-line bg-white text-xs text-ink focus:outline-none focus:border-primary"
                >
                  <option value="ALL">All Statuses</option>
                  <option value="NEW">NEW</option>
                  <option value="CONTACTED">CONTACTED</option>
                  <option value="SCHEDULED">SCHEDULED</option>
                  <option value="CONVERTED">CONVERTED</option>
                  <option value="ARCHIVED">ARCHIVED</option>
                </select>
              </div>
            </div>

            {/* Table */}
            <DataTable
              columns={leadColumns}
              data={leadsData?.items || []}
              isLoading={isLeadsLoading}
              totalItems={leadsData?.total || 0}
              currentPage={leadsPage}
              pageSize={leadsPageSize}
              onPageChange={setLeadsPage}
              onPageSizeChange={setLeadsPageSize}
              emptyTitle="No live demo requests found"
              emptyDescription="No leads matching your current search or status filters."
            />
          </div>
        </div>

        {/* Delete Confirmation Dialog */}
        <ConfirmationDialog
          isOpen={!!deleteLeadTarget}
          title="Delete Demo Lead"
          description={`Are you sure you want to permanently delete the demo inquiry from "${deleteLeadTarget?.full_name}" (${deleteLeadTarget?.lab_name})? This action cannot be undone.`}
          confirmText="Delete Lead"
          variant="danger"
          onConfirm={handleDeleteLeadConfirm}
          onClose={() => setDeleteLeadTarget(null)}
        />
      </DashboardShell>
    </SuperAdminGuard>
  );
}
