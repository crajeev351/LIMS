import {
  Activity,
  BookOpen,
  Building2,
  Cpu,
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
} from "lucide-react";
import type { NavItem } from "@/components/layout/DashboardShell";

export const labNavItems: NavItem[] = [
  {
    label: "Dashboard",
    href: "/lab/dashboard",
    icon: <Activity className="w-4 h-4" />,
  },
  {
    label: "Customer Directory",
    href: "/lab/customers",
    icon: <Building2 className="w-4 h-4" />,
  },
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
    label: "Audit Logs",
    href: "/lab/audit-logs",
    icon: <History className="w-4 h-4" />,
  },
  {
    label: "Lab Settings & Numbering",
    href: "/lab/settings",
    icon: <Settings className="w-4 h-4" />,
  },
];
