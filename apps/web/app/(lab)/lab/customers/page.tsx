"use client";

import { useEffect, useState } from "react";
import { AlertTriangle, Building2, Filter, Plus, Search } from "lucide-react";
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
}

export default function LabCustomersPage() {
  const { user, logout } = useLabAuth();
  const { success: toastSuccess, error: toastError } = useToast();

  const [customers, setCustomers] = useState<CustomerRow[]>([]);
  const [totalCount, setTotalCount] = useState(0);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(20);
  const [searchQuery, setSearchQuery] = useState("");
  const [typeFilter, setTypeFilter] = useState("");
  const [isLoading, setIsLoading] = useState(true);

  // New Customer Modal
  const [isModalOpen, setIsModalOpen] = useState(false);
  const [customerName, setCustomerName] = useState("");
  const [organizationName, setOrganizationName] = useState("");
  const [customerType, setCustomerType] = useState("COMPANY");
  const [category, setCategory] = useState("CONTRACTOR");
  const [gstin, setGstin] = useState("");
  const [pan, setPan] = useState("");
  const [mobile, setMobile] = useState("");
  const [email, setEmail] = useState("");
  const [billingAddress, setBillingAddress] = useState("");
  const [city, setCity] = useState("");
  const [state, setState] = useState("");
  const [isSaving, setIsSaving] = useState(false);

  // Duplicate Warning
  const [duplicateWarning, setDuplicateWarning] = useState<string | null>(null);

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
      };

      const res = (await api.post("/api/v1/lab/customers", payload)) as any;
      toastSuccess(`Customer created: ${res.name} (${res.customer_code})`);
      setIsModalOpen(false);
      resetForm();
      loadData();
    } catch (err: any) {
      toastError(err.message || "Failed to create customer.");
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
    setDuplicateWarning(null);
  };

  const columns: Column<CustomerRow>[] = [
    {
      header: "Customer Code",
      key: "customer_code",
      render: (row: CustomerRow) => (
        <span className="font-mono text-xs font-bold text-blue-600">{row.customer_code}</span>
      ),
    },
    {
      header: "Customer Name",
      key: "name",
      render: (row: CustomerRow) => (
        <div>
          <div className="text-xs font-bold text-slate-900">{row.name}</div>
          {row.organization_name && (
            <div className="text-[11px] font-medium text-slate-600">{row.organization_name}</div>
          )}
          <div className="text-[10px] text-slate-400 capitalize">
            {row.customer_type?.toLowerCase()} • {row.category?.toLowerCase()}
          </div>
        </div>
      ),
    },
    {
      header: "GSTIN / Tax ID",
      key: "masked_gstin",
      render: (row: CustomerRow) => (
        <span className="font-mono text-xs text-slate-700">{row.masked_gstin || "—"}</span>
      ),
    },
    {
      header: "Mobile / Phone",
      key: "masked_mobile",
      render: (row: CustomerRow) => (
        <span className="font-mono text-xs text-slate-700">{row.masked_mobile || "—"}</span>
      ),
    },
    {
      header: "Location",
      key: "city",
      render: (row: CustomerRow) => (
        <span className="text-xs text-slate-600">
          {row.city ? `${row.city}, ${row.state || ""}` : "—"}
        </span>
      ),
    },
    {
      header: "Status",
      key: "status",
      render: (row: CustomerRow) => <StatusBadge status={row.status} />,
    },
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
              <h1 className="text-2xl font-bold text-slate-900 flex items-center gap-2">
                <Building2 className="w-7 h-7 text-blue-600" />
                Customer Account Directory
              </h1>
              <p className="text-xs text-slate-500 mt-1">
                Commercial client organizations, builders, government bodies, and contact persons.
              </p>
            </div>

            <button
              type="button"
              onClick={() => {
                resetForm();
                setIsModalOpen(true);
              }}
              className="flex items-center space-x-1.5 px-4 py-2.5 bg-blue-600 text-white text-xs font-bold rounded-xl hover:bg-blue-700 shadow-sm min-h-[44px]"
            >
              <Plus className="w-4 h-4" />
              <span>Register Customer</span>
            </button>
          </div>

          {/* Search & Filter Bar */}
          <div className="bg-white border border-slate-200 rounded-2xl p-4 shadow-sm flex flex-col md:flex-row items-stretch md:items-center gap-4">
            <form onSubmit={handleSearch} className="flex-1 flex items-center gap-2">
              <div className="relative flex-1">
                <Search className="w-4 h-4 absolute left-3 top-3 text-slate-400" />
                <input
                  type="text"
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                  placeholder="Search customer name, code, blind index GSTIN, or mobile..."
                  className="w-full pl-9 pr-4 py-2 border border-slate-300 rounded-xl text-sm min-h-[44px]"
                />
              </div>
              <button
                type="submit"
                className="px-4 py-2 bg-slate-900 text-white text-xs font-bold rounded-xl hover:bg-slate-800 min-h-[44px]"
              >
                Search
              </button>
            </form>

            <div className="flex items-center space-x-2">
              <Filter className="w-4 h-4 text-slate-400" />
              <select
                value={typeFilter}
                onChange={(e) => {
                  setTypeFilter(e.target.value);
                  setPage(1);
                }}
                className="px-3 py-2 border border-slate-300 rounded-xl text-xs font-semibold text-slate-700 bg-white min-h-[44px]"
              >
                <option value="">All Customer Types</option>
                <option value="COMPANY">Company</option>
                <option value="INDIVIDUAL">Individual</option>
                <option value="GOVERNMENT">Government Department</option>
                <option value="CONSULTANT">Consultant</option>
                <option value="OTHER">Others</option>
              </select>
            </div>
          </div>

          {/* Table */}
          <div className="bg-white border border-slate-200 rounded-2xl p-4 shadow-sm">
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
          <div className="fixed inset-0 bg-black/50 backdrop-blur-sm z-50 flex items-center justify-center p-4">
            <div className="bg-white rounded-2xl max-w-2xl w-full p-6 shadow-xl space-y-4 max-h-[90vh] overflow-y-auto">
              <h3 className="text-lg font-bold text-slate-900 flex items-center gap-2">
                <Building2 className="w-5 h-5 text-blue-600" />
                Register Commercial Customer Account
              </h3>

              {duplicateWarning && (
                <div className="bg-amber-50 border border-amber-300 rounded-xl p-3 flex items-start space-x-2 text-xs text-amber-800">
                  <AlertTriangle className="w-4 h-4 text-amber-600 flex-shrink-0 mt-0.5" />
                  <span>{duplicateWarning}</span>
                </div>
              )}

              <form onSubmit={handleCreateCustomer} className="space-y-4 pt-2">
                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 uppercase mb-1">
                      Customer Name *
                    </label>
                    <input
                      type="text"
                      value={customerName}
                      onChange={(e) => setCustomerName(e.target.value)}
                      onBlur={checkDuplicates}
                      placeholder="e.g. Rajesh Sharma"
                      className="w-full px-3 py-2 border border-slate-300 rounded-xl text-sm min-h-[44px]"
                      required
                    />
                  </div>

                  <div>
                    <div className="flex items-center justify-between mb-1">
                      <label className="block text-xs font-semibold text-slate-700 uppercase">
                        Organization Name
                      </label>
                      <span className="text-[11px] text-slate-400">Optional</span>
                    </div>
                    <input
                      type="text"
                      value={organizationName}
                      onChange={(e) => setOrganizationName(e.target.value)}
                      onBlur={checkDuplicates}
                      placeholder="e.g. Apex Infrastructure & Construction Ltd"
                      className="w-full px-3 py-2 border border-slate-300 rounded-xl text-sm min-h-[44px]"
                    />
                  </div>

                  <div>
                    <label className="block text-xs font-semibold text-slate-700 uppercase mb-1">
                      Customer Type
                    </label>
                    <select
                      value={customerType}
                      onChange={(e) => setCustomerType(e.target.value)}
                      className="w-full px-3 py-2.5 border border-slate-300 rounded-xl text-sm min-h-[44px]"
                    >
                      <option value="COMPANY">Company</option>
                      <option value="INDIVIDUAL">Individual</option>
                      <option value="GOVERNMENT">Government Department</option>
                      <option value="CONSULTANT">Consultant</option>
                      <option value="OTHER">Others</option>
                    </select>
                  </div>

                  <div>
                    <label className="block text-xs font-semibold text-slate-700 uppercase mb-1">
                      Category
                    </label>
                    <select
                      value={category}
                      onChange={(e) => setCategory(e.target.value)}
                      className="w-full px-3 py-2.5 border border-slate-300 rounded-xl text-sm min-h-[44px]"
                    >
                      <option value="CONTRACTOR">Contractor</option>
                      <option value="BUILDER">Builder / Developer</option>
                      <option value="MANUFACTURER">Manufacturer</option>
                      <option value="REGULAR_CLIENT">Regular Client</option>
                    </select>
                  </div>

                  <div>
                    <label className="block text-xs font-semibold text-slate-700 uppercase mb-1">
                      GSTIN (15 Digits)
                    </label>
                    <input
                      type="text"
                      value={gstin}
                      onChange={(e) => setGstin(e.target.value.toUpperCase())}
                      onBlur={checkDuplicates}
                      placeholder="e.g. 27AABCU9603R1ZM"
                      className="w-full px-3 py-2 border border-slate-300 rounded-xl text-sm font-mono uppercase min-h-[44px]"
                    />
                  </div>

                  <div>
                    <label className="block text-xs font-semibold text-slate-700 uppercase mb-1">
                      PAN (10 Digits)
                    </label>
                    <input
                      type="text"
                      value={pan}
                      onChange={(e) => setPan(e.target.value.toUpperCase())}
                      placeholder="e.g. AABCU9603R"
                      className="w-full px-3 py-2 border border-slate-300 rounded-xl text-sm font-mono uppercase min-h-[44px]"
                    />
                  </div>

                  <div>
                    <label className="block text-xs font-semibold text-slate-700 uppercase mb-1">
                      Primary Mobile Number
                    </label>
                    <input
                      type="tel"
                      value={mobile}
                      onChange={(e) => setMobile(e.target.value)}
                      onBlur={checkDuplicates}
                      placeholder="+91 9876543210"
                      className="w-full px-3 py-2 border border-slate-300 rounded-xl text-sm min-h-[44px]"
                    />
                  </div>

                  <div>
                    <label className="block text-xs font-semibold text-slate-700 uppercase mb-1">
                      Billing Email
                    </label>
                    <input
                      type="email"
                      value={email}
                      onChange={(e) => setEmail(e.target.value)}
                      placeholder="billing@customer.com"
                      className="w-full px-3 py-2 border border-slate-300 rounded-xl text-sm min-h-[44px]"
                    />
                  </div>

                  <div className="md:col-span-2">
                    <label className="block text-xs font-semibold text-slate-700 uppercase mb-1">
                      Billing Address
                    </label>
                    <textarea
                      rows={2}
                      value={billingAddress}
                      onChange={(e) => setBillingAddress(e.target.value)}
                      placeholder="Street address, Industrial area, Pincode"
                      className="w-full px-3 py-2 border border-slate-300 rounded-xl text-sm"
                    />
                  </div>

                  <div>
                    <label className="block text-xs font-semibold text-slate-700 uppercase mb-1">
                      City
                    </label>
                    <input
                      type="text"
                      value={city}
                      onChange={(e) => setCity(e.target.value)}
                      placeholder="e.g. Bengaluru"
                      className="w-full px-3 py-2 border border-slate-300 rounded-xl text-sm min-h-[44px]"
                    />
                  </div>

                  <div>
                    <label className="block text-xs font-semibold text-slate-700 uppercase mb-1">
                      State
                    </label>
                    <input
                      type="text"
                      value={state}
                      onChange={(e) => setState(e.target.value)}
                      placeholder="e.g. Karnataka"
                      className="w-full px-3 py-2 border border-slate-300 rounded-xl text-sm min-h-[44px]"
                    />
                  </div>
                </div>

                <div className="flex items-center justify-end space-x-3 pt-4 border-t">
                  <button
                    type="button"
                    onClick={() => setIsModalOpen(false)}
                    className="px-4 py-2 border border-slate-300 text-slate-700 rounded-xl text-xs font-semibold hover:bg-slate-50 min-h-[44px]"
                  >
                    Cancel
                  </button>
                  <button
                    type="submit"
                    disabled={isSaving}
                    className="px-5 py-2 bg-blue-600 text-white rounded-xl text-xs font-bold hover:bg-blue-700 min-h-[44px]"
                  >
                    {isSaving ? "Registering..." : "Create Customer Account"}
                  </button>
                </div>
              </form>
            </div>
          </div>
        )}
      </DashboardShell>
    </LabGuard>
  );
}
