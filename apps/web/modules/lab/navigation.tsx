import {
  Activity,
  BarChart3,
  Bell,
  BookOpen,
  Boxes,
  Building2,
  ClipboardCheck,
  ClipboardList,
  Cpu,
  CreditCard,
  FileSpreadsheet,
  FileText,
  FlaskConical,
  FolderTree,
  Gauge,
  History,
  Inbox,
  KeyRound,
  Receipt,
  Scale,
  Settings,
  ShieldCheck,
  Tags,
  Truck,
  UserPlus,
  Users,
  Wallet,
  Workflow,
} from "lucide-react";
import type { NavItem } from "@/components/layout/DashboardShell";

export type LabRoleCategory =
  | "ADMIN"
  | "MANAGER"
  | "SIGNATORY"
  | "AUDITOR"
  | "TECHNICIAN"
  | "SAMPLE_RECEIVER"
  | "BILLING"
  | "OTHER";

export function getLabRoleCategory(
  role?: string | null,
  roleName?: string | null
): LabRoleCategory {
  const combined = `${role || ""} ${roleName || ""}`.trim().toUpperCase();
  if (!combined) return "OTHER";
  if (
    combined.includes("LAB_ADMIN") ||
    combined.includes("LAB_DIRECTOR") ||
    /\bADMIN\b/.test(combined) ||
    combined.includes("ADMINISTRATOR") ||
    /\bDIRECTOR\b/.test(combined)
  ) {
    return "ADMIN";
  }
  if (combined.includes("SIGNATORY") || combined.includes("AUTHORIZED_SIGNATORY")) {
    return "SIGNATORY";
  }
  if (combined.includes("AUDITOR") || combined.includes("VIEWER")) {
    return "AUDITOR";
  }
  if (
    combined.includes("BILLING_EXEC") ||
    combined.includes("BILL") ||
    combined.includes("FINANCE") ||
    combined.includes("ACCOUNT")
  ) {
    return "BILLING";
  }
  if (
    combined.includes("TECHNICAL_MGR") ||
    combined.includes("QUALITY_MGR") ||
    combined.includes("REPORT_MGR") ||
    combined.includes("SECTION_HEAD") ||
    combined.includes("MGR") ||
    combined.includes("MANAGER") ||
    combined.includes("HEAD") ||
    combined.includes("SUPERVISOR") ||
    combined.includes("LEAD")
  ) {
    return "MANAGER";
  }
  if (
    combined.includes("SENIOR_TECH") ||
    combined.includes("JUNIOR_TECH") ||
    combined.includes("TECH") ||
    combined.includes("ANALYST") ||
    combined.includes("OPERATOR")
  ) {
    return "TECHNICIAN";
  }
  if (
    combined.includes("SAMPLE_RECEIVER") ||
    combined.includes("RECEIVER") ||
    combined.includes("INTAKE")
  ) {
    return "SAMPLE_RECEIVER";
  }
  return "OTHER";
}

export function getLabPortalHome(role?: string | null, roleName?: string | null): string {
  const cat = getLabRoleCategory(role, roleName);
  if (cat === "ADMIN") return "/lab/dashboard";
  if (cat === "BILLING") return "/lab/billing";
  if (cat === "TECHNICIAN") return "/lab/testing";
  if (cat === "MANAGER") return "/lab/testing/review-queue";
  if (cat === "SIGNATORY") return "/lab/reports/preview";
  if (cat === "AUDITOR") return "/lab/reports/register";
  if (cat === "SAMPLE_RECEIVER") return "/lab/inward";
  return "/employee/dashboard";
}

export function getLabRoleDisplayName(role?: string | null, roleName?: string | null): string {
  if (roleName && roleName.trim()) return roleName.trim();
  const r = String(role || "").toUpperCase();
  if (r === "LAB_ADMIN") return "Lab Administrator";
  if (r === "LAB_DIRECTOR") return "Lab Director";
  if (r === "TECHNICAL_MGR") return "Technical Manager";
  if (r === "QUALITY_MGR") return "Quality Manager";
  if (r === "REPORT_MGR") return "Report Manager";
  if (r === "AUTHORIZED_SIGNATORY") return "Authorized Signatory";
  if (r === "SECTION_HEAD") return "Section Head";
  if (r === "SENIOR_TECH") return "Senior Technician";
  if (r === "JUNIOR_TECH") return "Testing Technician";
  if (r === "SAMPLE_RECEIVER") return "Sample Receiver";
  if (r === "BILLING_EXEC") return "Billing Executive";
  if (r === "VIEWER" || r === "AUDITOR") return "Viewer / Auditor";
  return r ? r.replace(/_/g, " ") : "Laboratory User";
}

