import {
  Activity,
  BookOpen,
  Building2,
  Calculator,
  Calendar,
  CreditCard,
  FileText,
  FlaskConical,
  KeyRound,
  PlusCircle,
  RefreshCw,
  Scale,
  Settings,
  ShieldAlert,
  Users,
} from "lucide-react";
import type { NavItem } from "@/components/layout/DashboardShell";

export const superAdminNavItems: NavItem[] = [
  {
    label: "Dashboard",
    href: "/super-admin/dashboard",
    icon: <Activity className="w-4 h-4" />,
  },
  {
    label: "Laboratories",
    href: "/super-admin/laboratories",
    icon: <Building2 className="w-4 h-4" />,
  },
  {
    label: "Add Laboratory",
    href: "/super-admin/laboratories/new",
    icon: <PlusCircle className="w-4 h-4" />,
  },
  {
    label: "Licenses",
    href: "/super-admin/licenses",
    icon: <KeyRound className="w-4 h-4" />,
  },
  {
    label: "Subscriptions",
    href: "/super-admin/subscriptions",
    icon: <Calendar className="w-4 h-4" />,
  },
  {
    label: "Renewals",
    href: "/super-admin/renewals",
    icon: <RefreshCw className="w-4 h-4" />,
  },
  {
    label: "Payments",
    href: "/super-admin/payments",
    icon: <CreditCard className="w-4 h-4" />,
  },
  {
    label: "Master Tests",
    href: "/super-admin/master-tests",
    icon: <FlaskConical className="w-4 h-4" />,
  },
  {
    label: "Standards & Methods",
    href: "/super-admin/standards",
    icon: <BookOpen className="w-4 h-4" />,
  },
  {
    label: "Units & Conversions",
    href: "/super-admin/units",
    icon: <Scale className="w-4 h-4" />,
  },
  {
    label: "Formulas Sandbox",
    href: "/super-admin/formulas",
    icon: <Calculator className="w-4 h-4" />,
  },
  {
    label: "Templates",
    href: "/super-admin/templates",
    icon: <FileText className="w-4 h-4" />,
  },
  {
    label: "Demo Leads",
    href: "/super-admin/users",
    icon: <Users className="w-4 h-4" />,
  },
  {
    label: "Audit Logs",
    href: "/super-admin/audit-logs",
    icon: <ShieldAlert className="w-4 h-4" />,
  },
  {
    label: "Master Settings",
    href: "/super-admin/master-settings",
    icon: <Settings className="w-4 h-4" />,
  },
];
