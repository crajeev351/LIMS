"use client";

import { useEffect, useState, type ReactNode } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { Activity, Bell, ChevronDown, ChevronRight, LogOut, Menu, Shield, X } from "lucide-react";
import { cn } from "@/lib/utils";
import { env } from "@/lib/env";
import { useOptionalLabAuth } from "@/modules/auth/LabAuthProvider";
import { getLabNavItemsForRole, getLabRoleDisplayName } from "@/modules/lab/navigation";

export interface NavItem {
  label: string;
  href?: string;
  icon?: ReactNode;
  badge?: string | number;
  children?: NavItem[];
  defaultOpen?: boolean;
  isSection?: boolean;
}

function getActiveHref(pathname: string, navItems: NavItem[], portalType: string): string | null {
  const allHrefs: string[] = [];
  const collect = (items: NavItem[]) => {
    for (const item of items) {
      if (item.href) allHrefs.push(item.href);
      if (item.children) collect(item.children);
    }
  };
  collect(navItems);

  let bestMatch: string | null = null;
  for (const rawHref of allHrefs) {
    const href = rawHref.replace(/\/+$/, "");
    const matchesExact = pathname === href;
    const matchesPrefix = href !== `/${portalType}` && pathname.startsWith(`${href}/`);
    if (matchesExact || matchesPrefix) {
      if (!bestMatch || href.length > bestMatch.length) {
        bestMatch = rawHref;
      }
    }
  }
  return bestMatch;
}

function itemHasActiveChild(item: NavItem, activeHref: string | null): boolean {
  if (!activeHref || !item.children) return false;
  return item.children.some(
    (child) => child.href === activeHref || itemHasActiveChild(child, activeHref)
  );
}

interface SidebarNavProps {
  navItems: NavItem[];
  activeHref: string | null;
  openCategories: Record<string, boolean>;
  onToggleCategory: (label: string) => void;
  onNavigate?: () => void;
}