export function canAccessLabPath(
  role: string | undefined | null,
  pathname: string,
  roleName?: string | null
): boolean {
  const path = pathname || "/";
  if (path.startsWith("/employee/profile") || path.startsWith("/lab/forgot-password")) {
    return true;
  }
  const cat = getLabRoleCategory(role, roleName);
  if (cat === "ADMIN") return true;

  if (cat === "TECHNICIAN") {
    if (
      path.startsWith("/lab/testing/review-queue") ||
      path.startsWith("/lab/testing/history") ||
      path.startsWith("/lab/testing/settings") ||
      path.startsWith("/lab/testing/device-sync")
    ) {
      return false;
    }
    return (
      path === "/lab/testing" ||
      path.startsWith("/lab/testing/job-cards/") ||
      path.startsWith("/lab/testing/executions/") ||
      path === "/lab/notifications"
    );
  }

  if (cat === "MANAGER") {
    return (
      path === "/lab/testing/review-queue" ||
      path === "/lab/reports/preview" ||
      path === "/lab/reports/release-queue" ||
      path === "/lab/reports/register" ||
      path === "/lab/notifications" ||
      path === "/lab/catalogue/tests" ||
      path === "/technical/tests" ||
      path === "/technical/equipment" ||
      path.startsWith("/lab/testing/executions/")
    );
  }

  if (cat === "SIGNATORY") {
    return (
      path === "/lab/reports/preview" ||
      path === "/lab/reports/release-queue" ||
      path === "/lab/reports/register" ||
      path === "/lab/notifications"
    );
  }

  if (cat === "AUDITOR") {
    return (
      path === "/lab/reports/register" ||
      path === "/lab/audit-logs" ||
      path === "/lab/testing/review-queue" ||
      path === "/lab/notifications" ||
      path === "/lab/billing" ||
      path.startsWith("/lab/billing/")
    );
  }

  if (cat === "BILLING") {
    return (
      path === "/lab/billing" ||
      path.startsWith("/lab/billing/") ||
      path === "/lab/customers" ||
      path.startsWith("/lab/customers/") ||
      path === "/lab/notifications"
    );
  }

  if (cat === "SAMPLE_RECEIVER") {
    return (
      path === "/lab/inward" ||
      path.startsWith("/lab/inward/") ||
      path === "/lab/customers" ||
      path.startsWith("/lab/customers/") ||
      path === "/lab/sample-handovers" ||
      path === "/lab/test-requests" ||
      path.startsWith("/lab/test-requests/")
    );
  }

  return path === "/employee/dashboard" || path.startsWith("/employee/profile");
}

