"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import {
  AlertTriangle,
  Bell,
  CheckCheck,
  Clock,
  RefreshCw,
  Settings2,
  ShieldAlert,
} from "lucide-react";
import { api } from "@/services/api";
import { useLabAuth } from "@/modules/auth/LabAuthProvider";
import { LabGuard } from "@/modules/auth/LabGuard";
import { DashboardShell } from "@/components/layout/DashboardShell";
import { getLabNavItemsForRole, getLabRoleDisplayName } from "@/modules/lab/navigation";
import { useToast } from "@/components/ui/Toast";

export default function LabNotificationsEscalationsPage() {
  const { laboratory, user, logout } = useLabAuth();
  const { success: toastSuccess, error: toastError } = useToast();

  const [unreadOnly, setUnreadOnly] = useState(false);
  const [severityFilter, setSeverityFilter] = useState("");
  const [includeAllTenant, setIncludeAllTenant] = useState(false);
  const [isBusy, setIsBusy] = useState(false);

  const [techHours, setTechHours] = useState(24);
  const [qmHours, setQmHours] = useState(48);
  const [relHours, setRelHours] = useState(72);
  const [cooldownHours, setCooldownHours] = useState(12);
  const [autoEmail, setAutoEmail] = useState(true);
  const [autoWhatsapp, setAutoWhatsapp] = useState(false);

  const { data: meta } = useQuery({
    queryKey: ["lab", "notifications", "metadata"],
    queryFn: () => api.getNotificationMetadataOptions(),
  });

  const { data: rules, refetch: refetchRules } = useQuery({
    queryKey: ["lab", "notifications", "rules"],
    queryFn: () => api.getEscalationRules(),
  });

  const {
    data: inbox,
    isLoading: isInboxLoading,
    refetch: refetchInbox,
  } = useQuery({
    queryKey: ["lab", "notifications", "inbox", unreadOnly, severityFilter, includeAllTenant],
    queryFn: () =>
      api.listNotifications({
        unread_only: unreadOnly,
        severity: severityFilter || undefined,
        include_all_tenant: includeAllTenant,
        page: 1,
        page_size: 40,
      }),
  });

  const { data: escalations, refetch: refetchEscalations } = useQuery({
    queryKey: ["lab", "notifications", "escalations"],
    queryFn: () => api.listEscalationLogs({ page: 1, page_size: 30 }),
  });

  useEffect(() => {
    if (!rules) return;
    setTechHours(rules.technical_review_overdue_hours);
    setQmHours(rules.quality_verification_overdue_hours);
    setRelHours(rules.report_release_overdue_hours);
    setCooldownHours(rules.escalation_cooldown_hours);
    setAutoEmail(rules.auto_email_on_escalation);
    setAutoWhatsapp(rules.auto_whatsapp_on_escalation);
  }, [rules]);

  // Real-time WebSocket alert listener when access token is active in memory
  useEffect(() => {
    const token = api.getAccessToken();
    if (!token || typeof window === "undefined") return;
    const baseHttp = (process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000").replace(
      /\/+$/,
      ""
    );
    const wsBase = baseHttp.replace(/^http/i, "ws");
    const ws = new WebSocket(
      `${wsBase}/api/v1/notifications/ws?token=${encodeURIComponent(token)}`
    );
    ws.onmessage = () => {
      void refetchInbox();
      void refetchEscalations();
    };
    return () => {
      ws.close();
    };
  }, [refetchInbox, refetchEscalations]);

  const handleMarkRead = async (id: string) => {
    try {
      await api.markNotificationRead(id);
      await refetchInbox();
    } catch (err) {
      toastError(err instanceof Error ? err.message : "Failed to mark notification read");
    }
  };

  const handleMarkAllRead = async () => {
    setIsBusy(true);
    try {
      await api.markAllNotificationsRead();
      await refetchInbox();
      toastSuccess("All notifications marked as read");
    } catch (err) {
      toastError(err instanceof Error ? err.message : "Failed to mark notifications read");
    } finally {
      setIsBusy(false);
    }
  };

  const handleRunSweep = async () => {
    setIsBusy(true);
    try {
      const res = await api.runEscalationSweep();
      await Promise.all([refetchInbox(), refetchEscalations()]);
      toastSuccess(
        `SLA Sweep complete: ${res.total_escalations_triggered} escalation(s), ${res.auto_resolved_count} resolved`
      );
    } catch (err) {
      toastError(err instanceof Error ? err.message : "Failed to execute SLA escalation sweep");
    } finally {
      setIsBusy(false);
    }
  };

  const handleSaveRules = async (e: React.FormEvent) => {
    e.preventDefault();
    setIsBusy(true);
    try {
      await api.updateEscalationRules({
        technical_review_overdue_hours: techHours,
        quality_verification_overdue_hours: qmHours,
        report_release_overdue_hours: relHours,
        escalation_cooldown_hours: cooldownHours,
        auto_email_on_escalation: autoEmail,
        auto_whatsapp_on_escalation: autoWhatsapp,
        change_reason: "Updated via Laboratory Notifications & Escalations Console",
      });
      await refetchRules();
      toastSuccess("Updated SLA escalation thresholds");
    } catch (err) {
      toastError(err instanceof Error ? err.message : "Failed to save SLA rules");
    } finally {
      setIsBusy(false);
    }
  };

  const navItems = getLabNavItemsForRole(user?.role, user?.role_name);
  const roleLabel = getLabRoleDisplayName(user?.role, user?.role_name);

  return (
    <LabGuard>
      <DashboardShell
        portalType="lab"
        portalTitle={laboratory?.name || "Laboratory Workspace"}
        navItems={navItems}
        userFullName={user?.fullName || "Lab User"}
        userEmail={user?.email || ""}
        userRole={roleLabel}
        onLogout={logout}
      >
        <div className="space-y-6">
          <div className="flex flex-wrap items-center justify-between gap-4">
            <div>
              <h1 className="text-2xl font-bold text-ink flex items-center gap-2">
                <Bell className="w-6 h-6 text-primary" />
                Notifications &amp; SLA Escalation Center
              </h1>
              <p className="text-sm text-ink-muted mt-1">
                Real-time review/report alerts, overdue SLA monitoring (24h / 48h / 72h), and
                escalation audit history.
              </p>
            </div>
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={handleRunSweep}
                disabled={isBusy}
                className="inline-flex items-center gap-1.5 px-3.5 py-2 text-xs font-semibold bg-status-warning-ink text-white rounded-lg hover:bg-status-warning-ink disabled:opacity-50"
              >
                <Clock className="w-3.5 h-3.5" /> Run Overdue SLA Check
              </button>
              <button
                type="button"
                onClick={handleMarkAllRead}
                disabled={isBusy}
                className="inline-flex items-center gap-1.5 px-3.5 py-2 text-xs font-semibold bg-white border border-line text-ink-muted rounded-lg hover:bg-surface-subtle"
              >
                <CheckCheck className="w-3.5 h-3.5" /> Mark All Read ({inbox?.unread_count || 0})
              </button>
            </div>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
            {/* Left 7 cols: In-App Inbox */}
            <div className="lg:col-span-7 bg-white border border-line rounded-xl p-5 space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line pb-3">
                <h2 className="font-bold text-ink text-sm">
                  Workflow Inbox ({inbox?.unread_count || 0} unread)
                </h2>
                <div className="flex flex-wrap items-center gap-2 text-xs">
                  <select
                    value={severityFilter}
                    onChange={(e) => setSeverityFilter(e.target.value)}
                    className="rounded-lg border border-line px-2.5 py-1 bg-white"
                  >
                    <option value="">All Severities</option>
                    {(meta?.severity_levels || []).map((sv) => (
                      <option key={sv.code} value={sv.code}>
                        {sv.label}
                      </option>
                    ))}
                  </select>
                  <label className="inline-flex items-center gap-1.5 text-ink-muted cursor-pointer">
                    <input
                      type="checkbox"
                      checked={unreadOnly}
                      onChange={(e) => setUnreadOnly(e.target.checked)}
                    />
                    Unread only
                  </label>
                  <label className="inline-flex items-center gap-1.5 text-ink-muted cursor-pointer">
                    <input
                      type="checkbox"
                      checked={includeAllTenant}
                      onChange={(e) => setIncludeAllTenant(e.target.checked)}
                    />
                    All lab alerts
                  </label>
                  <button
                    type="button"
                    onClick={() => void refetchInbox()}
                    className="p-1.5 rounded-lg border border-line hover:bg-surface-subtle"
                    aria-label="Refresh notifications"
                  >
                    <RefreshCw className="w-3.5 h-3.5" />
                  </button>
                </div>
              </div>

              {isInboxLoading ? (
                <p className="text-sm text-ink-muted py-6 text-center">Loading alerts...</p>
              ) : (inbox?.items.length || 0) === 0 ? (
                <p className="text-sm text-ink-muted py-8 text-center">
                  No matching notifications found.
                </p>
              ) : (
                <div className="space-y-2.5 max-h-[540px] overflow-y-auto pr-1">
                  {inbox!.items.map((item) => (
                    <div
                      key={item.id}
                      className={`p-3.5 rounded-xl border text-xs space-y-1.5 ${
                        item.is_read
                          ? "bg-white border-line text-ink-muted"
                          : "bg-status-info-tint/60 border-primary/20 text-ink"
                      }`}
                    >
                      <div className="flex items-start justify-between gap-2">
                        <div className="flex items-center gap-2">
                          <span
                            className={`px-2 py-0.5 rounded-full text-[10px] font-bold ${
                              item.severity === "CRITICAL"
                                ? "bg-status-error-tint text-status-error-ink"
                                : item.severity === "HIGH"
                                  ? "bg-status-warning-tint text-status-warning-ink"
                                  : item.severity === "WARNING"
                                    ? "bg-status-warning-tint text-status-warning-ink"
                                    : "bg-surface-muted text-ink-muted"
                            }`}
                          >
                            {item.severity}
                          </span>
                          <span className="font-semibold text-sm">{item.title}</span>
                        </div>
                        <span className="text-[11px] text-ink-subtle shrink-0">
                          {new Date(item.created_at).toLocaleString()}
                        </span>
                      </div>
                      <p className="text-ink-muted leading-relaxed">{item.message}</p>
                      <div className="flex items-center justify-between pt-1">
                        <span className="font-mono text-[10px] text-ink-subtle">
                          {item.event_code} · Channels: {item.channels_dispatched.join(", ")}
                        </span>
                        <div className="flex items-center gap-2">
                          {item.action_url && (
                            <Link
                              href={item.action_url}
                              className="text-primary font-semibold hover:underline"
                            >
                              Open Item
                            </Link>
                          )}
                          {!item.is_read && (
                            <button
                              type="button"
                              onClick={() => void handleMarkRead(item.id)}
                              className="px-2 py-0.5 rounded border border-line-strong bg-white text-ink-muted hover:bg-surface-muted/80"
                            >
                              Mark Read
                            </button>
                          )}
                        </div>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>

            {/* Right 5 cols: SLA Rules & Escalation Audit Log */}
            <div className="lg:col-span-5 space-y-6">
              <form
                onSubmit={handleSaveRules}
                className="bg-white border border-line rounded-xl p-5 space-y-3"
              >
                <h2 className="font-bold text-ink text-sm flex items-center gap-1.5">
                  <Settings2 className="w-4 h-4 text-primary" />
                  Configured SLA Escalation Rules
                </h2>
                <div className="grid grid-cols-2 gap-3 text-xs">
                  <label className="space-y-1">
                    <span className="text-ink-muted block">Tech Review Overdue (hrs)</span>
                    <input
                      type="number"
                      min={1}
                      max={720}
                      value={techHours}
                      onChange={(e) => setTechHours(Number(e.target.value))}
                      className="w-full rounded-lg border border-line px-2.5 py-1.5"
                    />
                  </label>
                  <label className="space-y-1">
                    <span className="text-ink-muted block">Quality Verification (hrs)</span>
                    <input
                      type="number"
                      min={1}
                      max={720}
                      value={qmHours}
                      onChange={(e) => setQmHours(Number(e.target.value))}
                      className="w-full rounded-lg border border-line px-2.5 py-1.5"
                    />
                  </label>
                  <label className="space-y-1">
                    <span className="text-ink-muted block">Report Release (hrs)</span>
                    <input
                      type="number"
                      min={1}
                      max={720}
                      value={relHours}
                      onChange={(e) => setRelHours(Number(e.target.value))}
                      className="w-full rounded-lg border border-line px-2.5 py-1.5"
                    />
                  </label>
                  <label className="space-y-1">
                    <span className="text-ink-muted block">Alert Cooldown (hrs)</span>
                    <input
                      type="number"
                      min={1}
                      max={168}
                      value={cooldownHours}
                      onChange={(e) => setCooldownHours(Number(e.target.value))}
                      className="w-full rounded-lg border border-line px-2.5 py-1.5"
                    />
                  </label>
                </div>
                <div className="flex flex-wrap gap-4 text-xs pt-1">
                  <label className="inline-flex items-center gap-1.5 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={autoEmail}
                      onChange={(e) => setAutoEmail(e.target.checked)}
                    />
                    Email on escalation
                  </label>
                  <label className="inline-flex items-center gap-1.5 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={autoWhatsapp}
                      onChange={(e) => setAutoWhatsapp(e.target.checked)}
                    />
                    WhatsApp on escalation
                  </label>
                </div>
                <button
                  type="submit"
                  disabled={isBusy}
                  className="w-full py-2 rounded-lg bg-primary text-white text-xs font-semibold hover:bg-primary-700 disabled:opacity-50"
                >
                  Save SLA Thresholds
                </button>
              </form>

              <div className="bg-white border border-line rounded-xl p-5 space-y-3">
                <div className="flex items-center justify-between">
                  <h2 className="font-bold text-ink text-sm flex items-center gap-1.5">
                    <ShieldAlert className="w-4 h-4 text-status-warning-ink" />
                    Escalation History ({escalations?.open_count || 0} open)
                  </h2>
                </div>
                {(escalations?.items.length || 0) === 0 ? (
                  <p className="text-xs text-ink-muted py-4 text-center">
                    No SLA escalation breaches logged.
                  </p>
                ) : (
                  <div className="space-y-2 max-h-72 overflow-y-auto pr-1">
                    {escalations!.items.map((esc) => (
                      <div
                        key={esc.id}
                        className="p-3 rounded-lg border border-line bg-canvas text-xs space-y-1"
                      >
                        <div className="flex items-center justify-between">
                          <span className="font-semibold text-ink flex items-center gap-1">
                            <AlertTriangle className="w-3.5 h-3.5 text-status-warning-ink" />
                            {esc.escalation_level} · {esc.entity_reference || esc.entity_id}
                          </span>
                          <span
                            className={`px-1.5 py-0.5 rounded text-[10px] font-bold ${
                              esc.is_resolved
                                ? "bg-status-success-tint text-status-success-ink"
                                : "bg-status-error-tint text-status-error-ink"
                            }`}
                          >
                            {esc.is_resolved ? "RESOLVED" : "OPEN"}
                          </span>
                        </div>
                        <p className="text-ink-muted">
                          To {esc.escalated_to_role} · Elapsed {esc.elapsed_hours.toFixed(1)}h (SLA{" "}
                          {esc.threshold_hours}h)
                        </p>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
          </div>
        </div>
      </DashboardShell>
    </LabGuard>
  );
}
