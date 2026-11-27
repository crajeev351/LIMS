import {
  Activity,
  BarChart3,
  BookOpen,
  Boxes,
  Building2,
  Calendar,
  ClipboardCheck,
  ClipboardList,
  Cpu,
  FileSpreadsheet,
  FlaskConical,
  FolderTree,
  Gauge,
  History,
  Inbox,
  KeyRound,
  PackagePlus,
  Settings,
  UserPlus,
  Users,
  Workflow,
} from "lucide-react";
import type { NavItem } from "@/components/layout/DashboardShell";

export type LabRoleCategory =
  | "ADMIN"
  | "MANAGER"
  | "TECHNICIAN"
  | "SAMPLE_RECEIVER"
  | "BILLING"
  | "OTHER";

export function getLabRoleCategory(role?: string | null): LabRoleCategory {
  const r = String(role || "")
    .trim()
    .toUpperCase();
  if (!r) return "ADMIN";
  if (r === "LAB_ADMIN" || r === "LAB_DIRECTOR" || r.includes("ADMIN") || r.includes("DIRECTOR")) {
    return "ADMIN";
  }
  if (
    r === "TECHNICAL_MGR" ||
    r === "QUALITY_MGR" ||
    r === "SECTION_HEAD" ||
    r.includes("MGR") ||
    r.includes("MANAGER") ||
    r.includes("HEAD") ||
    r.includes("SUPERVISOR") ||
    r.includes("LEAD")
  ) {
    return "MANAGER";
  }
  if (r === "SENIOR_TECH" || r === "JUNIOR_TECH" || r.includes("TECH") || r.includes("ANALYST")) {
    return "TECHNICIAN";
  }
  if (r === "SAMPLE_RECEIVER" || r.includes("RECEIVER") || r.includes("INTAKE")) {
    return "SAMPLE_RECEIVER";
  }
  if (r === "BILLING_EXEC" || r.includes("BILL")) {
    return "BILLING";
  }
  return "OTHER";
}

export function getLabPortalHome(role?: string | null): string {
  const cat = getLabRoleCategory(role);
  if (cat === "TECHNICIAN") return "/lab/testing";
  if (cat === "MANAGER") return "/lab/testing/review-queue";
  if (cat === "SAMPLE_RECEIVER") return "/lab/inward";
  return "/lab/dashboard";
}

export function getLabRoleDisplayName(role?: string | null, roleName?: string | null): string {
  if (roleName && roleName.trim()) return roleName.trim();
  const r = String(role || "").toUpperCase();
  if (r === "LAB_ADMIN") return "Lab Administrator";
  if (r === "LAB_DIRECTOR") return "Lab Director";
  if (r === "TECHNICAL_MGR") return "Technical Manager";
  if (r === "QUALITY_MGR") return "Quality Manager";
  if (r === "SECTION_HEAD") return "Section Head";
  if (r === "SENIOR_TECH") return "Senior Technician";
  if (r === "JUNIOR_TECH") return "Testing Technician";
  if (r === "SAMPLE_RECEIVER") return "Sample Receiver";
  if (r === "BILLING_EXEC") return "Billing Executive";
  return r ? r.replace(/_/g, " ") : "Laboratory User";
}

export function canAccessLabPath(role: string | undefined | null, pathname: string): boolean {
  const path = pathname || "/";
  if (path.startsWith("/employee/profile") || path.startsWith("/lab/forgot-password")) {
    return true;
  }
  const cat = getLabRoleCategory(role);
  if (cat === "ADMIN") return true;

  if (cat === "TECHNICIAN") {
    if (path.startsWith("/lab/testing/review-queue")) return false;
    return path === "/lab/testing" || path.startsWith("/lab/testing/");
  }

  if (cat === "MANAGER") {
    return (
      path === "/lab/testing/review-queue" ||
      path === "/lab/testing" ||
      path.startsWith("/lab/testing/") ||
      path.startsWith("/technical/") ||
      path === "/lab/catalogue/tests" ||
      path === "/lab/equipment" ||
      path === "/lab/audit-logs"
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

  return path === "/lab/testing" || path.startsWith("/lab/testing/") || path === "/lab/dashboard";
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
        label: "Counter Inward Intake",
        href: "/lab/inward/new",
        icon: <PackagePlus className="w-4 h-4" />,
      },
      {
        label: "Test Requests & Dispatch",
        href: "/lab/test-requests",
        icon: <ClipboardList className="w-4 h-4" />,
      },
      {
        label: "Test Scheduling & Calendar",
        href: "/lab/scheduling",
        icon: <Calendar className="w-4 h-4" />,
      },
      {
        label: "Section Workload & Capacity",
        href: "/lab/workload",
        icon: <Gauge className="w-4 h-4" />,
      },
      {
        label: "Job Cards",
        href: "/lab/job-cards",
        icon: <FileSpreadsheet className="w-4 h-4" />,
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
    ],
  },
  {
    label: "Users & Organization",
    isSection: true,
  },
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
  {
    label: "Laboratory & Settings",
    isSection: true,
  },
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
    label: "Testing Execution Workbench",
    href: "/lab/testing",
    icon: <FlaskConical className="w-4 h-4" />,
  },
  {
    label: "Technical Configuration",
    isSection: true,
  },
  {
    label: "Test Catalogue & Formulas",
    href: "/lab/catalogue/tests",
    icon: <FileSpreadsheet className="w-4 h-4" />,
  },
  {
    label: "Technical: Test Methods",
    href: "/technical/tests",
    icon: <BookOpen className="w-4 h-4" />,
  },
  {
    label: "Equipment Health",
    href: "/technical/equipment",
    icon: <Gauge className="w-4 h-4" />,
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

export function getLabNavItemsForRole(role?: string | null): NavItem[] {
  const cat = getLabRoleCategory(role);
  if (cat === "TECHNICIAN") return technicianNavItems;
  if (cat === "MANAGER") return managerNavItems;
  if (cat === "SAMPLE_RECEIVER") return sampleReceiverNavItems;
  return labNavItems;
}