// Streamlined Lab Admin Navigation (clean workflow without fragmented clicks)
export const labNavItems: NavItem[] = [
  {
    label: "Dashboard",
    href: "/lab/dashboard",
    icon: <BarChart3 className="w-4 h-4" />,
  },
  {
    label: "Audit Logs",
    href: "/lab/audit-logs",
    icon: <History className="w-4 h-4" />,
  },
  {
    label: "Customer Directory",
    href: "/lab/customers",
    icon: <Building2 className="w-4 h-4" />,
  },
  {
    label: "Workflow",
    icon: <Workflow className="w-4 h-4" />,
    defaultOpen: true,
    children: [
      {
        label: "Material Inward Register",
        href: "/lab/inward",
        icon: <Inbox className="w-4 h-4" />,
      },
      {
        label: "Test Requests & Dispatch",
        href: "/lab/test-requests",
        icon: <ClipboardList className="w-4 h-4" />,
      },
      {
        label: "Sample Handover & Custody",
        href: "/lab/sample-handovers",
        icon: <Boxes className="w-4 h-4" />,
      },
      {
        label: "Testing Execution Workbench",
        href: "/lab/testing",
        icon: <FlaskConical className="w-4 h-4" />,
      },
      {
        label: "Datasheet Review & Approval",
        href: "/lab/testing/review-queue",
        icon: <ClipboardCheck className="w-4 h-4" />,
      },
      {
        label: "Report Preview & Signing",
        href: "/lab/reports/preview",
        icon: <ShieldCheck className="w-4 h-4" />,
      },
      {
        label: "Report Release & Delivery",
        href: "/lab/reports/release-queue",
        icon: <ClipboardCheck className="w-4 h-4" />,
      },
      {
        label: "Report Register & Archive",
        href: "/lab/reports/register",
        icon: <FolderTree className="w-4 h-4" />,
      },
    ],
  },
  {
    label: "Billing & Finance",
    icon: <Wallet className="w-4 h-4" />,
    defaultOpen: false,
    children: [
      {
        label: "Accounts Dashboard",
        href: "/lab/billing",
        icon: <BarChart3 className="w-4 h-4" />,
      },
      {
        label: "Pricing & Tax Setup",
        icon: <Tags className="w-4 h-4" />,
        defaultOpen: false,
        children: [
          {
            label: "Pricing Rules & Automation",
            href: "/lab/billing/pricing",
            icon: <Tags className="w-4 h-4" />,
          },
          {
            label: "Customer Pricing",
            href: "/lab/billing/customer-pricing",
            icon: <Users className="w-4 h-4" />,
          },
          {
            label: "GST & Financial Controls",
            href: "/lab/billing/gst-configuration",
            icon: <Settings className="w-4 h-4" />,
          },
        ],
      },
      {
        label: "Estimates & Invoicing",
        icon: <FileText className="w-4 h-4" />,
        defaultOpen: false,
        children: [
          {
            label: "Quotations",
            href: "/lab/billing/quotations",
            icon: <FileText className="w-4 h-4" />,
          },
          {
            label: "Proforma Invoices",
            href: "/lab/billing/proformas",
            icon: <FileSpreadsheet className="w-4 h-4" />,
          },
          {
            label: "Create Tax Invoice",
            href: "/lab/billing/invoices/new",
            icon: <FileText className="w-4 h-4" />,
          },
          {
            label: "Invoice Register",
            href: "/lab/billing/invoices",
            icon: <Receipt className="w-4 h-4" />,
          },
        ],
      },
      {
        label: "Payments & Collections",
        icon: <CreditCard className="w-4 h-4" />,
        defaultOpen: false,
        children: [
          {
            label: "Record Payment",
            href: "/lab/billing/payments/new",
            icon: <CreditCard className="w-4 h-4" />,
          },
          {
            label: "Payment Verification",
            href: "/lab/billing/payments/verification",
            icon: <ShieldCheck className="w-4 h-4" />,
          },
          {
            label: "Payment Receipts",
            href: "/lab/billing/payments/receipts",
            icon: <Receipt className="w-4 h-4" />,
          },
          {
            label: "Outstanding & Collections",
            href: "/lab/billing/outstanding",
            icon: <Scale className="w-4 h-4" />,
          },
        ],
      },
      {
        label: "Ledgers & Adjustments",
        icon: <BookOpen className="w-4 h-4" />,
        defaultOpen: false,
        children: [
          {
            label: "Customer Ledger",
            href: "/lab/billing/ledger",
            icon: <BookOpen className="w-4 h-4" />,
          },
          {
            label: "Credit & Debit Notes",
            href: "/lab/billing/credit-debit-notes",
            icon: <FileText className="w-4 h-4" />,
          },
          { label: "Refunds", href: "/lab/billing/refunds", icon: <Wallet className="w-4 h-4" /> },
        ],
      },
      {
        label: "Expenses & Reporting",
        icon: <BarChart3 className="w-4 h-4" />,
        defaultOpen: false,
        children: [
          { label: "Vendors", href: "/lab/billing/vendors", icon: <Truck className="w-4 h-4" /> },
          {
            label: "Operational Expenses",
            href: "/lab/billing/expenses",
            icon: <Wallet className="w-4 h-4" />,
          },
          {
            label: "Financial Reports",
            href: "/lab/billing/reports",
            icon: <BarChart3 className="w-4 h-4" />,
          },
          {
            label: "Financial Audit History",
            href: "/lab/billing/audit-history",
            icon: <History className="w-4 h-4" />,
          },
        ],
      },
    ],
  },
  {
    label: "Users & Organization",
    icon: <Users className="w-4 h-4" />,
    defaultOpen: false,
    children: [
      {
        label: "Employees",
        href: "/lab/users",
        icon: <Users className="w-4 h-4" />,
      },
      {
        label: "Invite Employee",
        href: "/lab/users/invite",
        icon: <UserPlus className="w-4 h-4" />,
      },
      {
        label: "Roles & Access",
        href: "/lab/roles",
        icon: <KeyRound className="w-4 h-4" />,
      },
      {
        label: "Departments & Sections",
        href: "/lab/sections",
        icon: <FolderTree className="w-4 h-4" />,
      },
    ],
  },
  {
    label: "Laboratory & Settings",
    icon: <Settings className="w-4 h-4" />,
    defaultOpen: false,
    children: [
      {
        label: "Equipment & Instruments",
        href: "/lab/equipment",
        icon: <Cpu className="w-4 h-4" />,
      },
      {
        label: "Test Catalogue & Formulas",
        href: "/lab/catalogue/tests",
        icon: <FlaskConical className="w-4 h-4" />,
      },
      {
        label: "Technical: Test Methods",
        href: "/technical/tests",
        icon: <BookOpen className="w-4 h-4" />,
      },
      {
        label: "Technical: Equipment Health",
        href: "/technical/equipment",
        icon: <Gauge className="w-4 h-4" />,
      },
      {
        label: "Lab Settings & Numbering",
        href: "/lab/settings",
        icon: <Settings className="w-4 h-4" />,
      },
      {
        label: "Report Templates",
        href: "/lab/settings/report-templates",
        icon: <FileSpreadsheet className="w-4 h-4" />,
      },
      {
        label: "Authorized Signatories",
        href: "/lab/settings/signatories",
        icon: <ShieldCheck className="w-4 h-4" />,
      },
      {
        label: "Notifications & Escalations",
        href: "/lab/notifications",
        icon: <Bell className="w-4 h-4" />,
      },
    ],
  },
];