function SidebarNav({
  navItems,
  activeHref,
  openCategories,
  onToggleCategory,
  onNavigate,
}: SidebarNavProps) {
  return (
    <>
      {navItems.map((item) => {
        if (item.isSection) {
          return (
            <div
              key={`section-${item.label}`}
              className="px-3.5 pt-4 pb-1 text-[10px] font-bold uppercase tracking-wider text-[#8794A2] select-none"
            >
              {item.label}
            </div>
          );
        }

        if (item.children && item.children.length > 0) {
          const hasActiveChild = itemHasActiveChild(item, activeHref);
          const isOpen = Boolean(openCategories[item.label]);
          return (
            <div key={`category-${item.label}`} className="space-y-0.5">
              <button
                type="button"
                onClick={() => onToggleCategory(item.label)}
                aria-expanded={isOpen}
                className={cn(
                  "w-full group flex items-center justify-between px-3.5 py-2.5 rounded-xl text-xs font-semibold tracking-wide transition-all duration-150",
                  hasActiveChild
                    ? "bg-[#003EED]/10 text-[#003EED]"
                    : "text-[#0E0E0F] hover:bg-[#EDF0F3] hover:text-[#0E0E0F]"
                )}
              >
                <div className="flex items-center gap-3">
                  {item.icon && (
                    <span
                      className={cn(
                        "transition-colors",
                        hasActiveChild
                          ? "text-[#003EED]"
                          : "text-[#8794A2] group-hover:text-[#0E0E0F]"
                      )}
                    >
                      {item.icon}
                    </span>
                  )}
                  <span>{item.label}</span>
                </div>
                <div className="flex items-center gap-1.5">
                  {item.badge !== undefined && (
                    <span
                      className={cn(
                        "px-2 py-0.5 rounded-full text-2xs font-bold",
                        hasActiveChild
                          ? "bg-[#003EED]/15 text-[#003EED]"
                          : "bg-[#EDF0F3] text-[#0E0E0F] border border-[#EDF0F3]"
                      )}
                    >
                      {item.badge}
                    </span>
                  )}
                  <ChevronDown
                    className={cn(
                      "w-4 h-4 transition-transform duration-150",
                      hasActiveChild ? "text-[#003EED]" : "text-[#8794A2]",
                      isOpen ? "rotate-0" : "-rotate-90"
                    )}
                  />
                </div>
              </button>

              {isOpen && (
                <div className="mt-1 ml-3 pl-2 border-l border-[#EDF0F3] space-y-0.5">
                  {item.children.map((child) => {
                    const isChildActive = Boolean(child.href && child.href === activeHref);
                    return (
                      <Link
                        key={child.href || child.label}
                        href={child.href || "#"}
                        onClick={onNavigate}
                        className={cn(
                          "group flex items-center justify-between px-2.5 py-2 rounded-lg text-xs font-medium leading-snug tracking-wide transition-all duration-150",
                          isChildActive
                            ? "bg-[#003EED] text-white font-semibold shadow-xs"
                            : "text-[#0E0E0F] hover:bg-[#EDF0F3] hover:text-[#0E0E0F]"
                        )}
                      >
                        <div className="flex items-center gap-2.5 min-w-0">
                          {child.icon && (
                            <span
                              className={cn(
                                "shrink-0 transition-colors",
                                isChildActive
                                  ? "text-white"
                                  : "text-[#8794A2] group-hover:text-[#0E0E0F]"
                              )}
                            >
                              {child.icon}
                            </span>
                          )}
                          <span>{child.label}</span>
                        </div>
                        {child.badge !== undefined && (
                          <span
                            className={cn(
                              "px-2 py-0.5 rounded-full text-2xs font-bold shrink-0",
                              isChildActive
                                ? "bg-white/20 text-white"
                                : "bg-[#EDF0F3] text-[#0E0E0F] border border-[#EDF0F3]"
                            )}
                          >
                            {child.badge}
                          </span>
                        )}
                      </Link>
                    );
                  })}
                </div>
              )}
            </div>
          );
        }

        const isActive = Boolean(item.href && item.href === activeHref);
        return (
          <Link
            key={item.href || item.label}
            href={item.href || "#"}
            onClick={onNavigate}
            className={cn(
              "group flex items-center justify-between px-3.5 py-2.5 rounded-xl text-xs font-semibold tracking-wide transition-all duration-150",
              isActive
                ? "bg-[#003EED] text-white shadow-xs"
                : "text-[#0E0E0F] hover:bg-[#EDF0F3] hover:text-[#0E0E0F]"
            )}
          >
            <div className="flex items-center gap-3">
              {item.icon && (
                <span
                  className={cn(
                    "transition-colors",
                    isActive ? "text-white" : "text-[#8794A2] group-hover:text-[#0E0E0F]"
                  )}
                >
                  {item.icon}
                </span>
              )}
              <span>{item.label}</span>
            </div>
            {item.badge !== undefined && (
              <span
                className={cn(
                  "px-2 py-0.5 rounded-full text-2xs font-bold",
                  isActive
                    ? "bg-white/20 text-white"
                    : "bg-[#EDF0F3] text-[#0E0E0F] border border-[#EDF0F3]"
                )}
              >
                {item.badge}
              </span>
            )}
          </Link>
        );
      })}
    </>
  );
}

export interface DashboardShellProps {
  portalType: "super-admin" | "lab";
  portalTitle: string;
  navItems: NavItem[];
  userFullName?: string;
  userEmail?: string;
  userRole?: string;
  onLogout?: () => void;
  children: ReactNode;
}

