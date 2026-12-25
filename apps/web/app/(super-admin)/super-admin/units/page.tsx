"use client";

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  ArrowRightLeft,
  Calculator,
  CheckCircle2,
  Filter,
  Plus,
  RefreshCw,
  Scale,
} from "lucide-react";
import { api } from "@/services/api";
import { useSuperAdminAuth } from "@/modules/auth/SuperAdminAuthProvider";
import { SuperAdminGuard } from "@/modules/auth/SuperAdminGuard";
import { DashboardShell } from "@/components/layout/DashboardShell";
import { superAdminNavItems } from "@/modules/super-admin/navigation";
import { DataTable, type Column } from "@/components/ui/DataTable";
import { useToast } from "@/components/ui/Toast";
import type { MeasurementUnitItem, ConvertUnitResult } from "@lims/shared-types";

export default function MeasurementUnitsPage() {
  const { admin, logout } = useSuperAdminAuth();
  const { success: toastSuccess, error: toastError } = useToast();

  const [dimensionFilter, setDimensionFilter] = useState("ALL");
  const [isModalOpen, setIsModalOpen] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);

  // Conversion sandbox state
  const [convertValue, setConvertValue] = useState<number>(100);
  const [sourceUnit, setSourceUnit] = useState("kN");
  const [targetUnit, setTargetUnit] = useState("N");
  const [conversionResult, setConversionResult] = useState<ConvertUnitResult | null>(null);
  const [isConverting, setIsConverting] = useState(false);

  // Unit creation form
  const [unitForm, setUnitForm] = useState({
    name: "",
    symbol: "",
    dimension: "FORCE",
    base_unit_symbol: "N",
    conversion_factor_to_base: 1000,
    conversion_offset: 0,
  });

  const {
    data: units = [],
    isLoading,
    refetch,
    isFetching,
  } = useQuery({
    queryKey: ["super-admin", "units", { dimensionFilter }],
    queryFn: () =>
      api.getSuperAdminUnits({
        dimension: dimensionFilter !== "ALL" ? dimensionFilter : undefined,
      }),
  });

  const handleConvert = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!sourceUnit || !targetUnit) return;
    try {
      setIsConverting(true);
      const res = await api.convertUnits({
        value: Number(convertValue),
        source_unit: sourceUnit.trim(),
        target_unit: targetUnit.trim(),
      });
      setConversionResult(res);
      toastSuccess(
        "Converted",
        `${convertValue} ${sourceUnit} = ${res.converted_value} ${targetUnit}`
      );
    } catch (err: any) {
      toastError("Conversion Failed", err?.message || "Units incompatible or not found.");
      setConversionResult(null);
    } finally {
      setIsConverting(false);
    }
  };

  const handleCreateUnit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!unitForm.name || !unitForm.symbol) {
      toastError("Validation Error", "Name and symbol are required.");
      return;
    }
    try {
      setIsSubmitting(true);
      await api.createSuperAdminUnit({
        name: unitForm.name.trim(),
        symbol: unitForm.symbol.trim(),
        dimension: unitForm.dimension,
        base_unit_symbol: unitForm.base_unit_symbol.trim(),
        conversion_factor_to_base: Number(unitForm.conversion_factor_to_base),
        conversion_offset: Number(unitForm.conversion_offset || 0),
      });
      toastSuccess("Unit Registered", `${unitForm.symbol} added to platform units.`);
      setIsModalOpen(false);
      setUnitForm({
        name: "",
        symbol: "",
        dimension: "FORCE",
        base_unit_symbol: "N",
        conversion_factor_to_base: 1000,
        conversion_offset: 0,
      });
      refetch();
    } catch (err: any) {
      toastError("Creation Failed", err?.message || "An error occurred.");
    } finally {
      setIsSubmitting(false);
    }
  };

  const columns: Column<MeasurementUnitItem>[] = [
    {
      key: "symbol",
      header: "Unit Symbol",
      render: (u) => (
        <span className="font-mono font-bold text-sm text-primary bg-status-info-tint border border-primary/20 px-2.5 py-1 rounded">
          {u.symbol}
        </span>
      ),
    },
    {
      key: "name",
      header: "Descriptive Name",
      render: (u) => <div className="font-medium text-ink text-sm">{u.name}</div>,
    },
    {
      key: "dimension",
      header: "Physical Dimension",
      render: (u) => (
        <span className="inline-flex items-center px-2 py-0.5 rounded text-xs font-semibold bg-surface-muted text-ink-muted">
          {u.dimension}
        </span>
      ),
    },
    {
      key: "base_unit_symbol",
      header: "Base SI Unit",
      render: (u) => (
        <span className="font-mono text-xs font-medium text-ink-muted">{u.base_unit_symbol}</span>
      ),
    },
    {
      key: "conversion_factor_to_base",
      header: "Conversion Factor",
      render: (u) => (
        <div className="font-mono text-xs text-ink-muted">
          &times; {u.conversion_factor_to_base}
          {u.conversion_offset ? ` + ${u.conversion_offset}` : ""}
        </div>
      ),
    },
    {
      key: "is_system",
      header: "Authority",
      render: (u) => (
        <span
          className={`inline-flex items-center px-2 py-0.5 rounded text-[11px] font-medium ${
            u.is_system
              ? "bg-surface-muted text-ink border border-line-strong"
              : "bg-status-warning-tint text-status-warning-ink border border-signal-yellow/40"
          }`}
        >
          {u.is_system ? "System SI Blueprint" : "Tenant Custom"}
        </span>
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
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-line pb-5">
            <div>
              <h1 className="text-2xl font-bold tracking-tight text-ink flex items-center gap-2">
                <Scale className="w-6 h-6 text-primary" />
                Measurement Units & Conversions Master
              </h1>
              <p className="text-sm text-ink-muted mt-1">
                Central SI units catalogue, dimension verification factors, and live conversion
                sandbox.
              </p>
            </div>
            <div className="flex items-center gap-3">
              <button
                type="button"
                onClick={() => refetch()}
                disabled={isFetching}
                className="inline-flex items-center gap-1.5 px-3 py-2 text-xs font-medium text-ink-muted bg-white border border-line-strong rounded-lg hover:bg-surface-subtle transition disabled:opacity-50"
              >
                <RefreshCw className={`w-3.5 h-3.5 ${isFetching ? "animate-spin" : ""}`} />
                Refresh
              </button>
              <button
                type="button"
                onClick={() => setIsModalOpen(true)}
                className="inline-flex items-center gap-1.5 px-4 py-2 text-xs font-medium text-white bg-primary rounded-lg hover:bg-primary-700 transition"
              >
                <Plus className="w-4 h-4" />
                Add System Unit
              </button>
            </div>
          </div>

          {/* Live Unit Conversion Calculator Widget */}
          <div className="bg-surface-subtle p-5 rounded-xl border border-line">
            <div className="flex items-center justify-between mb-4">
              <div className="flex items-center gap-2">
                <div className="p-2 bg-primary text-white rounded-lg">
                  <ArrowRightLeft className="w-4 h-4" />
                </div>
                <div>
                  <h3 className="text-sm font-bold text-ink">
                    Live SI Dimensional Conversion Sandbox
                  </h3>
                  <p className="text-xs text-ink-muted">
                    Test linear multiplier and affine offset conversions with dimensional integrity
                    checks.
                  </p>
                </div>
              </div>
              <span className="text-xs font-semibold px-2 py-0.5 bg-status-info-tint text-primary-800 rounded">
                ISO 80000-1 Compliant
              </span>
            </div>

            <form
              onSubmit={handleConvert}
              className="grid grid-cols-1 sm:grid-cols-4 gap-3 items-end"
            >
              <div>
                <label className="block text-xs font-semibold text-ink-muted mb-1">
                  Source Value
                </label>
                <input
                  type="number"
                  step="any"
                  required
                  value={convertValue}
                  onChange={(e) => setConvertValue(Number(e.target.value))}
                  className="w-full px-3 py-2 text-xs border border-line-strong rounded-lg focus:outline-none focus:ring-2 focus:ring-primary/15 bg-white text-ink font-mono"
                />
              </div>

              <div>
                <label className="block text-xs font-semibold text-ink-muted mb-1">
                  From Unit Symbol
                </label>
                <input
                  type="text"
                  required
                  placeholder="e.g. kN, MPa, cm"
                  value={sourceUnit}
                  onChange={(e) => setSourceUnit(e.target.value)}
                  className="w-full px-3 py-2 text-xs border border-line-strong rounded-lg focus:outline-none focus:ring-2 focus:ring-primary/15 bg-white text-ink font-mono"
                />
              </div>

              <div>
                <label className="block text-xs font-semibold text-ink-muted mb-1">
                  To Unit Symbol
                </label>
                <input
                  type="text"
                  required
                  placeholder="e.g. N, psi, mm"
                  value={targetUnit}
                  onChange={(e) => setTargetUnit(e.target.value)}
                  className="w-full px-3 py-2 text-xs border border-line-strong rounded-lg focus:outline-none focus:ring-2 focus:ring-primary/15 bg-white text-ink font-mono"
                />
              </div>

              <div>
                <button
                  type="submit"
                  disabled={isConverting}
                  className="w-full px-4 py-2 text-xs font-semibold text-white bg-primary hover:bg-primary-700 rounded-lg transition flex items-center justify-center gap-1.5 disabled:opacity-50"
                >
                  <Calculator className="w-3.5 h-3.5" />
                  {isConverting ? "Evaluating..." : "Convert Unit"}
                </button>
              </div>
            </form>

            {/* Live Result Box */}
            {conversionResult && (
              <div className="mt-4 p-4 bg-white rounded-xl border border-primary/20 flex flex-col sm:flex-row items-center justify-between gap-3  animate-in fade-in">
                <div className="flex items-center gap-3">
                  <CheckCircle2 className="w-5 h-5 text-status-success shrink-0" />
                  <div>
                    <div className="text-xs text-ink-muted font-medium">
                      Calculated Dimension:{" "}
                      <span className="font-semibold text-ink">{conversionResult.dimension}</span>
                    </div>
                    <div className="text-lg font-bold font-mono text-ink">
                      {convertValue} {conversionResult.source_unit} ={" "}
                      <span className="text-primary">
                        {conversionResult.converted_value} {conversionResult.target_unit}
                      </span>
                    </div>
                  </div>
                </div>
                <div className="text-xs text-ink-muted font-mono bg-canvas px-3 py-1.5 rounded-lg border border-line">
                  {conversionResult.formula_used}
                </div>
              </div>
            )}
          </div>

          {/* Dimension Filter Tabs */}
          <div className="bg-white p-4 rounded-xl border border-line flex flex-wrap items-center gap-2">
            <span className="text-xs font-semibold text-ink-muted mr-2 flex items-center gap-1">
              <Filter className="w-3.5 h-3.5" /> Filter Dimension:
            </span>
            {[
              "ALL",
              "FORCE",
              "PRESSURE",
              "LENGTH",
              "MASS",
              "TEMPERATURE",
              "TIME",
              "AREA",
              "VOLUME",
              "PERCENTAGE",
              "DIMENSIONLESS",
            ].map((dim) => (
              <button
                key={dim}
                type="button"
                onClick={() => setDimensionFilter(dim)}
                className={`px-3 py-1.5 rounded-lg text-xs font-medium transition ${
                  dimensionFilter === dim
                    ? "bg-primary text-white "
                    : "bg-surface-muted text-ink-muted hover:bg-surface-muted"
                }`}
              >
                {dim}
              </button>
            ))}
          </div>

          {/* Table */}
          <div className="bg-white rounded-xl border border-line overflow-hidden">
            <DataTable
              columns={columns}
              data={units}
              isLoading={isLoading}
              emptyTitle="No units found"
              emptyDescription="No measurement units match selected dimension."
            />
          </div>
        </div>

        {/* Add System Unit Modal */}
        {isModalOpen && (
          <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40  p-4">
            <div className="bg-white rounded-2xl max-w-lg w-full p-6 shadow-2xl border border-line animate-in fade-in zoom-in duration-150">
              <div className="flex items-center justify-between pb-4 border-b border-line">
                <h3 className="text-lg font-bold text-ink flex items-center gap-2">
                  <Scale className="w-5 h-5 text-primary" />
                  Register System Measurement Unit
                </h3>
                <button
                  type="button"
                  onClick={() => setIsModalOpen(false)}
                  className="text-ink-subtle hover:text-ink-muted text-sm font-semibold p-1"
                >
                  ✕
                </button>
              </div>

              <form onSubmit={handleCreateUnit} className="space-y-4 pt-4">
                <div className="grid grid-cols-2 gap-4">
                  <div>
                    <label className="block text-xs font-semibold text-ink-muted mb-1">
                      Unit Symbol *
                    </label>
                    <input
                      type="text"
                      required
                      placeholder="e.g. kN"
                      value={unitForm.symbol}
                      onChange={(e) => setUnitForm({ ...unitForm, symbol: e.target.value })}
                      className="w-full px-3 py-2 text-xs border border-line-strong rounded-lg focus:outline-none focus:ring-2 focus:ring-primary/15 font-mono font-bold"
                    />
                  </div>
                  <div>
                    <label className="block text-xs font-semibold text-ink-muted mb-1">
                      Dimension *
                    </label>
                    <select
                      value={unitForm.dimension}
                      onChange={(e) => setUnitForm({ ...unitForm, dimension: e.target.value })}
                      className="w-full px-3 py-2 text-xs border border-line-strong rounded-lg focus:outline-none focus:ring-2 focus:ring-primary/15 bg-white"
                    >
                      <option value="FORCE">FORCE</option>
                      <option value="PRESSURE">PRESSURE</option>
                      <option value="LENGTH">LENGTH</option>
                      <option value="MASS">MASS</option>
                      <option value="TEMPERATURE">TEMPERATURE</option>
                      <option value="TIME">TIME</option>
                      <option value="AREA">AREA</option>
                      <option value="VOLUME">VOLUME</option>
                      <option value="PERCENTAGE">PERCENTAGE</option>
                      <option value="DIMENSIONLESS">DIMENSIONLESS</option>
                      <option value="OTHER">OTHER</option>
                    </select>
                  </div>
                </div>

                <div>
                  <label className="block text-xs font-semibold text-ink-muted mb-1">
                    Full Unit Name *
                  </label>
                  <input
                    type="text"
                    required
                    placeholder="e.g. Kilonewton"
                    value={unitForm.name}
                    onChange={(e) => setUnitForm({ ...unitForm, name: e.target.value })}
                    className="w-full px-3 py-2 text-xs border border-line-strong rounded-lg focus:outline-none focus:ring-2 focus:ring-primary/15"
                  />
                </div>

                <div className="grid grid-cols-3 gap-3">
                  <div>
                    <label className="block text-xs font-semibold text-ink-muted mb-1">
                      Base SI Symbol *
                    </label>
                    <input
                      type="text"
                      required
                      placeholder="e.g. N"
                      value={unitForm.base_unit_symbol}
                      onChange={(e) =>
                        setUnitForm({ ...unitForm, base_unit_symbol: e.target.value })
                      }
                      className="w-full px-3 py-2 text-xs border border-line-strong rounded-lg focus:outline-none focus:ring-2 focus:ring-primary/15 font-mono"
                    />
                  </div>
                  <div>
                    <label className="block text-xs font-semibold text-ink-muted mb-1">
                      Multiplier Factor *
                    </label>
                    <input
                      type="number"
                      step="any"
                      required
                      placeholder="e.g. 1000"
                      value={unitForm.conversion_factor_to_base}
                      onChange={(e) =>
                        setUnitForm({
                          ...unitForm,
                          conversion_factor_to_base: Number(e.target.value),
                        })
                      }
                      className="w-full px-3 py-2 text-xs border border-line-strong rounded-lg focus:outline-none focus:ring-2 focus:ring-primary/15 font-mono"
                    />
                  </div>
                  <div>
                    <label className="block text-xs font-semibold text-ink-muted mb-1">
                      Additive Offset
                    </label>
                    <input
                      type="number"
                      step="any"
                      placeholder="0.0"
                      value={unitForm.conversion_offset}
                      onChange={(e) =>
                        setUnitForm({ ...unitForm, conversion_offset: Number(e.target.value) })
                      }
                      className="w-full px-3 py-2 text-xs border border-line-strong rounded-lg focus:outline-none focus:ring-2 focus:ring-primary/15 font-mono"
                    />
                  </div>
                </div>

                <p className="text-[11px] text-ink-muted bg-canvas p-2.5 rounded-lg border border-line">
                  Formula:{" "}
                  <code className="font-mono text-ink">
                    base_value = (val &times; factor) + offset
                  </code>
                  . System units become immediately available across all platform tenants.
                </p>

                <div className="flex items-center justify-end gap-3 pt-4 border-t border-line">
                  <button
                    type="button"
                    onClick={() => setIsModalOpen(false)}
                    className="px-4 py-2 text-xs font-medium text-ink-muted hover:bg-surface-muted/80 rounded-lg transition"
                  >
                    Cancel
                  </button>
                  <button
                    type="submit"
                    disabled={isSubmitting}
                    className="px-5 py-2 text-xs font-medium text-white bg-primary hover:bg-primary-700 rounded-lg transition disabled:opacity-50"
                  >
                    {isSubmitting ? "Creating..." : "Save System Unit"}
                  </button>
                </div>
              </form>
            </div>
          </div>
        )}
      </DashboardShell>
    </SuperAdminGuard>
  );
}
