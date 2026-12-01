"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { AlertCircle, AlertTriangle, ArrowLeft, Clock, Copy, RefreshCw } from "lucide-react";
import { useLabAuth } from "@/modules/auth/LabAuthProvider";
import { LabGuard } from "@/modules/auth/LabGuard";
import { DashboardShell } from "@/components/layout/DashboardShell";
import { getLabPortalHome, labNavItems } from "@/modules/lab/navigation";
import { useToast } from "@/components/ui/Toast";
import { api } from "@/services/api";

// L8.4 Types from shared-types
interface FieldDiff {
  field_path: string;
  field_name: string;
  version_a_value: any;
  version_b_value: any;
  diff_type: "ADDED" | "REMOVED" | "MODIFIED";
  severity: "INFO" | "WARNING" | "CRITICAL";
}

interface VersionSectionDiff {
  added: FieldDiff[];
  removed: FieldDiff[];
  modified: FieldDiff[];
}

interface VersionDiffResponse {
  datasheet_id: string;
  version_a: number;
  version_b: number;
  version_a_timestamp: string;
  version_b_timestamp: string;
  version_a_submitted_by: string;
  version_b_submitted_by: string;
  field_values_diff: VersionSectionDiff;
  observations_diff: VersionSectionDiff;
  calculations_diff: VersionSectionDiff;
  validation_diff: VersionSectionDiff;
  summary: Record<string, number>;
}

interface DatasheetRecordVersionResponse {
  id: string;
  datasheet_record_id: string;
  version_number: number;
  submitted_by_user_id: string;
  submitted_at: string;
  submission_remarks: string | null;
}

interface DatasheetDetail {
  datasheet_id: string;
  test_record_id: string;
  execution_id: string;
  template_id: string;
  template_code: string;
  template_name: string;
  template_version: number;
  version: number;
  status: string;
  is_locked: boolean;
  test_name: string | null;
  test_id_number: string | null;
  sample_reference: string | null;
  customer_name: string | null;
}

