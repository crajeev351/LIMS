"use client";

import {
  memo,
  useCallback,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { Activity, Bell, ChevronDown, ChevronRight, LogOut, Menu, X } from "lucide-react";
import { cn } from "@/lib/utils";
import { env } from "@/lib/env";
import { useOptionalLabAuth } from "@/modules/auth/LabAuthProvider";
import { getLabNavItemsForRole, getLabRoleDisplayName } from "@/modules/lab/navigation";

// Preserve sidebar scroll position across route mounts so clicking items never jumps to top
const savedSidebarScroll: Record<string, number> = {};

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

// Only prefetch sidebar links in production builds; in `next dev`, prefetching 15-40+
// routes simultaneously saturates the single-threaded compiler and stalls clicks.
const PREFETCH_IN_PROD = process.env.NODE_ENV === "production";

interface SidebarNavProps {
  navItems: NavItem[];
  activeHref: string | null;
  pendingHref: string | null;
  openCategories: Record<string, boolean>;
  onToggleCategory: (label: string) => void;
  onSelectHref: (href: string) => void;
  onNavigate?: () => void;
  depth?: number;
  isHidden?: boolean;
}

const SidebarNav = memo(function SidebarNav({
  navItems,
  activeHref,
  pendingHref,
  openCategories,
  onToggleCategory,
  onSelectHref,
  onNavigate,
  depth = 0,
  isHidden = false,
}: SidebarNavProps) {
  const isNested = depth > 0;
  return (
    <>
      {navItems.map((item) => {
        if (item.isSection) {
          return (
            <div
              key={`section-${item.label}`}
              className="px-2.5 pt-4 pb-1 text-[10px] font-semibold uppercase tracking-[0.06em] text-ink-subtle select-none"
            >
              {item.label}
            </div>
          );
        }

        if (item.children && item.children.length > 0) {
          const hasActiveChild = itemHasActiveChild(item, activeHref);
          const isOpen = Boolean(openCategories[item.label]);
          return (
            <div key={`category-${depth}-${item.label}`} className="space-y-0.5">
              <button
                type="button"
                onClick={() => onToggleCategory(item.label)}
                aria-expanded={isOpen}
                className={cn(
                  "w-full group flex items-center justify-between transition-colors duration-100 rounded-lg",
                  isNested
                    ? "px-2.5 py-1.5 text-[12.5px] font-medium"
                    : "px-2.5 py-1.5 text-[12.5px] font-medium",
                  hasActiveChild
                    ? "bg-status-info-tint/70 text-primary"
                    : "text-ink-muted hover:bg-surface-muted/70 hover:text-ink"
                )}
              >
                <div className="flex items-center gap-2 min-w-0">
                  {item.icon && (
                    <span
                      className={cn(
                        "shrink-0 transition-colors [&>svg]:w-4 [&>svg]:h-4",
                        hasActiveChild ? "text-primary" : "text-ink-subtle group-hover:text-ink"
                      )}
                    >
                      {item.icon}
                    </span>
                  )}
                  <span className="text-left truncate whitespace-nowrap">{item.label}</span>
                </div>
                <div className="flex items-center gap-1 shrink-0">
                  {item.badge !== undefined && (
                    <span className="px-1.5 py-0.5 rounded-md text-[10px] font-semibold bg-surface-muted text-ink tabular-nums">
                      {item.badge}
                    </span>
                  )}
                  <ChevronDown
                    className={cn(
                      "w-3.5 h-3.5 transition-transform duration-200 ease-out",
                      hasActiveChild ? "text-primary" : "text-ink-subtle",
                      isOpen ? "rotate-0" : "-rotate-90"
                    )}
                  />
                </div>
              </button>

              <div
                className="accordion-content"
                data-open={isOpen ? "true" : "false"}
                aria-hidden={!isOpen}
              >
                <div className="accordion-inner">
                  <div className="mt-0.5 ml-3 pl-2 border-l border-line space-y-0.5 pb-0.5">
                    <SidebarNav
                      navItems={item.children}
                      activeHref={activeHref}
                      pendingHref={pendingHref}
                      openCategories={openCategories}
                      onToggleCategory={onToggleCategory}
                      onSelectHref={onSelectHref}
                      onNavigate={onNavigate}
                      depth={depth + 1}
                      isHidden={isHidden || !isOpen}
                    />
                  </div>
                </div>
              </div>
            </div>
          );
        }

        const effectiveActiveHref = pendingHref || activeHref;
        const isActive = Boolean(item.href && item.href === effectiveActiveHref);
        const isPending = Boolean(
          item.href && item.href === pendingHref && item.href !== activeHref
        );
        return (
          <Link
            key={item.href || item.label}
            href={item.href || "#"}
            prefetch={PREFETCH_IN_PROD && !isHidden}
            tabIndex={isHidden ? -1 : undefined}
            onClick={() => {
              if (item.href) onSelectHref(item.href);
              onNavigate?.();
            }}
            className={cn(
              "group flex items-center justify-between transition-colors duration-100 rounded-lg",
              isNested ? "px-2.5 py-1.5 text-[12.5px]" : "px-2.5 py-1.5 text-[12.5px]",
              isActive
                ? "bg-status-info-tint text-primary font-medium"
                : "text-ink-muted hover:bg-surface-muted/70 hover:text-ink font-normal"
            )}
          >
            <div className="flex items-center gap-2 min-w-0">
              {item.icon && (
                <span
                  className={cn(
                    "shrink-0 transition-colors [&>svg]:w-4 [&>svg]:h-4",
                    isActive ? "text-primary" : "text-ink-subtle group-hover:text-ink"
                  )}
                >
                  {item.icon}
                </span>
              )}
              <span className="truncate whitespace-nowrap">{item.label}</span>
            </div>
            {isPending ? (
              <span className="w-2 h-2 rounded-full bg-primary/70 animate-pulse shrink-0" />
            ) : item.badge !== undefined ? (
              <span
                className={cn(
                  "px-1.5 py-0.5 rounded-md text-[10px] font-semibold shrink-0 tabular-nums",
                  isActive ? "bg-primary/10 text-primary" : "bg-surface-muted text-ink"
                )}
              >
                {item.badge}
              </span>
            ) : null}
          </Link>
        );
      })}
    </>
  );
});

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
  const [pendingHref, setPendingHref] = useState<string | null>(null);
  const sidebarNavRef = useRef<HTMLElement | null>(null);

  useEffect(() => {
    setPendingHref(null);
  }, [pathname]);

  const handleSelectHref = useCallback(
    (href: string) => {
      if (href.replace(/\/+$/, "") !== pathname.replace(/\/+$/, "")) {
        setPendingHref(href);
      }
    },
    [pathname]
  );

  // Restore sidebar scroll position before paint so navigation never snaps back to top
  useLayoutEffect(() => {
    const el = sidebarNavRef.current;
    if (el && savedSidebarScroll[portalType] !== undefined) {
      el.scrollTop = savedSidebarScroll[portalType];
    }
  }, [portalType, pathname]);

  const handleSidebarScroll = useCallback(() => {
    if (sidebarNavRef.current) {
      savedSidebarScroll[portalType] = sidebarNavRef.current.scrollTop;
    }
  }, [portalType]);

  const labAuth = useOptionalLabAuth();
  const effectiveNavItems = useMemo(
    () =>
      portalType === "lab"
        ? getLabNavItemsForRole(labAuth?.user?.role, labAuth?.user?.roleName)
        : navItems,
    [portalType, labAuth?.user?.role, labAuth?.user?.roleName, navItems]
  );
  const effectiveUserFullName =
    portalType === "lab" && labAuth?.user?.fullName ? labAuth.user.fullName : userFullName;
  const effectiveUserEmail =
    portalType === "lab" && labAuth?.user?.email ? labAuth.user.email : userEmail;
  const effectiveUserRole =
    portalType === "lab" && labAuth?.user?.role
      ? getLabRoleDisplayName(labAuth.user.role, labAuth.user.roleName)
      : userRole;
  const effectiveOnLogout = onLogout || (portalType === "lab" ? labAuth?.logout : undefined);

  const activeHref = useMemo(
    () => getActiveHref(pathname, effectiveNavItems, portalType),
    [pathname, effectiveNavItems, portalType]
  );

  const [openCategories, setOpenCategories] = useState<Record<string, boolean>>(() => {
    const initial: Record<string, boolean> = {};
    const visit = (items: NavItem[]) => {
      for (const item of items) {
        if (item.children && item.children.length > 0) {
          initial[item.label] = Boolean(item.defaultOpen) || itemHasActiveChild(item, activeHref);
          visit(item.children);
        }
      }
    };
    visit(effectiveNavItems);
    return initial;
  });

  useEffect(() => {
    setOpenCategories((prev) => {
      let changed = false;
      const next = { ...prev };
      const visit = (items: NavItem[]) => {
        for (const item of items) {
          if (item.children && item.children.length > 0) {
            if (
              (Boolean(item.defaultOpen) || itemHasActiveChild(item, activeHref)) &&
              next[item.label] === undefined
            ) {
              next[item.label] = true;
              changed = true;
            }
            if (itemHasActiveChild(item, activeHref) && !next[item.label]) {
              next[item.label] = true;
              changed = true;
            }
            visit(item.children);
          }
        }
      };
      visit(effectiveNavItems);
      return changed ? next : prev;
    });
  }, [activeHref, effectiveNavItems]);

  const toggleCategory = useCallback((label: string) => {
    setOpenCategories((prev) => ({
      ...prev,
      [label]: !prev[label],
    }));
  }, []);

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
    <div className="min-h-screen md:h-screen md:overflow-hidden print:h-auto print:overflow-visible flex bg-canvas text-ink font-sans">
      {/* 1. Desktop Sidebar */}
      <aside className="hidden md:flex flex-col w-64 h-full min-h-0 bg-white border-r border-line shrink-0 z-30">
        {/* Brand Header (Matches Stitch) */}
        <div className="h-[52px] px-4 flex items-center gap-2.5 border-b border-line bg-surface shrink-0">
          <div className="w-7 h-7 rounded-lg bg-primary text-white flex items-center justify-center shrink-0">
            <Activity className="w-4 h-4" />
          </div>
          <div className="leading-tight min-w-0 flex-1">
            <h1 className="text-[13px] font-semibold tracking-tight text-ink truncate">
              {env.NEXT_PUBLIC_APP_NAME}
            </h1>
            <span className="block text-[10px] font-medium text-ink-muted truncate">
              {portalType === "lab" ? "Laboratory Portal" : portalTitle}
            </span>
          </div>
          <span className="w-1.5 h-1.5 rounded-full bg-signal-yellow shrink-0" title="Active" />
        </div>

        {/* Navigation Menu */}
        <nav
          ref={sidebarNavRef}
          onScroll={handleSidebarScroll}
          className="flex-1 min-h-0 px-2.5 py-3 space-y-0.5 overflow-y-auto overscroll-contain"
        >
          <SidebarNav
            navItems={effectiveNavItems}
            activeHref={activeHref}
            pendingHref={pendingHref}
            openCategories={openCategories}
            onToggleCategory={toggleCategory}
            onSelectHref={handleSelectHref}
          />
        </nav>

        {/* User Profile & Logout Bottom Bar (Flat Stitch Footer) */}
        <div className="px-3 py-2.5 border-t border-line bg-surface shrink-0">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-2.5 min-w-0">
              <div className="w-8 h-8 rounded-full bg-surface-muted text-ink font-semibold text-xs flex items-center justify-center shrink-0">
                {userInitials}
              </div>
              <div className="min-w-0 flex-1 leading-tight">
                <p className="text-[12.5px] font-semibold text-ink truncate">
                  {effectiveUserFullName}
                </p>
                <p className="text-[11px] text-ink-muted truncate" title={effectiveUserEmail}>
                  {effectiveUserRole}
                </p>
              </div>
            </div>
            {effectiveOnLogout && (
              <button
                type="button"
                onClick={effectiveOnLogout}
                className="p-1.5 rounded-md text-ink-subtle hover:text-status-error hover:bg-status-error-tint transition-colors"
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
            className="fixed inset-0 bg-ink/45 animate-fade-in-soft"
            onClick={() => setIsMobileMenuOpen(false)}
          />
          <div className="relative w-72 max-w-[80vw] bg-white h-full flex flex-col p-4 shadow-2xl z-10 animate-drawer-slide">
            <div className="flex items-center justify-between pb-4 border-b border-line">
              <div className="flex items-center gap-2 font-bold text-sm text-ink">
                <Activity className="w-5 h-5 text-primary" />
                <span>{portalTitle}</span>
              </div>
              <button
                type="button"
                onClick={() => setIsMobileMenuOpen(false)}
                className="p-1.5 rounded-lg text-ink-subtle hover:text-ink hover:bg-surface-muted transition-all duration-180 ease-butter"
              >
                <X className="w-5 h-5" />
              </button>
            </div>
            <nav className="flex-1 py-4 space-y-1 overflow-y-auto">
              <SidebarNav
                navItems={effectiveNavItems}
                activeHref={activeHref}
                pendingHref={pendingHref}
                openCategories={openCategories}
                onToggleCategory={toggleCategory}
                onSelectHref={handleSelectHref}
                onNavigate={() => setIsMobileMenuOpen(false)}
              />
            </nav>
            {effectiveOnLogout && (
              <button
                type="button"
                onClick={effectiveOnLogout}
                className="w-full flex items-center justify-center gap-2 p-2.5 rounded-lg text-xs font-semibold text-status-error bg-status-error/10 hover:bg-status-error/20 transition-all duration-180 ease-butter"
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
        {/* Topbar (Flat, crisp 1px border) */}
        <header className="h-[52px] shrink-0 bg-surface border-b border-line sticky top-0 z-30 px-4 sm:px-6 flex items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            {/* Mobile menu trigger */}
            <button
              type="button"
              onClick={() => setIsMobileMenuOpen(true)}
              className="md:hidden p-2 rounded-lg text-ink-subtle hover:bg-surface-muted transition-all duration-180 ease-butter"
              aria-label="Open navigation menu"
            >
              <Menu className="w-5 h-5" />
            </button>

            {/* Breadcrumb Trail */}
            <nav className="flex items-center gap-1.5 text-xs text-ink-subtle font-medium">
              <span className="text-ink-subtle font-semibold">{portalTitle}</span>
              {breadcrumbs.map((bc, idx) => (
                <div key={bc.href} className="flex items-center gap-1.5">
                  <ChevronRight className="w-3.5 h-3.5 text-ink-subtle/50" />
                  <span
                    className={cn(
                      idx === breadcrumbs.length - 1 ? "text-ink font-bold" : "text-ink-subtle"
                    )}
                  >
                    {bc.label}
                  </span>
                </div>
              ))}
            </nav>
          </div>

          {/* Topbar Right Badges (Smooth transitions) */}
          <div className="flex items-center gap-2 shrink-0">
            <span className="hidden sm:inline-flex text-[10.5px] font-semibold uppercase tracking-[0.04em] px-2 py-1 rounded-md bg-surface-muted text-ink-muted transition-all duration-180 ease-butter">
              {env.NEXT_PUBLIC_APP_ENV}
            </span>

            <div className="hidden sm:flex items-center gap-1.5 text-[10.5px] font-semibold tracking-[0.02em] text-ink bg-surface border border-line-strong px-2 py-1 rounded-md transition-all duration-180 ease-butter">
              <span>ISO/IEC 17025</span>
            </div>

            {portalType === "lab" && (
              <Link
                href="/lab/notifications"
                className="relative inline-flex items-center justify-center w-8 h-8 text-ink-muted bg-surface border border-line-strong hover:border-primary hover:text-primary rounded-lg transition-all duration-180 ease-butter"
                title="Notifications & SLA Escalations"
                aria-label="Notifications"
              >
                <Bell className="w-4 h-4" />
                <span className="w-1.5 h-1.5 rounded-full bg-signal-yellow absolute top-1.5 right-1.5" />
              </Link>
            )}
          </div>
        </header>

        {/* Content Body (GPU-composited flow transition per route; shell stays rock-solid) */}
        <main className="flex-1 min-h-0 p-4 sm:p-6 overflow-y-auto overscroll-contain">
          <div key={pathname} className="animate-page-flow">
            {children}
          </div>
        </main>
      </div>
    </div>
  );
}
