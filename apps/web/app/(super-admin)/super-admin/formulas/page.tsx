"use client";

import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  Calculator,
  CheckCircle2,
  Code2,
  Play,
  Plus,
  RefreshCw,
  Search,
  ShieldCheck,
  Trash2,
  Zap,
} from "lucide-react";
import { api } from "@/services/api";
import { useSuperAdminAuth } from "@/modules/auth/SuperAdminAuthProvider";
import { SuperAdminGuard } from "@/modules/auth/SuperAdminGuard";
import { DashboardShell } from "@/components/layout/DashboardShell";
import { superAdminNavItems } from "@/modules/super-admin/navigation";
import { DataTable, type Column } from "@/components/ui/DataTable";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { ConfirmationDialog } from "@/components/ui/ConfirmationDialog";
import { useToast } from "@/components/ui/Toast";
import type { FormulaItem, SandboxExecutionResult } from "@lims/shared-types";

export default function FormulasSandboxPage() {
  const { admin, logout } = useSuperAdminAuth();
  const { success: toastSuccess, error: toastError } = useToast();
  const queryClient = useQueryClient();

  const [search, setSearch] = useState("");
  const page = 1;
  const pageSize = 10;
  const [isModalOpen, setIsModalOpen] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [formulaToDelete, setFormulaToDelete] = useState<FormulaItem | null>(null);
  const [isDeleting, setIsDeleting] = useState(false);

  // Sandbox state (normal key/value inputs synced from expression, no JSON required)
  const [sandboxExpr, setSandboxExpr] = useState("(load * 1000) / (length * width)");
  const [paramRows, setParamRows] = useState<Array<{ key: string; value: string }>>([
    { key: "load", value: "450" },
    { key: "length", value: "150" },
    { key: "width", value: "150" },
  ]);
  const [sandboxResult, setSandboxResult] = useState<SandboxExecutionResult | null>(null);
  const [isExecuting, setIsExecuting] = useState(false);

  const RESERVED_EXPR_TOKENS = new Set([
    "round",
    "abs",
    "min",
    "max",
    "math",
    "sqrt",
    "pow",
    "sum",
    "pi",
    "e",
    "true",
    "false",
    "and",
    "or",
    "not",
  ]);

  const extractExpressionVars = (expr: string): string[] => {
    const cleaned = expr.replace(/math\.[a-zA-Z_][a-zA-Z0-9_]*/g, " ");
    const matches = cleaned.match(/\b[a-zA-Z_][a-zA-Z0-9_]*\b/g) || [];
    const seen = new Set<string>();
    const vars: string[] = [];
    for (const token of matches) {
      if (!RESERVED_EXPR_TOKENS.has(token) && !seen.has(token)) {
        seen.add(token);
        vars.push(token);
      }
    }
    return vars;
  };

  const handleExprChange = (nextExpr: string) => {
    setSandboxExpr(nextExpr);
    const detected = extractExpressionVars(nextExpr);
    if (detected.length > 0) {
      setParamRows((prev) => {
        const prevMap = new Map(prev.map((r) => [r.key.trim(), r.value]));
        const nextRows = detected.map((v) => ({ key: v, value: prevMap.get(v) ?? "" }));
        const extraRows = prev.filter((r) => r.key.trim() && !detected.includes(r.key.trim()));
        return [...nextRows, ...extraRows];
      });
    }
  };

  // Create Formula Form
  const [formulaForm, setFormulaForm] = useState({
    code: "",
    name: "",
    return_unit: "N/mm²",
    expression: "(P * 1000) / (L * B)",
    description: "",
  });

  const {
    data: formulasData,
    isLoading,
    refetch,
    isFetching,
  } = useQuery({
    queryKey: ["super-admin", "formulas", { search, page, pageSize }],
    queryFn: () =>
      api.getSuperAdminFormulas({
        search: search.trim() || undefined,
        page,
        page_size: pageSize,
      }),
  });

  const handleExecuteSandbox = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      setIsExecuting(true);
      const parsedParams: Record<string, number | string> = {};
      for (const row of paramRows) {
        const key = row.key.trim();
        const rawVal = row.value.trim();
        if (!key) continue;
        if (rawVal === "") {
          toastError("Missing Parameter Value", `Please enter a value for parameter "${key}".`);
          return;
        }
        const num = Number(rawVal);
        parsedParams[key] = Number.isNaN(num) ? rawVal : num;
      }

      const res = await api.executeFormulaSandbox({
        expression: sandboxExpr.trim(),
        inputs: parsedParams,
        parameters: parsedParams,
      });

      if (res && res.success === false && res.error) {
        toastError("Evaluation Error", res.error);
        setSandboxResult(res);
        return;
      }

      setSandboxResult(res);
      toastSuccess("Evaluated", `Formula evaluated to: ${res.result}`);
    } catch (err: any) {
      toastError(
        "Sandbox Execution Failed",
        err?.message || "Execution blocked or evaluation error."
      );
      setSandboxResult(null);
    } finally {
      setIsExecuting(false);
    }
  };

  const handleCreateFormula = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!formulaForm.code || !formulaForm.name || !formulaForm.expression) {
      toastError("Validation Error", "Formula code, name, and expression are required.");
      return;
    }

    try {
      setIsSubmitting(true);
      await api.createSuperAdminFormula({
        code: formulaForm.code.toUpperCase().trim(),
        name: formulaForm.name.trim(),
        return_unit: formulaForm.return_unit.trim() || undefined,
        expression: formulaForm.expression.trim(),
        description: formulaForm.description.trim() || undefined,
      });

      toastSuccess("Master Formula Created", `${formulaForm.name} registered and published.`);
      setIsModalOpen(false);
      setFormulaForm({
        code: "",
        name: "",
        return_unit: "N/mm²",
        expression: "(P * 1000) / (L * B)",
        description: "",
      });
      refetch();
    } catch (err: any) {
      toastError("Failed to Create Formula", err?.message || "An error occurred.");
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleDeleteFormula = async () => {
    if (!formulaToDelete) return;
    try {
      setIsDeleting(true);
      await api.deleteSuperAdminFormula(formulaToDelete.id);
      toastSuccess(
        "Formula Deleted",
        `Formula "${formulaToDelete.name}" (${formulaToDelete.code}) was permanently deleted and unlinked.`
      );
      setFormulaToDelete(null);
      queryClient.invalidateQueries({ queryKey: ["super-admin", "formulas"] });
      queryClient.invalidateQueries({ queryKey: ["super-admin", "master-tests"] });
    } catch (err: any) {
      toastError("Delete Failed", err?.message || "Failed to delete formula.");
    } finally {
      setIsDeleting(false);
    }
  };

  const columns: Column<FormulaItem>[] = [
    {
      key: "code",
      header: "Formula Code",
      render: (f) => (
        <span className="font-mono font-semibold text-xs text-blue-700 bg-blue-50 border border-blue-200 px-2 py-0.5 rounded">
          {f.code}
        </span>
      ),
    },
    {
      key: "name",
      header: "Name & Scope",
      render: (f) => (
        <div>
          <div className="font-medium text-slate-900 text-sm">{f.name}</div>
          {f.description && (
            <div className="text-xs text-slate-500 line-clamp-1 mt-0.5">{f.description}</div>
          )}
        </div>
      ),
    },
    {
      key: "current_expression",
      header: "Expression",
      render: (f) => (
        <code className="text-xs font-mono font-medium text-purple-700 bg-purple-50 px-2 py-0.5 rounded border border-purple-200">
          {f.current_expression || "—"}
        </code>
      ),
    },
    {
      key: "return_unit",
      header: "Unit",
      render: (f) => (
        <span className="font-mono text-xs font-semibold text-slate-700">
          {f.return_unit || "DIMENSIONLESS"}
        </span>
      ),
    },
    {
      key: "current_version_number",
      header: "Version",
      render: (f) => (
        <span className="inline-flex items-center px-2 py-0.5 rounded text-[11px] font-bold bg-slate-100 text-slate-700">
          v{f.current_version_number || 1}
        </span>
      ),
    },
    {
      key: "is_active",
      header: "Status",
      render: (f) => <StatusBadge status={f.is_active ? "ACTIVE" : "INACTIVE"} size="sm" />,
    },
    {
      key: "actions",
      header: "Actions",
      className: "text-right",
      render: (f) => (
        <div className="flex items-center justify-end">
          <button
            type="button"
            title={`Delete ${f.name}`}
            onClick={() => setFormulaToDelete(f)}
            className="p-1.5 text-slate-400 hover:text-red-600 hover:bg-red-50 rounded-lg transition"
          >
            <Trash2 className="w-4 h-4" />
          </button>
        </div>
      ),
    },
  ];

  return (
    <SuperAdminGuard>
      <DashboardShell
        portalType="super-admin"
        portalTitle="Imperium Master Admin"
        navItems={superAdminNavItems}
        userFullName={admin?.fullName || "Platform Super Admin"}
        userEmail={admin?.email || "admin@imperium.local"}
        userRole="Central Master Admin"
        onLogout={logout}
      >
        <div className="max-w-7xl mx-auto space-y-6 p-6">
          {/* Header */}
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-slate-200 pb-5">
            <div>
              <h1 className="text-2xl font-bold tracking-tight text-slate-900 flex items-center gap-2">
                <Calculator className="w-6 h-6 text-blue-600" />
                Formulas Calculation Sandbox & Master Versioning
              </h1>
              <p className="text-sm text-slate-500 mt-1">
                Safe AST-validated algebraic evaluation engine with zero-trust sandboxing and
                immutable lifecycle versions.
              </p>
            </div>
            <div className="flex items-center gap-3">
              <button
                type="button"
                onClick={() => refetch()}
                disabled={isFetching}
                className="inline-flex items-center gap-1.5 px-3 py-2 text-xs font-medium text-slate-700 bg-white border border-slate-300 rounded-lg hover:bg-slate-50 transition shadow-sm disabled:opacity-50"
              >
                <RefreshCw className={`w-3.5 h-3.5 ${isFetching ? "animate-spin" : ""}`} />
                Refresh
              </button>
              <button
                type="button"
                onClick={() => setIsModalOpen(true)}
                className="inline-flex items-center gap-1.5 px-4 py-2 text-xs font-medium text-white bg-blue-600 rounded-lg hover:bg-blue-700 transition shadow-sm"
              >
                <Plus className="w-4 h-4" />
                Create Platform Formula
              </button>
            </div>
          </div>

          {/* Safe AST Sandbox Execution Widget */}
          <div className="bg-gradient-to-br from-slate-900 to-slate-800 text-white p-6 rounded-2xl shadow-lg border border-slate-700">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between pb-4 border-b border-slate-700/80 gap-3">
              <div className="flex items-center gap-2.5">
                <div className="p-2 bg-blue-500/20 text-blue-400 rounded-lg border border-blue-500/30">
                  <Zap className="w-5 h-5 text-blue-400" />
                </div>
                <div>
                  <h3 className="text-base font-bold text-white flex items-center gap-2">
                    Safe Formula Calculation AST Sandbox
                  </h3>
                  <p className="text-xs text-slate-400">
                    Executes pure arithmetic AST without access to OS, builtins, __subclasses__, or
                    eval.
                  </p>
                </div>
              </div>

              <div className="flex items-center gap-2">
                <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full text-[11px] font-semibold bg-emerald-500/20 text-emerald-300 border border-emerald-500/30">
                  <ShieldCheck className="w-3.5 h-3.5" />
                  AST Whitelist Enforced
                </span>
              </div>
            </div>

            <form onSubmit={handleExecuteSandbox} className="mt-5 space-y-4">
              <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
                <div>
                  <label className="block text-xs font-semibold text-slate-300 mb-1.5 flex items-center justify-between">
                    <span>Mathematical Expression (Python AST Syntax)</span>
                    <span className="text-[10px] text-slate-400 font-mono">
                      e.g. (P * 1000) / A
                    </span>
                  </label>
                  <input
                    type="text"
                    required
                    value={sandboxExpr}
                    onChange={(e) => handleExprChange(e.target.value)}
                    className="w-full px-3.5 py-2.5 text-xs font-mono bg-slate-950 border border-slate-700 rounded-xl text-blue-300 focus:outline-none focus:ring-2 focus:ring-blue-500"
                    placeholder="e.g. (load * 1000) / (length * width)"
                  />
                </div>

                <div>
                  <div className="flex items-center justify-between mb-1.5">
                    <label className="text-xs font-semibold text-slate-300">
                      Test Parameter Values
                    </label>
                    <button
                      type="button"
                      onClick={() => setParamRows((prev) => [...prev, { key: "", value: "" }])}
                      className="inline-flex items-center gap-1 text-[11px] font-semibold text-blue-300 hover:text-blue-200"
                    >
                      <Plus className="w-3 h-3" />
                      Add Parameter
                    </button>
                  </div>
                  <div className="space-y-2 max-h-40 overflow-y-auto pr-1">
                    {paramRows.length === 0 ? (
                      <div className="text-xs text-slate-400 bg-slate-950/70 border border-slate-700 rounded-xl px-3 py-2.5">
                        No variables detected. Click &quot;Add Parameter&quot; if needed.
                      </div>
                    ) : (
                      paramRows.map((row, idx) => (
                        <div key={idx} className="grid grid-cols-12 gap-2 items-center">
                          <input
                            type="text"
                            value={row.key}
                            onChange={(e) =>
                              setParamRows((prev) =>
                                prev.map((r, i) => (i === idx ? { ...r, key: e.target.value } : r))
                              )
                            }
                            placeholder="Parameter (e.g. load)"
                            className="col-span-5 px-3 py-2 text-xs font-mono bg-slate-950 border border-slate-700 rounded-xl text-slate-200 focus:outline-none focus:ring-2 focus:ring-blue-500"
                          />
                          <input
                            type="number"
                            step="any"
                            value={row.value}
                            onChange={(e) =>
                              setParamRows((prev) =>
                                prev.map((r, i) =>
                                  i === idx ? { ...r, value: e.target.value } : r
                                )
                              )
                            }
                            placeholder="Numeric value (e.g. 450)"
                            className="col-span-6 px-3 py-2 text-xs font-mono bg-slate-950 border border-slate-700 rounded-xl text-amber-300 focus:outline-none focus:ring-2 focus:ring-blue-500"
                          />
                          <button
                            type="button"
                            onClick={() => setParamRows((prev) => prev.filter((_, i) => i !== idx))}
                            title="Remove parameter"
                            className="col-span-1 p-2 text-slate-400 hover:text-rose-400 transition flex justify-center"
                          >
                            <Trash2 className="w-3.5 h-3.5" />
                          </button>
                        </div>
                      ))
                    )}
                  </div>
                </div>
              </div>

              <div className="flex items-center justify-between pt-2">
                <div className="text-xs text-slate-400 flex items-center gap-1.5">
                  <Code2 className="w-4 h-4 text-slate-500" />
                  <span>
                    Allowed: +, -, *, /, //, %, **, round(), abs(), min(), max(), math.sqrt()
                  </span>
                </div>
                <button
                  type="submit"
                  disabled={isExecuting}
                  className="px-5 py-2 text-xs font-bold text-white bg-blue-600 hover:bg-blue-500 rounded-xl transition shadow-md flex items-center gap-2 disabled:opacity-50"
                >
                  <Play
                    className={`w-3.5 h-3.5 fill-current ${isExecuting ? "animate-pulse" : ""}`}
                  />
                  {isExecuting ? "Executing Sandbox..." : "Evaluate in Sandbox"}
                </button>
              </div>
            </form>

            {/* Live Sandbox Execution Output */}
            {sandboxResult && (
              <div
                className={`mt-5 p-4 rounded-xl border flex flex-col md:flex-row items-center justify-between gap-4 animate-in fade-in ${
                  sandboxResult.success === false
                    ? "bg-rose-950/80 border-rose-800"
                    : "bg-slate-950/80 border-slate-700"
                }`}
              >
                <div className="flex items-center gap-3">
                  {sandboxResult.success === false ? (
                    <AlertTriangle className="w-5 h-5 text-rose-400 shrink-0" />
                  ) : (
                    <CheckCircle2 className="w-5 h-5 text-emerald-400 shrink-0" />
                  )}
                  <div>
                    <div className="text-xs text-slate-400 font-medium">
                      {sandboxResult.success === false
                        ? "Evaluation Error:"
                        : "Computed Evaluation Result:"}
                    </div>
                    <div
                      className={`font-bold font-mono ${
                        sandboxResult.success === false
                          ? "text-rose-300 text-sm"
                          : "text-emerald-300 text-xl"
                      }`}
                    >
                      {sandboxResult.success === false
                        ? sandboxResult.error
                        : String(sandboxResult.result)}
                    </div>
                  </div>
                </div>

                <div className="flex items-center gap-3 text-xs">
                  <div className="px-3 py-1.5 rounded-lg bg-slate-900 border border-slate-800 text-slate-300 font-mono">
                    Elapsed:{" "}
                    <span className="text-white font-bold">
                      {sandboxResult.execution_time_ms} ms
                    </span>
                  </div>
                  <div
                    className={`px-3 py-1.5 rounded-lg font-semibold ${
                      sandboxResult.success === false
                        ? "bg-rose-950/60 border border-rose-800/60 text-rose-300"
                        : "bg-emerald-950/60 border border-emerald-800/60 text-emerald-300"
                    }`}
                  >
                    AST Whitelist: {sandboxResult.success === false ? "REJECTED" : "VERIFIED"}
                  </div>
                </div>
              </div>
            )}
          </div>

          {/* Search Bar */}
          <div className="bg-white p-4 rounded-xl border border-slate-200 shadow-sm flex items-center justify-between gap-4">
            <div className="relative w-full md:w-80">
              <Search className="w-4 h-4 absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" />
              <input
                type="text"
                placeholder="Search master formulas..."
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                className="w-full pl-9 pr-4 py-2 text-xs rounded-lg border border-slate-300 focus:outline-none focus:ring-2 focus:ring-blue-500 bg-white text-slate-900"
              />
            </div>
            <span className="text-xs text-slate-500">
              Central equations automatically linked to test parameters and automated datasheets.
            </span>
          </div>

          {/* Table */}
          <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
            <DataTable
              columns={columns}
              data={(formulasData?.items || (formulasData as any)?.formulas || []).map(
                (f: any) => ({
                  ...f,
                  current_expression:
                    f.current_expression ||
                    f.current_version?.expression ||
                    f.versions?.[0]?.expression ||
                    "—",
                  return_unit:
                    f.return_unit ||
                    f.current_version?.output_unit_symbol ||
                    f.versions?.[0]?.output_unit_symbol ||
                    "DIMENSIONLESS",
                  current_version_number:
                    f.current_version_number ||
                    f.current_version?.version_number ||
                    f.versions?.[0]?.version_number ||
                    1,
                })
              )}
              isLoading={isLoading}
              emptyTitle="No formulas found"
              emptyDescription="No calculation formulas match your query."
            />
          </div>
        </div>

        {/* Create Formula Modal */}
        {isModalOpen && (
          <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 backdrop-blur-sm p-4">
            <div className="bg-white rounded-2xl max-w-lg w-full p-6 shadow-2xl border border-slate-200 animate-in fade-in zoom-in duration-150">
              <div className="flex items-center justify-between pb-4 border-b border-slate-200">
                <h3 className="text-lg font-bold text-slate-900 flex items-center gap-2">
                  <Calculator className="w-5 h-5 text-blue-600" />
                  Register Master Calculation Formula
                </h3>
                <button
                  type="button"
                  onClick={() => setIsModalOpen(false)}
                  className="text-slate-400 hover:text-slate-600 text-sm font-semibold p-1"
                >
                  ✕
                </button>
              </div>

              <form onSubmit={handleCreateFormula} className="space-y-4 pt-4">
                <div className="grid grid-cols-2 gap-4">
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">
                      Formula Code *
                    </label>
                    <input
                      type="text"
                      required
                      placeholder="e.g. FORM-CUB-001"
                      value={formulaForm.code}
                      onChange={(e) => setFormulaForm({ ...formulaForm, code: e.target.value })}
                      className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500 uppercase font-mono"
                    />
                  </div>
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">
                      Result Return Unit *
                    </label>
                    <input
                      type="text"
                      required
                      placeholder="e.g. N/mm², MPa, %"
                      value={formulaForm.return_unit}
                      onChange={(e) =>
                        setFormulaForm({ ...formulaForm, return_unit: e.target.value })
                      }
                      className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500 font-mono"
                    />
                  </div>
                </div>

                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">
                    Formula Full Name *
                  </label>
                  <input
                    type="text"
                    required
                    placeholder="e.g. Concrete Compressive Strength Calculation"
                    value={formulaForm.name}
                    onChange={(e) => setFormulaForm({ ...formulaForm, name: e.target.value })}
                    className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500"
                  />
                </div>

                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">
                    Algebraic Expression *
                  </label>
                  <input
                    type="text"
                    required
                    placeholder="e.g. (P * 1000) / (L * B)"
                    value={formulaForm.expression}
                    onChange={(e) => setFormulaForm({ ...formulaForm, expression: e.target.value })}
                    className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500 font-mono text-purple-700 bg-purple-50/30"
                  />
                </div>

                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">
                    Scope & References
                  </label>
                  <textarea
                    rows={2}
                    placeholder="Standard references (IS 516), notes on parameters..."
                    value={formulaForm.description}
                    onChange={(e) =>
                      setFormulaForm({ ...formulaForm, description: e.target.value })
                    }
                    className="w-full px-3 py-2 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500"
                  />
                </div>

                <div className="flex items-center justify-end gap-3 pt-4 border-t border-slate-200">
                  <button
                    type="button"
                    onClick={() => setIsModalOpen(false)}
                    className="px-4 py-2 text-xs font-medium text-slate-600 hover:bg-slate-100 rounded-lg transition"
                  >
                    Cancel
                  </button>
                  <button
                    type="submit"
                    disabled={isSubmitting}
                    className="px-5 py-2 text-xs font-medium text-white bg-blue-600 hover:bg-blue-700 rounded-lg transition shadow-sm disabled:opacity-50"
                  >
                    {isSubmitting ? "Creating..." : "Save Master Formula"}
                  </button>
                </div>
              </form>
            </div>
          </div>
        )}
        {/* Delete Formula Confirmation Dialog */}
        <ConfirmationDialog
          isOpen={!!formulaToDelete}
          onClose={() => setFormulaToDelete(null)}
          onConfirm={handleDeleteFormula}
          title="Delete Calculation Formula"
          description={`Are you sure you want to permanently delete formula "${formulaToDelete?.name}" (${formulaToDelete?.code})? This action will permanently remove this formula and automatically unlink it wherever it is currently linked (such as in Master Tests and Datasheet templates).`}
          confirmText="Delete Formula"
          variant="danger"
          isLoading={isDeleting}
        />
      </DashboardShell>
    </SuperAdminGuard>
  );
}