export const technicianNavItems: NavItem[] = [
  {
    label: "Testing Execution Workbench",
    href: "/lab/testing",
    icon: <FlaskConical className="w-4 h-4" />,
  },
];

export const managerNavItems: NavItem[] = [
  {
    label: "Datasheet Review Portal",
    href: "/lab/testing/review-queue",
    icon: <ClipboardCheck className="w-4 h-4" />,
  },
  {
    label: "Test Catalogue & Formulas",
    href: "/lab/catalogue/tests",
    icon: <FileSpreadsheet className="w-4 h-4" />,
  },
  {
    label: "Report Preview & Signing",
    href: "/lab/reports/preview",
    icon: <ShieldCheck className="w-4 h-4" />,
  },
  {
    label: "Report Approval & Release",
    href: "/lab/reports/release-queue",
    icon: <ClipboardCheck className="w-4 h-4" />,
  },
  {
    label: "Report Register & Archive",
    href: "/lab/reports/register",
    icon: <FolderTree className="w-4 h-4" />,
  },
  {
    label: "Notifications & Escalations",
    href: "/lab/notifications",
    icon: <Bell className="w-4 h-4" />,
  },
];

export const sampleReceiverNavItems: NavItem[] = [
  {
    label: "Material Inward",
    href: "/lab/inward",
    icon: <Inbox className="w-4 h-4" />,
  },
  {
    label: "Test Requests",
    href: "/lab/test-requests",
    icon: <ClipboardList className="w-4 h-4" />,
  },
  {
    label: "Sample Handover & Custody",
    href: "/lab/sample-handovers",
    icon: <Activity className="w-4 h-4" />,
  },
  {
    label: "Customer Directory",
    href: "/lab/customers",
    icon: <Building2 className="w-4 h-4" />,
  },
];

export const restrictedEmployeeNavItems: NavItem[] = [
  {
    label: "Workspace Overview",
    href: "/employee/dashboard",
    icon: <Activity className="w-4 h-4" />,
  },
  {
    label: "My Profile",
    href: "/employee/profile",
    icon: <Users className="w-4 h-4" />,
  },
];

export const signatoryNavItems: NavItem[] = [
  {
    label: "Report Preview & Signing",
    href: "/lab/reports/preview",
    icon: <ShieldCheck className="w-4 h-4" />,
  },
  {
    label: "Report Release & Delivery",
    href: "/lab/reports/release-queue",
    icon: <ClipboardCheck className="w-4 h-4" />,
  },
  {
    label: "Report Register & Archive",
    href: "/lab/reports/register",
    icon: <FolderTree className="w-4 h-4" />,
  },
  {
    label: "Notifications",
    href: "/lab/notifications",
    icon: <Bell className="w-4 h-4" />,
  },
];

export const auditorNavItems: NavItem[] = [
  {
    label: "Report Register & Archive",
    href: "/lab/reports/register",
    icon: <FolderTree className="w-4 h-4" />,
  },
  {
    label: "Datasheet Review History",
    href: "/lab/testing/review-queue",
    icon: <ClipboardCheck className="w-4 h-4" />,
  },
  {
    label: "Audit Logs",
    href: "/lab/audit-logs",
    icon: <History className="w-4 h-4" />,
  },
];

