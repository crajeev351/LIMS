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

export const labNavItems: NavItem[] = [
  // Top 2: Executive overview & immutable compliance audit trail
  {
    label: "Dashboard",
    href: "/lab/dashboard",
    icon: <Activity className="w-4 h-4" />,
  },
  {
    label: "Audit Logs",
    href: "/lab/audit-logs",
    icon: <History className="w-4 h-4" />,
  },

  // Client directory immediately above operational workflow
  {
    label: "Customer Directory",
    href: "/lab/customers",
    icon: <Building2 className="w-4 h-4" />,
  },

  // Operational Laboratory Workflow dropdown (ordered chronologically by ISO/IEC 17025 stage)
  {
    label: "Workflow",
    icon: <Workflow className="w-4 h-4" />,
    defaultOpen: false,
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
        label: "Test Requests",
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
        icon: <BarChart3 className="w-4 h-4" />,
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
        label: "Datasheet Review Queue",
        href: "/lab/testing/review-queue",
        icon: <ClipboardCheck className="w-4 h-4" />,
      },
    ],
  },

  // Users & Employee Options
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

  // Lab Configuration & Technical Masters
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
    label: "Test Catalogue & Pricing",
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
