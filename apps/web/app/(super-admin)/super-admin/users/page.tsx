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
      NEW: { bg: "bg-[#003EED]/10", text: "text-[#003EED]", border: "border-[#003EED]/30" },
      SCHEDULED: { bg: "bg-[#10B981]/10", text: "text-[#10B981]", border: "border-[#10B981]/30" },
      CONTACTED: { bg: "bg-[#EDF0F3]", text: "text-[#0E0E0F]", border: "border-[#8794A2]/30" },
      CONVERTED: { bg: "bg-[#10B981]/20", text: "text-[#10B981]", border: "border-[#10B981]/40" },
      ARCHIVED: { bg: "bg-[#EDF0F3]", text: "text-[#8794A2]", border: "border-[#EDF0F3]" },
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
        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-2xs font-semibold bg-emerald-50 text-emerald-700 border border-emerald-200">
          <Smartphone className="w-3 h-3 text-emerald-600" />
          Mobile Phone
        </span>
      );
    }
    if (type.includes("tablet") || type.includes("ipad")) {
      return (
        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-2xs font-semibold bg-indigo-50 text-indigo-700 border border-indigo-200">
          <Tablet className="w-3 h-3 text-indigo-600" />
          Tablet
        </span>
      );
    }
    if (type.includes("laptop")) {
      return (
        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-2xs font-semibold bg-blue-50 text-blue-700 border border-blue-200">
          <Laptop className="w-3 h-3 text-blue-600" />
          Laptop
        </span>
      );
    }
    return (
      <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-2xs font-semibold bg-[#EDF0F3] text-[#0E0E0F] border border-[#8794A2]/30">
        <Monitor className="w-3 h-3 text-[#003EED]" />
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
            <div className="font-bold text-xs text-[#0E0E0F]">{lead.full_name}</div>
            <div className="flex items-center gap-1.5 text-2xs text-[#8794A2]">
              <Mail className="w-3 h-3 text-[#003EED]" />
              <a
                href={gmailUrl}
                target="_blank"
                rel="noopener noreferrer"
                title="Compose email in Gmail (Web)"
                className="hover:text-[#003EED] hover:underline"
              >
                {lead.email}
              </a>
            </div>
            <div className="flex items-center gap-1.5 text-2xs text-[#8794A2]">
              <MessageCircle className="w-3 h-3 text-[#10B981]" />
              <a
                href={waUrl}
                target="_blank"
                rel="noopener noreferrer"
                title="Send WhatsApp message"
                className="hover:text-[#10B981] hover:underline"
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
          <div className="font-semibold text-xs text-[#0E0E0F] flex items-center gap-1.5">
            <FlaskConical className="w-3.5 h-3.5 text-[#003EED]" />
            {lead.lab_name}
          </div>
          <div className="text-2xs text-[#8794A2]">
            Role: <span className="font-medium text-[#0E0E0F]">{lead.role_designation}</span>
          </div>
          <div className="text-2xs text-[#8794A2]">
            Volume: <span className="font-medium text-[#0E0E0F]">{lead.daily_test_volume}</span>
          </div>
        </div>
      ),
    },
    {
      key: "walkthrough",
      header: "Preferred Walkthrough",
      render: (lead: DemoBookingLeadItem) => (
        <div className="space-y-0.5 text-2xs">
          <div className="flex items-center gap-1 text-[#0E0E0F] font-semibold">
            <CalendarCheck className="w-3 h-3 text-[#003EED]" />
            {lead.preferred_date || "Flexible / Any Day"}
          </div>
          <div className="flex items-center gap-1 text-[#8794A2]">
            <Clock className="w-3 h-3 text-[#8794A2]" />
            {lead.preferred_time_slot || "Any convenient time"}
          </div>
          {lead.specific_needs && (
            <div
              className="text-2xs text-[#8794A2] italic max-w-xs truncate"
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
          <div className="text-2xs text-[#8794A2] flex items-center gap-1 font-medium">
            <span className="text-[#0E0E0F]">{lead.screen_resolution || "1920 × 1080"}</span>
          </div>
          <div className="text-2xs text-[#8794A2] flex items-center gap-1 font-mono">
            <Globe className="w-3 h-3 text-[#003EED]" />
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
            className="text-2xs px-1.5 py-0.5 rounded border border-[#EDF0F3] bg-white text-[#0E0E0F] focus:outline-none focus:border-[#003EED]"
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
        <div className="text-2xs text-[#8794A2]">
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
          className="p-1.5 rounded-lg text-[#8794A2] hover:text-[#EF4444] hover:bg-[#EF4444]/10 transition"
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
                <span className="px-2.5 py-0.5 rounded-full text-[11px] font-semibold bg-[#EDF0F3] text-[#003EED] border border-[#EDF0F3]">
                  Inbound Growth &amp; Client Inquiries
                </span>
              </div>
              <h1 className="text-2xl font-bold tracking-tight text-[#0E0E0F] mt-1">
                Live Demo Leads &amp; Inquiries
              </h1>
              <p className="text-sm text-[#8794A2] mt-0.5">
                Manage prospective client walkthrough requests captured directly from the platform
                landing page.
              </p>
            </div>

            <div className="flex items-center gap-3">
              <button
                onClick={() => refetchLeads()}
                disabled={isLeadsFetching}
                className="inline-flex items-center gap-2 px-3.5 py-2 rounded-xl text-xs font-semibold text-[#0E0E0F] bg-white border border-[#EDF0F3] hover:bg-[#EDF0F3] shadow-xs transition-colors disabled:opacity-50"
              >
                <RefreshCw
                  className={`w-3.5 h-3.5 ${
                    isLeadsFetching ? "animate-spin text-[#003EED]" : "text-[#8794A2]"
                  }`}
                />
                <span>Refresh</span>
              </button>
            </div>
          </div>

          {/* Quick Metrics */}
          <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
            <div className="p-4 rounded-xl border border-[#EDF0F3] bg-white shadow-2xs">
              <span className="text-xs font-semibold text-[#8794A2]">Total Demo Inquiries</span>
              <p className="text-2xl font-bold text-[#0E0E0F] mt-1">{leadsData?.total || 0}</p>
            </div>
            <div className="p-4 rounded-xl border border-[#EDF0F3] bg-white shadow-2xs">
              <span className="text-xs font-semibold text-[#003EED]">New Leads</span>
              <p className="text-2xl font-bold text-[#003EED] mt-1">
                {leadsData?.items.filter((l) => l.status === "NEW").length || 0}
              </p>
            </div>
            <div className="p-4 rounded-xl border border-[#EDF0F3] bg-white shadow-2xs">
              <span className="text-xs font-semibold text-[#10B981]">Scheduled Walkthroughs</span>
              <p className="text-2xl font-bold text-[#10B981] mt-1">
                {leadsData?.items.filter((l) => l.status === "SCHEDULED").length || 0}
              </p>
            </div>
            <div className="p-4 rounded-xl border border-[#EDF0F3] bg-white shadow-2xs">
              <span className="text-xs font-semibold text-[#8794A2]">Contacted / Converted</span>
              <p className="text-2xl font-bold text-[#0E0E0F] mt-1">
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
                <Search className="w-4 h-4 text-[#8794A2] absolute left-3 top-1/2 -translate-y-1/2" />
                <input
                  type="text"
                  placeholder="Search by name, email, phone, or laboratory..."
                  value={leadSearchQuery}
                  onChange={(e) => {
                    setLeadSearchQuery(e.target.value);
                    setLeadsPage(1);
                  }}
                  className="w-full pl-9 pr-4 py-2 rounded-xl border border-[#EDF0F3] bg-white text-xs text-[#0E0E0F] placeholder:text-[#8794A2] focus:outline-none focus:border-[#003EED]"
                />
              </div>

              <div className="flex items-center gap-2">
                <span className="text-xs font-semibold text-[#8794A2]">Filter Status:</span>
                <select
                  value={leadStatusFilter}
                  onChange={(e) => {
                    setLeadStatusFilter(e.target.value);
                    setLeadsPage(1);
                  }}
                  className="px-3 py-2 rounded-xl border border-[#EDF0F3] bg-white text-xs text-[#0E0E0F] focus:outline-none focus:border-[#003EED]"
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