export const billingNavItems: NavItem[] = [
  { label: "Accounts Dashboard", href: "/lab/billing", icon: <BarChart3 className="w-4 h-4" /> },
  { label: "Customer Directory", href: "/lab/customers", icon: <Building2 className="w-4 h-4" /> },
  {
    label: "Pricing & Tax Setup",
    icon: <Tags className="w-4 h-4" />,
    defaultOpen: false,
    children: [
      {
        label: "Pricing Rules & Automation",
        href: "/lab/billing/pricing",
        icon: <Tags className="w-4 h-4" />,
      },
      {
        label: "Customer Pricing",
        href: "/lab/billing/customer-pricing",
        icon: <Users className="w-4 h-4" />,
      },
      {
        label: "GST & Financial Controls",
        href: "/lab/billing/gst-configuration",
        icon: <Settings className="w-4 h-4" />,
      },
    ],
  },
  {
    label: "Estimates & Invoicing",
    icon: <FileText className="w-4 h-4" />,
    defaultOpen: true,
    children: [
      {
        label: "Quotations",
        href: "/lab/billing/quotations",
        icon: <FileText className="w-4 h-4" />,
      },
      {
        label: "Proforma Invoices",
        href: "/lab/billing/proformas",
        icon: <FileSpreadsheet className="w-4 h-4" />,
      },
      {
        label: "Create Tax Invoice",
        href: "/lab/billing/invoices/new",
        icon: <FileText className="w-4 h-4" />,
      },
      {
        label: "Invoice Register",
        href: "/lab/billing/invoices",
        icon: <Receipt className="w-4 h-4" />,
      },
    ],
  },
  {
    label: "Payments & Collections",
    icon: <CreditCard className="w-4 h-4" />,
    defaultOpen: false,
    children: [
      {
        label: "Record Payment",
        href: "/lab/billing/payments/new",
        icon: <CreditCard className="w-4 h-4" />,
      },
      {
        label: "Payment Verification",
        href: "/lab/billing/payments/verification",
        icon: <ShieldCheck className="w-4 h-4" />,
      },
      {
        label: "Payment Receipts",
        href: "/lab/billing/payments/receipts",
        icon: <Receipt className="w-4 h-4" />,
      },
      {
        label: "Outstanding & Collections",
        href: "/lab/billing/outstanding",
        icon: <Scale className="w-4 h-4" />,
      },
    ],
  },
  {
    label: "Ledgers & Adjustments",
    icon: <BookOpen className="w-4 h-4" />,
    defaultOpen: false,
    children: [
      {
        label: "Customer Ledger",
        href: "/lab/billing/ledger",
        icon: <BookOpen className="w-4 h-4" />,
      },
      {
        label: "Credit & Debit Notes",
        href: "/lab/billing/credit-debit-notes",
        icon: <FileText className="w-4 h-4" />,
      },
      { label: "Refunds", href: "/lab/billing/refunds", icon: <Wallet className="w-4 h-4" /> },
    ],
  },
  {
    label: "Expenses & Reporting",
    icon: <BarChart3 className="w-4 h-4" />,
    defaultOpen: false,
    children: [
      { label: "Vendors", href: "/lab/billing/vendors", icon: <Truck className="w-4 h-4" /> },
      {
        label: "Operational Expenses",
        href: "/lab/billing/expenses",
        icon: <Wallet className="w-4 h-4" />,
      },
      {
        label: "Financial Reports",
        href: "/lab/billing/reports",
        icon: <BarChart3 className="w-4 h-4" />,
      },
      {
        label: "Financial Audit History",
        href: "/lab/billing/audit-history",
        icon: <History className="w-4 h-4" />,
      },
    ],
  },
];

export function getLabNavItemsForRole(role?: string | null, roleName?: string | null): NavItem[] {
  const cat = getLabRoleCategory(role, roleName);
  if (cat === "ADMIN") return labNavItems;
  if (cat === "BILLING") return billingNavItems;
  if (cat === "TECHNICIAN") return technicianNavItems;
  if (cat === "MANAGER") return managerNavItems;
  if (cat === "SIGNATORY") return signatoryNavItems;
  if (cat === "AUDITOR") return auditorNavItems;
  if (cat === "SAMPLE_RECEIVER") return sampleReceiverNavItems;
  return restrictedEmployeeNavItems;
}
