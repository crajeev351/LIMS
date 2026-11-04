"use client";

import { useState, type ReactNode } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { Activity, ChevronRight, LogOut, Menu, Shield, X } from "lucide-react";
import { cn } from "@/lib/utils";
import { env } from "@/lib/env";

export interface NavItem {
  label: string;
  href: string;
  icon: ReactNode;
  badge?: string | number;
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
  const pathname = usePathname();
  const [isMobileMenuOpen, setIsMobileMenuOpen] = useState(false);

  // Compute breadcrumbs from current pathname
  const pathSegments = pathname.split("/").filter(Boolean);
  const breadcrumbs = pathSegments.map((segment, idx) => {
    const href = "/" + pathSegments.slice(0, idx + 1).join("/");
    const label = segment.replace(/-/g, " ").replace(/\b\w/g, (char) => char.toUpperCase());
    return { href, label };
  });

  const userInitials = userFullName
    .split(" ")
    .map((n) => n[0])
    .join("")
    .slice(0, 2)
    .toUpperCase();

  return (
    <div className="min-h-screen flex bg-slate-50 text-slate-900 font-sans">
      {/* 1. Desktop Frosted Glass Sidebar */}
      <aside className="hidden md:flex flex-col w-64 glass-sidebar shrink-0 z-30">
        {/* Brand Header */}
        <div className="h-16 px-6 flex items-center gap-3 border-b border-slate-200/80 bg-white/50">
          <div className="w-9 h-9 rounded-xl bg-gradient-to-br from-primary-600 to-primary-700 text-white flex items-center justify-center shadow-xs">
            <Activity className="w-5 h-5" />
          </div>
          <div>
            <h1 className="text-sm font-bold tracking-tight text-slate-900">
              {env.NEXT_PUBLIC_APP_NAME}
            </h1>
            <span className="text-2xs font-semibold uppercase tracking-wider text-primary-600">
              {portalTitle}
            </span>
          </div>
        </div>

        {/* Navigation Menu */}
        <nav className="flex-1 px-3 py-4 space-y-1 overflow-y-auto">
          {navItems.map((item) => {
            const isActive =
              pathname === item.href ||
              (item.href !== `/${portalType}` && pathname.startsWith(item.href));
            return (
              <Link
                key={item.href}
                href={item.href}
                className={cn(
                  "flex items-center justify-between px-3.5 py-2 rounded-xl text-xs font-semibold tracking-wide transition-all duration-150",
                  isActive
                    ? "bg-primary-50/90 text-primary-700 border border-primary-200/80 shadow-2xs"
                    : "text-slate-600 hover:text-slate-900 hover:bg-slate-100/70"
                )}
              >
                <div className="flex items-center gap-3">
                  <span className={cn(isActive ? "text-primary-600" : "text-slate-400")}>
                    {item.icon}
                  </span>
                  <span>{item.label}</span>
                </div>
                {item.badge !== undefined && (
                  <span
                    className={cn(
                      "px-2 py-0.5 rounded-full text-2xs font-bold",
                      isActive
                        ? "bg-primary-200/80 text-primary-800"
                        : "bg-slate-100 text-slate-600 border border-slate-200"
                    )}
                  >
                    {item.badge}
                  </span>
                )}
              </Link>
            );
          })}
        </nav>

        {/* User Profile & Logout Bottom Bar */}
        <div className="p-3 border-t border-slate-200/80 bg-white/40">
          <div className="p-2 rounded-xl bg-white/80 border border-slate-200/80 flex items-center justify-between shadow-2xs">
            <div className="flex items-center gap-2.5 min-w-0">
              <div className="w-8 h-8 rounded-lg bg-slate-100 text-slate-700 font-bold text-xs flex items-center justify-center border border-slate-200 shrink-0">
                {userInitials}
              </div>
              <div className="min-w-0 flex-1">
                <p className="text-xs font-semibold text-slate-900 truncate">{userFullName}</p>
                <p className="text-2xs text-slate-500 truncate" title={userEmail}>
                  {userRole} • {userEmail}
                </p>
              </div>
            </div>
            {onLogout && (
              <button
                type="button"
                onClick={onLogout}
                className="p-1.5 rounded-lg text-slate-400 hover:text-rose-600 hover:bg-rose-50 transition"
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
            className="fixed inset-0 bg-slate-900/40 backdrop-blur-xs"
            onClick={() => setIsMobileMenuOpen(false)}
          />
          <div className="relative w-72 max-w-[80vw] bg-white h-full flex flex-col p-4 shadow-2xl z-10">
            <div className="flex items-center justify-between pb-4 border-b border-slate-200">
              <div className="flex items-center gap-2 font-bold text-sm text-slate-900">
                <Activity className="w-5 h-5 text-primary-600" />
                <span>{portalTitle}</span>
              </div>
              <button
                type="button"
                onClick={() => setIsMobileMenuOpen(false)}
                className="p-1.5 rounded-lg text-slate-400 hover:text-slate-600 hover:bg-slate-100"
              >
                <X className="w-5 h-5" />
              </button>
            </div>
            <nav className="flex-1 py-4 space-y-1">
              {navItems.map((item) => (
                <Link
                  key={item.href}
                  href={item.href}
                  onClick={() => setIsMobileMenuOpen(false)}
                  className="flex items-center gap-3 px-3 py-2 rounded-lg text-xs font-medium text-slate-700 hover:bg-slate-100"
                >
                  {item.icon}
                  <span>{item.label}</span>
                </Link>
              ))}
            </nav>
            {onLogout && (
              <button
                type="button"
                onClick={onLogout}
                className="w-full flex items-center justify-center gap-2 p-2.5 rounded-lg text-xs font-semibold text-rose-700 bg-rose-50 hover:bg-rose-100"
              >
                <LogOut className="w-4 h-4" />
                <span>Log Out</span>
              </button>
            )}
          </div>
        </div>
      )}

      {/* 3. Main Workspace Area */}
      <div className="flex-1 flex flex-col min-w-0">
        {/* Topbar (Glassmorphic) */}
        <header className="h-16 glass-topbar px-4 sm:px-8 flex items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            {/* Mobile menu trigger */}
            <button
              type="button"
              onClick={() => setIsMobileMenuOpen(true)}
              className="md:hidden p-2 rounded-lg text-slate-500 hover:bg-slate-100"
              aria-label="Open navigation menu"
            >
              <Menu className="w-5 h-5" />
            </button>

            {/* Breadcrumb Trail */}
            <nav className="flex items-center gap-1.5 text-xs text-slate-500 font-medium">
              <span className="text-slate-400 font-semibold">{portalTitle}</span>
              {breadcrumbs.map((bc, idx) => (
                <div key={bc.href} className="flex items-center gap-1.5">
                  <ChevronRight className="w-3.5 h-3.5 text-slate-300" />
                  <span
                    className={cn(
                      idx === breadcrumbs.length - 1 ? "text-slate-900 font-bold" : "text-slate-500"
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
            <span
              className={cn(
                "hidden sm:inline-flex text-2xs font-bold uppercase tracking-wider px-2.5 py-0.5 rounded-full border shadow-2xs",
                env.NEXT_PUBLIC_APP_ENV === "production"
                  ? "bg-emerald-50 text-emerald-700 border-emerald-200"
                  : env.NEXT_PUBLIC_APP_ENV === "staging"
                    ? "bg-amber-50 text-amber-700 border-amber-200"
                    : "bg-blue-50 text-blue-700 border-blue-200"
              )}
            >
              {env.NEXT_PUBLIC_APP_ENV}
            </span>

            <div className="hidden sm:flex items-center gap-1.5 text-2xs font-medium text-slate-500 bg-white/70 border border-slate-200/80 px-2.5 py-1 rounded-full shadow-2xs">
              <Shield className="w-3.5 h-3.5 text-emerald-600" />
              <span>TLS / HIPAA Compliant</span>
            </div>
          </div>
        </header>

        {/* Content Body */}
        <main className="flex-1 p-4 sm:p-8 overflow-y-auto">{children}</main>
      </div>
    </div>
  );
}