export function DashboardShell({
  portalType,
  portalTitle,
  navItems,
  userFullName = "Enterprise User",
  userEmail = "user@imperium.local",
  userRole = "Administrator",
  onLogout,
  children,
}: DashboardShellProps) {
  const rawPathname = usePathname();
  const pathname = rawPathname || "";
  const [isMobileMenuOpen, setIsMobileMenuOpen] = useState(false);

  const labAuth = useOptionalLabAuth();
  const effectiveNavItems =
    portalType === "lab"
      ? getLabNavItemsForRole(labAuth?.user?.role, labAuth?.user?.roleName)
      : navItems;
  const effectiveUserFullName =
    portalType === "lab" && labAuth?.user?.fullName ? labAuth.user.fullName : userFullName;
  const effectiveUserEmail =
    portalType === "lab" && labAuth?.user?.email ? labAuth.user.email : userEmail;
  const effectiveUserRole =
    portalType === "lab" && labAuth?.user?.role
      ? getLabRoleDisplayName(labAuth.user.role, labAuth.user.roleName)
      : userRole;
  const effectiveOnLogout = onLogout || (portalType === "lab" ? labAuth?.logout : undefined);

  const activeHref = getActiveHref(pathname, effectiveNavItems, portalType);

  const [openCategories, setOpenCategories] = useState<Record<string, boolean>>(() => {
    const initial: Record<string, boolean> = {};
    for (const item of effectiveNavItems) {
      if (item.children && item.children.length > 0) {
        initial[item.label] = Boolean(item.defaultOpen) || itemHasActiveChild(item, activeHref);
      }
    }
    return initial;
  });

  useEffect(() => {
    setOpenCategories((prev) => {
      let changed = false;
      const next = { ...prev };
      for (const item of effectiveNavItems) {
        if (
          item.children &&
          (Boolean(item.defaultOpen) || itemHasActiveChild(item, activeHref)) &&
          next[item.label] === undefined
        ) {
          next[item.label] = true;
          changed = true;
        }
        if (item.children && itemHasActiveChild(item, activeHref) && !next[item.label]) {
          next[item.label] = true;
          changed = true;
        }
      }
      return changed ? next : prev;
    });
  }, [activeHref, effectiveNavItems]);

  const toggleCategory = (label: string) => {
    setOpenCategories((prev) => ({
      ...prev,
      [label]: !prev[label],
    }));
  };

  // Compute breadcrumbs from current pathname
  const pathSegments = pathname.split("/").filter(Boolean);
  const breadcrumbs = pathSegments.map((segment, idx) => {
    const href = "/" + pathSegments.slice(0, idx + 1).join("/");
    const label = segment.replace(/-/g, " ").replace(/\b\w/g, (char) => char.toUpperCase());
    return { href, label };
  });

  const userInitials = effectiveUserFullName
    .split(" ")
    .map((n) => n[0])
    .join("")
    .slice(0, 2)
    .toUpperCase();

  return (
    <div className="min-h-screen md:h-screen md:overflow-hidden print:h-auto print:overflow-visible flex bg-[#EDF0F3]/40 text-[#0E0E0F] font-sans">
      {/* 1. Desktop Sidebar */}
      <aside className="hidden md:flex flex-col w-64 h-full min-h-0 bg-white border-r border-[#EDF0F3] shrink-0 z-30">
        {/* Brand Header */}
        <div className="h-16 px-6 flex items-center gap-3 border-b border-[#EDF0F3] bg-white shrink-0">
          <div className="w-9 h-9 rounded-xl bg-[#003EED] text-white flex items-center justify-center shadow-xs">
            <Activity className="w-5 h-5" />
          </div>
          <div>
            <h1 className="text-sm font-bold tracking-tight text-[#0E0E0F]">
              {env.NEXT_PUBLIC_APP_NAME}
            </h1>
            <span className="text-2xs font-bold uppercase tracking-wider text-[#003EED]">
              {portalTitle}
            </span>
          </div>
        </div>

        {/* Navigation Menu */}
        <nav className="flex-1 min-h-0 px-3 py-4 space-y-1 overflow-y-auto">
          <SidebarNav
            navItems={effectiveNavItems}
            activeHref={activeHref}
            openCategories={openCategories}
            onToggleCategory={toggleCategory}
          />
        </nav>

        {/* User Profile & Logout Bottom Bar */}
        <div className="p-3 border-t border-[#EDF0F3] bg-white shrink-0">
          <div className="p-2 rounded-xl bg-[#EDF0F3]/40 border border-[#EDF0F3] flex items-center justify-between">
            <div className="flex items-center gap-2.5 min-w-0">
              <div className="w-8 h-8 rounded-lg bg-[#EDF0F3] text-[#0E0E0F] font-bold text-xs flex items-center justify-center border border-[#EDF0F3] shrink-0">
                {userInitials}
              </div>
              <div className="min-w-0 flex-1">
                <p className="text-xs font-semibold text-[#0E0E0F] truncate">
                  {effectiveUserFullName}
                </p>
                <p className="text-2xs text-[#8794A2] truncate" title={effectiveUserEmail}>
                  {effectiveUserRole} • {effectiveUserEmail}
                </p>
              </div>
            </div>
            {effectiveOnLogout && (
              <button
                type="button"
                onClick={effectiveOnLogout}
                className="p-1.5 rounded-lg text-[#8794A2] hover:text-[#EF4444] hover:bg-[#EF4444]/10 transition-colors"
                title="Log out"
                aria-label="Log out"
              >
                <LogOut className="w-4 h-4" />
              </button>
            )}
          </div>
        </div>
      </aside>

      {/* 2. Mobile Drawer */}
      {isMobileMenuOpen && (
        <div className="fixed inset-0 z-50 md:hidden flex">
          <div
            className="fixed inset-0 bg-[#0E0E0F]/40 backdrop-blur-xs"
            onClick={() => setIsMobileMenuOpen(false)}
          />
          <div className="relative w-72 max-w-[80vw] bg-white h-full flex flex-col p-4 shadow-2xl z-10">
            <div className="flex items-center justify-between pb-4 border-b border-[#EDF0F3]">
              <div className="flex items-center gap-2 font-bold text-sm text-[#0E0E0F]">
                <Activity className="w-5 h-5 text-[#003EED]" />
                <span>{portalTitle}</span>
              </div>
              <button
                type="button"
                onClick={() => setIsMobileMenuOpen(false)}
                className="p-1.5 rounded-lg text-[#8794A2] hover:text-[#0E0E0F] hover:bg-[#EDF0F3]"
              >
                <X className="w-5 h-5" />
              </button>
            </div>
            <nav className="flex-1 py-4 space-y-1 overflow-y-auto">
              <SidebarNav
                navItems={effectiveNavItems}
                activeHref={activeHref}
                openCategories={openCategories}
                onToggleCategory={toggleCategory}
                onNavigate={() => setIsMobileMenuOpen(false)}
              />
            </nav>
            {effectiveOnLogout && (
              <button
                type="button"
                onClick={effectiveOnLogout}
                className="w-full flex items-center justify-center gap-2 p-2.5 rounded-lg text-xs font-semibold text-[#EF4444] bg-[#EF4444]/10 hover:bg-[#EF4444]/20"
              >
                <LogOut className="w-4 h-4" />
                <span>Log Out</span>
              </button>
            )}
          </div>
        </div>
      )}

      {/* 3. Main Workspace Area */}
      <div className="flex-1 flex flex-col min-w-0 min-h-0">
        {/* Topbar (Glassmorphic) */}
        <header className="h-16 shrink-0 glass-topbar px-4 sm:px-8 flex items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            {/* Mobile menu trigger */}
            <button
              type="button"
              onClick={() => setIsMobileMenuOpen(true)}
              className="md:hidden p-2 rounded-lg text-[#8794A2] hover:bg-[#EDF0F3]"
              aria-label="Open navigation menu"
            >
              <Menu className="w-5 h-5" />
            </button>

            {/* Breadcrumb Trail */}
            <nav className="flex items-center gap-1.5 text-xs text-[#8794A2] font-medium">
              <span className="text-[#8794A2] font-semibold">{portalTitle}</span>
              {breadcrumbs.map((bc, idx) => (
                <div key={bc.href} className="flex items-center gap-1.5">
                  <ChevronRight className="w-3.5 h-3.5 text-[#8794A2]/50" />
                  <span
                    className={cn(
                      idx === breadcrumbs.length - 1 ? "text-[#0E0E0F] font-bold" : "text-[#8794A2]"
                    )}
                  >
                    {bc.label}
                  </span>
                </div>
              ))}
            </nav>
          </div>

          {/* Topbar Right Badges */}
          <div className="flex items-center gap-3">
            {portalType === "lab" && (
              <Link
                href="/lab/notifications"
                className="inline-flex items-center gap-1.5 text-xs font-semibold text-[#0E0E0F] bg-white border border-[#EDF0F3] hover:border-[#003EED]/40 hover:text-[#003EED] px-2.5 py-1.5 rounded-full shadow-2xs transition-colors"
                title="Notifications & SLA Escalations"
              >
                <Bell className="w-3.5 h-3.5 text-[#003EED]" />
                <span className="hidden sm:inline">Alerts</span>
              </Link>
            )}

            <span className="hidden sm:inline-flex text-2xs font-bold uppercase tracking-wider px-2.5 py-0.5 rounded-full border border-[#EDF0F3] bg-[#EDF0F3] text-[#0E0E0F] shadow-2xs">
              {env.NEXT_PUBLIC_APP_ENV}
            </span>

            <div className="hidden sm:flex items-center gap-1.5 text-2xs font-medium text-[#0E0E0F] bg-white border border-[#EDF0F3] px-2.5 py-1 rounded-full shadow-2xs">
              <Shield className="w-3.5 h-3.5 text-[#10B981]" />
              <span>TLS / HIPAA Compliant</span>
            </div>
          </div>
        </header>

        {/* Content Body */}
        <main className="flex-1 min-h-0 p-4 sm:p-8 overflow-y-auto">{children}</main>
      </div>
    </div>
  );
}
