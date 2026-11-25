"use client";

import { useState } from "react";
import { Cpu, Play, Terminal } from "lucide-react";
import { useLabAuth } from "@/modules/auth/LabAuthProvider";
import { LabGuard } from "@/modules/auth/LabGuard";
import { DashboardShell } from "@/components/layout/DashboardShell";
import { labNavItems } from "@/modules/lab/navigation";
import { useToast } from "@/components/ui/Toast";
import { api } from "@/services/api";

interface IngestResponse {
  reading_id: string;
  execution_id: string;
  instrument_id: string;
  adapter_type: string;
  parsed_numeric_value?: number | null;
  parsed_unit_symbol?: string | null;
  raw_payload: string;
  status: string;
  ingested_at: string;
}

export default function DeviceStreamSyncPage() {
  const { user, logout } = useLabAuth();
  const { success: toastSuccess, error: toastError } = useToast();

  const [executionId, setExecutionId] = useState("");
  const [instrumentId, setInstrumentId] = useState("");
  const [adapterType, setAdapterType] = useState<"SERIAL_SCALE" | "TCP_UTM">("SERIAL_SCALE");
  const [rawPayload, setRawPayload] = useState("ST,GS,+00045.20g\r\n");
  const [parameterId, setParameterId] = useState("SAMPLE_WEIGHT");
  const [isIngesting, setIsIngesting] = useState(false);
  const [logs, setLogs] = useState<IngestResponse[]>([]);

  const handleAdapterChange = (type: "SERIAL_SCALE" | "TCP_UTM") => {
    setAdapterType(type);
    if (type === "SERIAL_SCALE") {
      setRawPayload("ST,GS,+00045.20g\r\n");
      setParameterId("SAMPLE_WEIGHT");
    } else {
      setRawPayload("UTM|LOAD:125.80kN|DISP:4.22mm|STAT:RUN");
      setParameterId("MAXIMUM_FORCE");
    }
  };

  const handleIngest = async () => {
    if (!executionId || !instrumentId) {
      toastError("Please provide both Execution ID and Instrument ID");
      return;
    }

    try {
      setIsIngesting(true);
      const res = (await api.post(`/api/v1/lab/executions/${executionId}/device-readings`, {
        instrument_id: instrumentId,
        adapter_type: adapterType,
        raw_payload: rawPayload,
        target_parameter_id: parameterId || undefined,
      })) as IngestResponse;

      toastSuccess(
        `Stream parsed: ${res.parsed_numeric_value ?? "N/A"} ${res.parsed_unit_symbol || ""}`
      );
      setLogs((prev) => [res, ...prev]);
    } catch (err: unknown) {
      toastError(err instanceof Error ? err.message : "Hardware datastream ingestion failed");
    } finally {
      setIsIngesting(false);
    }
  };

  return (
    <LabGuard>
      <DashboardShell
        portalType="lab"
        portalTitle="Laboratory Portal"
        navItems={labNavItems}
        userFullName={user?.fullName || "Staff"}
        userEmail={user?.email || ""}
        userRole="Staff"
        onLogout={logout}
      >
        <div className="space-y-6">
          {/* Header */}
          <div className="flex flex-col md:flex-row md:items-center md:justify-between gap-4 border-b border-[#EDF0F3] pb-4">
            <div>
              <div className="flex items-center gap-3">
                <Cpu className="w-6 h-6 text-[#7C3AED]" />
                <h1 className="text-xl font-bold text-[#1A202C] tracking-tight">
                  Hardware Instrument Data Stream Ingestion Console
                </h1>
              </div>
              <p className="text-xs text-[#718096] mt-0.5">
                Serial RS232 balance and TCP/IP Universal Testing Machine (UTM) datastream parser.
              </p>
            </div>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
            {/* Stream Ingestion Form */}
            <div className="bg-white border border-[#EDF0F3] rounded-xl p-5 shadow-2xs space-y-4">
              <h2 className="text-xs font-bold text-[#718096] uppercase tracking-wider">
                Datastream Configuration & Payload Injection
              </h2>

              <div className="space-y-3 text-xs">
                <div>
                  <label className="block font-semibold text-[#4A5568] mb-1">
                    Target Execution UUID <span className="text-red-500">*</span>
                  </label>
                  <input
                    type="text"
                    value={executionId}
                    onChange={(e) => setExecutionId(e.target.value)}
                    placeholder="Enter active TestExecution UUID..."
                    className="w-full text-xs border border-[#EDF0F3] rounded-lg p-2.5 bg-white text-[#1A202C]"
                  />
                </div>

                <div>
                  <label className="block font-semibold text-[#4A5568] mb-1">
                    Instrument UUID <span className="text-red-500">*</span>
                  </label>
                  <input
                    type="text"
                    value={instrumentId}
                    onChange={(e) => setInstrumentId(e.target.value)}
                    placeholder="Enter instrument UUID from equipment master..."
                    className="w-full text-xs border border-[#EDF0F3] rounded-lg p-2.5 bg-white text-[#1A202C]"
                  />
                </div>

                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label className="block font-semibold text-[#4A5568] mb-1">
                      Hardware Adapter
                    </label>
                    <select
                      value={adapterType}
                      onChange={(e) =>
                        handleAdapterChange(e.target.value as "SERIAL_SCALE" | "TCP_UTM")
                      }
                      className="w-full text-xs border border-[#EDF0F3] rounded-lg p-2.5 bg-white text-[#1A202C]"
                    >
                      <option value="SERIAL_SCALE">Serial Scale (RS-232 / ASCII)</option>
                      <option value="TCP_UTM">TCP/IP UTM (Tensile Machine)</option>
                    </select>
                  </div>
                  <div>
                    <label className="block font-semibold text-[#4A5568] mb-1">
                      Target Parameter Code
                    </label>
                    <input
                      type="text"
                      value={parameterId}
                      onChange={(e) => setParameterId(e.target.value)}
                      placeholder="e.g. SAMPLE_WEIGHT"
                      className="w-full text-xs border border-[#EDF0F3] rounded-lg p-2.5 bg-white text-[#1A202C]"
                    />
                  </div>
                </div>

                <div>
                  <label className="block font-semibold text-[#4A5568] mb-1">
                    Raw Hardware Bytes / Datastream
                  </label>
                  <textarea
                    rows={3}
                    value={rawPayload}
                    onChange={(e) => setRawPayload(e.target.value)}
                    className="w-full text-xs font-mono border border-[#EDF0F3] rounded-lg p-2.5 bg-slate-900 text-emerald-400"
                  />
                </div>

                <button
                  type="button"
                  onClick={handleIngest}
                  disabled={isIngesting}
                  className="w-full py-2.5 text-xs font-semibold bg-[#7C3AED] text-white rounded-lg hover:bg-[#6D28D9] flex items-center justify-center gap-1.5 shadow-sm"
                >
                  <Play className={`w-3.5 h-3.5 ${isIngesting ? "animate-spin" : ""}`} />
                  {isIngesting ? "Ingesting..." : "Ingest & Parse Hardware Stream"}
                </button>
              </div>
            </div>

            {/* Ingestion Stream Logs */}
            <div className="bg-white border border-[#EDF0F3] rounded-xl p-5 shadow-2xs space-y-4">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2 text-xs font-bold text-[#1A202C]">
                  <Terminal className="w-4 h-4 text-[#003EED]" />
                  <span>Hardware Ingestion Stream Monitor</span>
                </div>
                <span className="text-3xs text-[#718096]">{logs.length} readings parsed</span>
              </div>

              {logs.length > 0 ? (
                <div className="space-y-3 max-h-[460px] overflow-y-auto">
                  {logs.map((log) => (
                    <div
                      key={log.reading_id}
                      className="p-3 bg-[#F8FAFC] border border-[#EDF0F3] rounded-xl space-y-2 text-xs"
                    >
                      <div className="flex items-center justify-between">
                        <span className="font-bold text-[#1A202C]">{log.adapter_type}</span>
                        <span className="text-3xs font-mono text-[#718096]">
                          {new Date(log.ingested_at).toLocaleTimeString()}
                        </span>
                      </div>

                      <div className="flex items-baseline gap-2">
                        <span className="text-lg font-black text-emerald-600">
                          {log.parsed_numeric_value ?? "—"}
                        </span>
                        <span className="text-xs font-semibold text-[#718096]">
                          {log.parsed_unit_symbol || ""}
                        </span>
                        <span className="ml-auto text-3xs font-bold text-[#003EED] bg-blue-50 px-2 py-0.5 rounded border border-blue-200">
                          {log.status}
                        </span>
                      </div>

                      <div className="text-3xs font-mono bg-slate-900 text-slate-300 p-2 rounded">
                        {log.raw_payload}
                      </div>
                    </div>
                  ))}
                </div>
              ) : (
                <div className="p-8 text-center border-2 border-dashed border-[#EDF0F3] rounded-xl space-y-2">
                  <Terminal className="w-8 h-8 mx-auto text-[#CBD5E1]" />
                  <p className="text-xs text-[#718096]">
                    No hardware readings ingested in this session yet.
                  </p>
                </div>
              )}
            </div>
          </div>
        </div>
      </DashboardShell>
    </LabGuard>
  );
}
