"use client";

import { useEffect, useState } from "react";
import { useParams } from "next/navigation";
import Link from "next/link";
import { ArrowLeft, Printer } from "lucide-react";
import { useLabAuth } from "@/modules/auth/LabAuthProvider";
import { LabGuard } from "@/modules/auth/LabGuard";
import { DashboardShell } from "@/components/layout/DashboardShell";
import { labNavItems } from "@/modules/lab/navigation";
import { useToast } from "@/components/ui/Toast";
import { api } from "@/services/api";

interface PrintLineItem {
  line_number: number;
  test_id_number: string;
  test_name: string;
  inward_number: string;
  sample_number: string;
  customer_name: string;
  material_name: string;
  test_method: string;
  test_standard: string;
  equipment: string;
  instructions?: string | null;
  priority: string;
  due_date?: string | null;
}

interface PrintPayload {
  job_card_number: string;
  date: string;
  section_name: string;
  technician_name: string;
  status: string;
  reprint_count: number;
  is_reprint: boolean;
  special_instructions?: string | null;
  lines: PrintLineItem[];
}

export default function JobCardPrintPage() {
  const params = useParams();
  const cardId = params?.id as string;

  const { user, logout } = useLabAuth();
  const { error: toastError } = useToast();

  const [printData, setPrintData] = useState<PrintPayload | null>(null);
  const [isLoading, setIsLoading] = useState(true);

  const loadPrintData = async () => {
    try {
      setIsLoading(true);
      const res = (await api.get(`/api/v1/lab/job-cards/${cardId}/print`)) as PrintPayload;
      setPrintData(res);
    } catch (err: any) {
      toastError(err.message || "Failed to load job card printable sheet.");
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    if (cardId) loadPrintData();
  }, [cardId]);

  if (isLoading || !printData) {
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
          <div className="flex items-center justify-center min-h-[400px]">
            <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-blue-600" />
          </div>
        </DashboardShell>
      </LabGuard>
    );
  }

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
          {/* Action Bar (hidden in print) */}
          <div className="flex items-center justify-between print:hidden">
            <Link
              href="/lab/job-cards"
              className="inline-flex items-center gap-1.5 text-sm font-medium text-slate-500 hover:text-slate-800 dark:hover:text-slate-200"
            >
              <ArrowLeft className="w-4 h-4" />
              <span>Back to Job Cards</span>
            </Link>

            <button
              onClick={() => window.print()}
              className="inline-flex items-center gap-2 px-4 py-2 text-sm font-medium text-white bg-blue-600 hover:bg-blue-700 rounded-lg shadow-sm transition-colors"
            >
              <Printer className="w-4 h-4" />
              <span>Print Official Job Card</span>
            </button>
          </div>

          {/* Printable Job Card Sheet */}
          <div className="bg-white text-slate-900 p-8 rounded-xl border border-slate-200 shadow-sm print:border-none print:shadow-none print:p-0 print:m-0 space-y-6 max-w-5xl mx-auto">
            {/* Sheet Header */}
            <div className="border-b-2 border-slate-900 pb-4 flex items-start justify-between">
              <div>
                <h1 className="text-xl font-bold tracking-tight uppercase">
                  Imperium LIMS • Laboratory Job Card
                </h1>
                <p className="text-xs text-slate-500 mt-0.5">
                  Controlled Quality System Document • ISO/IEC 17025 Compliant Work Instruction
                </p>
              </div>

              <div className="text-right space-y-1">
                <div className="font-mono text-base font-bold text-slate-900">
                  {printData.job_card_number}
                </div>
                {printData.is_reprint && (
                  <span className="inline-block px-2 py-0.5 rounded text-[10px] font-bold bg-amber-100 text-amber-800 border border-amber-300">
                    REPRINT #{printData.reprint_count}
                  </span>
                )}
              </div>
            </div>

            {/* Metadata Bar */}
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-4 p-4 rounded-lg bg-slate-50 border border-slate-200 text-xs">
              <div>
                <span className="text-slate-500 block uppercase font-medium">Scheduled Date:</span>
                <span className="font-semibold text-slate-900">{printData.date}</span>
              </div>
              <div>
                <span className="text-slate-500 block uppercase font-medium">Testing Section:</span>
                <span className="font-semibold text-slate-900">{printData.section_name}</span>
              </div>
              <div>
                <span className="text-slate-500 block uppercase font-medium">
                  Assigned Analyst:
                </span>
                <span className="font-semibold text-slate-900">{printData.technician_name}</span>
              </div>
              <div>
                <span className="text-slate-500 block uppercase font-medium">Card Status:</span>
                <span className="font-bold text-slate-900">{printData.status}</span>
              </div>
            </div>

            {/* Work Instruction Lines Table */}
            <div className="space-y-2">
              <h3 className="text-xs font-bold uppercase tracking-wider text-slate-700">
                Authorized Testing Tasks & Traceable Line Items
              </h3>
              <div className="overflow-x-auto border border-slate-300 rounded">
                <table className="w-full text-left text-xs border-collapse">
                  <thead className="bg-slate-100 border-b border-slate-300 text-slate-700 font-semibold uppercase">
                    <tr>
                      <th className="py-2 px-2 border-r border-slate-300 text-center w-8">#</th>
                      <th className="py-2 px-2 border-r border-slate-300">Test ID Number</th>
                      <th className="py-2 px-2 border-r border-slate-300">Sample Reference</th>
                      <th className="py-2 px-2 border-r border-slate-300">Client / Inward</th>
                      <th className="py-2 px-2 border-r border-slate-300">Test & Method Code</th>
                      <th className="py-2 px-2 border-r border-slate-300">Standard Spec</th>
                      <th className="py-2 px-2 border-r border-slate-300">Assigned Equipment</th>
                      <th className="py-2 px-2 text-center w-20">Priority</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-300">
                    {printData.lines.map((l) => (
                      <tr key={l.line_number} className="align-top">
                        <td className="py-2 px-2 border-r border-slate-300 text-center font-mono">
                          {l.line_number}
                        </td>
                        <td className="py-2 px-2 border-r border-slate-300 font-mono font-bold">
                          {l.test_id_number}
                        </td>
                        <td className="py-2 px-2 border-r border-slate-300">
                          <div className="font-medium text-slate-900">{l.sample_number}</div>
                          <div className="text-[10px] text-slate-500">{l.material_name}</div>
                        </td>
                        <td className="py-2 px-2 border-r border-slate-300">
                          <div>{l.customer_name}</div>
                          <div className="text-[10px] font-mono text-slate-500">
                            {l.inward_number}
                          </div>
                        </td>
                        <td className="py-2 px-2 border-r border-slate-300">
                          <div className="font-medium">{l.test_name}</div>
                          <div className="text-[10px] font-mono text-slate-500">
                            {l.test_method}
                          </div>
                        </td>
                        <td className="py-2 px-2 border-r border-slate-300 font-mono">
                          {l.test_standard}
                        </td>
                        <td className="py-2 px-2 border-r border-slate-300">{l.equipment}</td>
                        <td className="py-2 px-2 text-center font-bold font-mono text-[10px]">
                          {l.priority}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>

            {/* Special Instructions */}
            {printData.special_instructions && (
              <div className="p-3 bg-amber-50/50 border border-amber-200 rounded text-xs text-amber-900">
                <span className="font-bold">Special Quality Directives: </span>
                <span>{printData.special_instructions}</span>
              </div>
            )}

            {/* Sign-off & Chain of Custody Acceptance Block */}
            <div className="pt-6 border-t border-slate-300 grid grid-cols-2 gap-8 text-xs">
              <div className="space-y-4">
                <div className="font-semibold text-slate-700">
                  Analyst Work Acceptance Declaration:
                </div>
                <p className="text-[11px] text-slate-500 leading-relaxed">
                  I hereby acknowledge receipt of this Job Card instruction and confirm custody of
                  the traceable samples listed above. Testing will proceed strictly per the
                  designated standard test methods.
                </p>
                <div className="pt-6 border-b border-dashed border-slate-400 flex justify-between text-slate-400 text-[10px]">
                  <span>Technician Signature: {printData.technician_name}</span>
                  <span>Date & Time: ____________</span>
                </div>
              </div>

              <div className="space-y-4">
                <div className="font-semibold text-slate-700">Section Manager Authorization:</div>
                <p className="text-[11px] text-slate-500 leading-relaxed">
                  Competency verification verified. All instruments are in calibrated status and
                  valid for scope testing.
                </p>
                <div className="pt-6 border-b border-dashed border-slate-400 flex justify-between text-slate-400 text-[10px]">
                  <span>Supervisor Signature</span>
                  <span>Approval Stamp</span>
                </div>
              </div>
            </div>
          </div>
        </div>
      </DashboardShell>
    </LabGuard>
  );
}