export default function VersionComparePage() {
  const { id } = useParams<{ id: string }>();
  const { user, logout } = useLabAuth();
  const { error: toastError } = useToast();

  const [datasheet, setDatasheet] = useState<DatasheetDetail | null>(null);
  const [datasheetId, setDatasheetId] = useState<string | null>(null);
  const [versions, setVersions] = useState<DatasheetRecordVersionResponse[]>([]);
  const [diff, setDiff] = useState<VersionDiffResponse | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [versionA, setVersionA] = useState<number>(0);
  const [versionB, setVersionB] = useState<number>(0);

  // Resolve datasheet and versions on mount
  useEffect(() => {
    async function init() {
      if (!id) return;
      try {
        setIsLoading(true);
        let schema: any;
        try {
          // id is typically execution_id in route /executions/[id]/datasheet/version-compare
          schema = await api.get(`/api/v1/lab/datasheets/by-execution/${id}`);
        } catch {
          // Fallback if id is a direct datasheet_id
          schema = await api.get(`/api/v1/lab/datasheets/${id}`);
        }

        if (schema?.datasheet_id) {
          const resolvedDsId = schema.datasheet_id;
          setDatasheetId(resolvedDsId);
          setDatasheet({
            datasheet_id: resolvedDsId,
            test_record_id: schema.test_record_id,
            execution_id: schema.execution_id || id,
            template_id: schema.template_id,
            template_code: schema.template_code || "",
            template_name: schema.template_name || "",
            template_version: schema.template_version || 1,
            version: schema.version || 1,
            status: schema.status || "DRAFT",
            is_locked: !!schema.is_locked,
            test_name: schema.test_name || null,
            test_id_number: schema.test_id_number || null,
            sample_reference: schema.sample_reference || null,
            customer_name: schema.customer_name || null,
          });

          // Fetch historical versions
          try {
            const vList = (await api.get(
              `/api/v1/lab/datasheets/${resolvedDsId}/versions`
            )) as DatasheetRecordVersionResponse[];
            setVersions(vList);
            if (vList.length >= 2) {
              const sorted = [...vList].sort((a, b) => b.version_number - a.version_number);
              if (sorted[1] && sorted[0]) {
                setVersionA(sorted[1].version_number);
                setVersionB(sorted[0].version_number);
              }
            } else if (vList.length === 1 && vList[0]) {
              setVersionA(vList[0].version_number);
              setVersionB(vList[0].version_number);
            }
          } catch (vErr: unknown) {
            console.error("Failed to load versions:", vErr);
          }
        }
      } catch (err: unknown) {
        toastError(err instanceof Error ? err.message : "Failed to load datasheet information");
      } finally {
        setIsLoading(false);
      }
    }
    init();
  }, [id]);

  const loadDiff = async (vA: number, vB: number) => {
    if (!datasheetId || vA === 0 || vB === 0 || vA === vB) {
      setDiff(null);
      return;
    }
    try {
      setIsLoading(true);
      const res = (await api.get(
        `/api/v1/lab/datasheets/${datasheetId}/versions/${vA}/compare/${vB}`
      )) as VersionDiffResponse;
      setDiff(res);
    } catch (err: unknown) {
      toastError(err instanceof Error ? err.message : "Failed to load version comparison");
      setDiff(null);
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    if (datasheetId && versionA > 0 && versionB > 0 && versionA !== versionB) {
      loadDiff(versionA, versionB);
    }
  }, [datasheetId, versionA, versionB]);

  const handleCompare = () => {
    if (versionA === 0 || versionB === 0) {
      toastError("Please select two different versions to compare");
      return;
    }
    if (versionA === versionB) {
      toastError("Cannot compare a version with itself");
      return;
    }
    loadDiff(versionA, versionB);
  };

  if (isLoading && !datasheet) {
    return (
      <LabGuard>
        <DashboardShell
          portalType="lab"
          portalTitle="Laboratory Portal"
          navItems={labNavItems}
          userFullName={user?.fullName || "User"}
          userEmail={user?.email || ""}
          userRole={user?.role || "Staff"}
          onLogout={logout}
        >
          <div className="flex items-center justify-center min-h-[400px]">
            <RefreshCw className="w-6 h-6 animate-spin text-[#003EED]" />
          </div>
        </DashboardShell>
      </LabGuard>
    );
  }

  const backHref = id
    ? `/lab/testing/executions/${id}/datasheet`
    : getLabPortalHome(user?.role, user?.roleName);

  return (
    <LabGuard>
      <DashboardShell
        portalType="lab"
        portalTitle="Laboratory Portal"
        navItems={labNavItems}
        userFullName={user?.fullName || "User"}
        userEmail={user?.email || ""}
        userRole={user?.role || "Staff"}
        onLogout={logout}
      >
        <div className="space-y-6">
          {/* Top Bar */}
          <div className="flex flex-col md:flex-row md:items-center md:justify-between gap-4 border-b border-[#EDF0F3] pb-4">
            <div className="flex items-center gap-3">
              <Link
                href={backHref}
                className="p-2 rounded-lg border border-[#EDF0F3] hover:bg-[#F8FAFC] transition-colors"
                title="Back to Testing Workbench"
              >
                <ArrowLeft className="w-5 h-5 text-[#4A5568]" />
              </Link>
              <div>
                <h1 className="text-xl font-bold text-[#1A202C] tracking-tight">
                  Version Comparison
                </h1>
                {datasheet && (
                  <p className="text-xs text-[#718096]">
                    <span className="font-medium">
                      {datasheet.template_name || datasheet.test_name}
                    </span>{" "}
                    • v{datasheet.version}
                  </p>
                )}
              </div>
            </div>
          </div>

          {/* Version Selector */}
          <div className="bg-white rounded-xl border border-[#EDF0F3] shadow-sm p-6">
            <h2 className="text-lg font-semibold text-[#1A202C] mb-4">Compare Versions</h2>

            {versions.length === 0 ? (
              <div className="text-center py-8 text-[#8794A2]">
                <Clock className="w-8 h-8 mx-auto mb-2" />
                <p>No versions available for comparison</p>
              </div>
            ) : (
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                <div>
                  <label className="text-xs font-medium text-[#8794A2] mb-2 block">
                    Version A (Older)
                  </label>
                  <select
                    value={versionA}
                    onChange={(e) => setVersionA(Number(e.target.value))}
                    className="w-full px-3 py-2 rounded-lg border border-[#EDF0F3] bg-white text-sm text-[#0E0E0F] focus:border-[#003EED] focus:ring-2 focus:ring-[#003EED]/10"
                  >
                    <option value={0}>Select Version A</option>
                    {versions.map((v) => (
                      <option key={`v-a-${v.id}`} value={v.version_number}>
                        v{v.version_number} - {new Date(v.submitted_at).toLocaleDateString()}
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="text-xs font-medium text-[#8794A2] mb-2 block">
                    Version B (Newer)
                  </label>
                  <select
                    value={versionB}
                    onChange={(e) => setVersionB(Number(e.target.value))}
                    className="w-full px-3 py-2 rounded-lg border border-[#EDF0F3] bg-white text-sm text-[#0E0E0F] focus:border-[#003EED] focus:ring-2 focus:ring-[#003EED]/10"
                  >
                    <option value={0}>Select Version B</option>
                    {versions.map((v) => (
                      <option key={`v-b-${v.id}`} value={v.version_number}>
                        v{v.version_number} - {new Date(v.submitted_at).toLocaleDateString()}
                      </option>
                    ))}
                  </select>
                </div>
              </div>
            )}

            <div className="mt-4">
              <button
                onClick={handleCompare}
                disabled={versionA === 0 || versionB === 0 || versionA === versionB}
                className="inline-flex items-center gap-2 px-4 py-2 rounded-lg font-medium text-sm text-white bg-[#003EED] hover:bg-[#003EEC] disabled:opacity-40 disabled:cursor-not-allowed transition-colors"
              >
                <RefreshCw className="w-4 h-4" />
                Compare Versions
              </button>
            </div>
          </div>

          {/* Comparison Results */}
          {diff && versionA !== versionB && (
            <>
              {/* Version Info Header */}
              <div className="bg-white rounded-xl border border-[#EDF0F3] shadow-sm p-6">
                <h2 className="text-lg font-semibold text-[#1A202C] mb-3">Comparison Results</h2>

                <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-sm">
                  <div>
                    <span className="text-[#8794A2]">Version A: </span>
                    <span className="font-medium text-[#0E0E0F]">v{diff.version_a}</span>
                    <br />
                    <span className="text-xs text-[#8794A2]">
                      Submitted: {new Date(diff.version_a_timestamp).toLocaleString()}
                    </span>
                  </div>
                  <div>
                    <span className="text-[#8794A2]">Version B: </span>
                    <span className="font-medium text-[#0E0E0F]">v{diff.version_b}</span>
                    <br />
                    <span className="text-xs text-[#8794A2]">
                      Submitted: {new Date(diff.version_b_timestamp).toLocaleString()}
                    </span>
                  </div>
                </div>

                {/* Summary */}
                {diff.summary && (
                  <div className="mt-4 p-3 bg-[#EDF0F3]/30 rounded-lg">
                    <div className="flex flex-wrap gap-4 text-xs">
                      <div>
                        <span className="font-semibold text-[#0E0E0F]">Total Changes: </span>
                        <span className="text-[#1A202C]">{diff.summary.total_changes || 0}</span>
                      </div>
                      <div>
                        <span className="font-semibold text-[#0E0E0F]">Field Values: </span>
                        <span className="text-[#1A202C]">
                          {diff.summary.field_values_changes || 0}
                        </span>
                      </div>
                      <div>
                        <span className="font-semibold text-[#0E0E0F]">Observations: </span>
                        <span className="text-[#1A202C]">
                          {diff.summary.observations_changes || 0}
                        </span>
                      </div>
                      <div>
                        <span className="font-semibold text-[#0E0E0F]">Calculations: </span>
                        <span className="text-[#1A202C]">
                          {diff.summary.calculations_changes || 0}
                        </span>
                      </div>
                      <div>
                        <span className="font-semibold text-[#0E0E0F]">Validation: </span>
                        <span className="text-[#1A202C]">
                          {diff.summary.validation_changes || 0}
                        </span>
                      </div>
                    </div>
                  </div>
                )}
              </div>

              {/* Diff Sections */}
              {renderDiffSection("field_values_diff", diff.field_values_diff)}
              {renderDiffSection("observations_diff", diff.observations_diff)}
              {renderDiffSection("calculations_diff", diff.calculations_diff)}
              {renderDiffSection("validation_diff", diff.validation_diff)}
            </>
          )}
        </div>
      </DashboardShell>
    </LabGuard>
  );

  // Render function for diff sections
  function renderDiffSection(key: string, section: VersionSectionDiff) {
    const hasChanges =
      section.added.length > 0 || section.removed.length > 0 || section.modified.length > 0;

    if (!hasChanges) return null;

    const severityCounts = {
      INFO: section.added.length + section.removed.length + section.modified.length,
      WARNING: 0,
      CRITICAL: 0,
    };

    if (section.modified.length > 0) {
      section.modified.forEach((d) => {
        if (d.severity === "WARNING") severityCounts.WARNING++;
        if (d.severity === "CRITICAL") severityCounts.CRITICAL++;
      });
    }

    return (
      <div key={key} className="bg-white rounded-xl border border-[#EDF0F3] shadow-sm">
        <div className="p-4 sm:p-6 border-b border-[#EDF0F3]">
          <div className="flex items-center justify-between">
            <h3 className="text-lg font-semibold text-[#1A202C]">
              {getSectionIcon(key)} {getDiffSectionTitle(key)}
            </h3>
            {severityCounts.CRITICAL > 0 && (
              <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-xs font-semibold bg-red-50 border border-red-200 text-red-700">
                <AlertTriangle className="w-3 h-3" />
                Critical: {severityCounts.CRITICAL}
              </span>
            )}
            {severityCounts.WARNING > 0 && (
              <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-xs font-semibold bg-amber-50 border border-amber-200 text-amber-700">
                <AlertCircle className="w-3 h-3" />
                Warnings: {severityCounts.WARNING}
              </span>
            )}
          </div>
        </div>

        <div className="divide-y divide-[#EDF0F3]">
          {/* Added Items */}
          {section.added.length > 0 && (
            <>
              <div className="bg-blue-50/50 p-3 sm:p-4">
                <div className="flex items-center gap-2 mb-2">
                  <span className="text-xs font-medium text-blue-700 uppercase tracking-wide">
                    ADDED
                  </span>
                  <span className="text-xs text-blue-500">({section.added.length} items)</span>
                </div>
                <div className="space-y-2">
                  {section.added.map((item, idx) => (
                    <DiffItemRow key={`added-${idx}`} item={item} diffType="added" />
                  ))}
                </div>
              </div>
              <div className="divide-y divide-[#EDF0F3]" />
            </>
          )}

          {/* Removed Items */}
          {section.removed.length > 0 && (
            <>
              <div className="bg-red-50/50 p-3 sm:p-4">
                <div className="flex items-center gap-2 mb-2">
                  <span className="text-xs font-medium text-red-700 uppercase tracking-wide">
                    REMOVED
                  </span>
                  <span className="text-xs text-red-500">({section.removed.length} items)</span>
                </div>
                <div className="space-y-2">
                  {section.removed.map((item, idx) => (
                    <DiffItemRow key={`removed-${idx}`} item={item} diffType="removed" />
                  ))}
                </div>
              </div>
              <div className="divide-y divide-[#EDF0F3]" />
            </>
          )}

          {/* Modified Items */}
          {section.modified.length > 0 && (
            <>
              <div className="p-3 sm:p-4">
                <div className="flex items-center gap-2 mb-2">
                  <span className="text-xs font-medium text-[#0E0E0F] uppercase tracking-wide">
                    MODIFIED
                  </span>
                  <span className="text-xs text-[#8794A2]">({section.modified.length} items)</span>
                </div>
                <div className="space-y-2">
                  {section.modified.map((item, idx) => (
                    <DiffItemRow key={`modified-${idx}`} item={item} diffType="modified" />
                  ))}
                </div>
              </div>
            </>
          )}
        </div>
      </div>
    );
  }

  // Helper to get section icon
  function getSectionIcon(key: string) {
    switch (key) {
      case "field_values_diff":
        return <AlertCircle className="w-5 h-5 text-[#003EED]" />;
      case "observations_diff":
        return <AlertCircle className="w-5 h-5 text-[#003EED]" />;
      case "calculations_diff":
        return <AlertCircle className="w-5 h-5 text-[#003EED]" />;
      case "validation_diff":
        return <AlertCircle className="w-5 h-5 text-[#003EED]" />;
      default:
        return <AlertCircle className="w-5 h-5" />;
    }
  }
}

function getDiffSectionTitle(section: string) {
  switch (section) {
    case "field_values_diff":
      return "Field Values";
    case "observations_diff":
      return "Observations";
    case "calculations_diff":
      return "Calculations";
    case "validation_diff":
      return "Validation";
    default:
      return section;
  }
}

function copyToClipboard(text: string) {
  navigator.clipboard.writeText(text);
}

function getSeverityColor(severity: string) {
  switch (severity) {
    case "INFO":
      return "bg-blue-50 border-blue-200 text-blue-700";
    case "WARNING":
      return "bg-amber-50 border-amber-200 text-amber-700";
    case "CRITICAL":
      return "bg-red-50 border-red-200 text-red-700";
    default:
      return "bg-gray-50 border-gray-200 text-gray-700";
  }
}

function formatValue(value: any): string {
  if (value === null) return "null";
  if (value === undefined) return "undefined";
  if (typeof value === "object") return JSON.stringify(value, null, 2);
  return String(value);
}

// Diff Item Row Component
function DiffItemRow({
  item,
  diffType,
}: {
  item: FieldDiff;
  diffType: "added" | "removed" | "modified";
}) {
  return (
    <div
      className={`flex items-start gap-3 p-2 rounded-lg border ${getSeverityColor(item.severity)}`}
    >
      <div className="flex-1 min-w-0">
        <div className="flex items-start gap-2">
          <span className="text-xs font-medium text-[#8794A2] mt-0.5">{item.field_path}</span>
          <button
            onClick={() => copyToClipboard(item.field_path)}
            className="text-xs text-[#8794A2] hover:text-[#0E0E0F] opacity-0 hover:opacity-100 transition-opacity"
          >
            <Copy className="w-3 h-3" />
          </button>
        </div>
        {diffType === "modified" && (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-2 mt-2">
            <div>
              <span className="text-xs text-[#8794A2]">Version A:</span>
              <pre className="text-xs mt-1 bg-gray-50 p-2 rounded overflow-x-auto whitespace-pre-wrap">
                {formatValue(item.version_a_value)}
              </pre>
            </div>
            <div>
              <span className="text-xs text-[#8794A2]">Version B:</span>
              <pre className="text-xs mt-1 bg-gray-50 p-2 rounded overflow-x-auto whitespace-pre-wrap">
                {formatValue(item.version_b_value)}
              </pre>
            </div>
          </div>
        )}
        {diffType === "added" && (
          <div className="mt-2">
            <span className="text-xs text-[#8794A2]">Value: </span>
            <pre className="text-xs mt-1 bg-gray-50 p-2 rounded overflow-x-auto whitespace-pre-wrap">
              {formatValue(item.version_b_value)}
            </pre>
          </div>
        )}
        {diffType === "removed" && (
          <div className="mt-2">
            <span className="text-xs text-[#8794A2]">Value: </span>
            <pre className="text-xs mt-1 bg-gray-50 p-2 rounded overflow-x-auto whitespace-pre-wrap">
              {formatValue(item.version_a_value)}
            </pre>
          </div>
        )}
      </div>
      <span
        className={`px-2 py-0.5 rounded-full text-xs font-semibold border ${getSeverityColor(
          item.severity
        )}`}
      >
        {item.severity}
      </span>
    </div>
  );
}
