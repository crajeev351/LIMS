"use client";

import { useState } from "react";
import Link from "next/link";
import { Activity, ArrowRight, CalendarCheck, Sparkles } from "lucide-react";
import { env } from "@/lib/env";
import { BookLiveDemoModal } from "@/components/marketing/BookLiveDemoModal";

export default function HomePage() {
  const [isDemoModalOpen, setIsDemoModalOpen] = useState(false);

  return (
    <div className="min-h-screen flex flex-col bg-white text-ink font-sans selection:bg-primary/10 selection:text-primary">
      {/* Top Application Header */}
      <header className="sticky top-0 z-40 w-full border-b border-line bg-white/95 ">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 h-20 flex items-center justify-between">
          {/* Brand Logo */}
          <div className="flex items-center gap-3">
            <Link
              href="/"
              className="flex items-center gap-3 font-extrabold text-xl text-ink tracking-tight hover:opacity-90 transition"
            >
              <div className="w-10 h-10 rounded-2xl bg-primary text-white flex items-center justify-center ">
                <Activity className="w-6 h-6" />
              </div>
              <div className="flex flex-col">
                <span className="leading-none text-lg font-bold">{env.NEXT_PUBLIC_APP_NAME}</span>
                <span className="text-[10px] font-bold tracking-widest uppercase text-ink-subtle mt-0.5">
                  Clinical Diagnostic Platform
                </span>
              </div>
            </Link>
          </div>

          {/* Header Action Buttons (No Navigation Links) */}
          <div className="flex items-center gap-3">
            <button
              onClick={() => setIsDemoModalOpen(true)}
              className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl text-xs font-bold text-white bg-primary hover:bg-primary-700  transition-colors duration-200"
            >
              <CalendarCheck className="w-4 h-4" />
              <span>Book a Demo</span>
            </button>

            <Link
              href="/login"
              className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl text-xs font-bold text-ink bg-white border border-line hover:border-primary hover:bg-surface-muted/30  transition-colors duration-200"
            >
              <span>Launch Platform</span>
              <ArrowRight className="w-3.5 h-3.5 text-primary" />
            </Link>
          </div>
        </div>
      </header>

      {/* Main Centered Hero Viewport */}
      <main className="flex-1 flex flex-col justify-center items-center relative py-16 sm:py-24 overflow-hidden bg-canvas animate-page-flow">
        {/* Subtle background ambient blur circle */}
        <div className="absolute top-1/2 left-1/2 -translate-x-1/2 -translate-y-1/2 w-[650px] h-[350px] bg-primary/5 rounded-full blur-3xl pointer-events-none" />

        <div className="relative max-w-5xl mx-auto px-4 sm:px-6 lg:px-8 text-center space-y-8">
          {/* Badge */}
          <div className="inline-flex items-center gap-2 px-4 py-1.5 rounded-full text-xs font-bold uppercase tracking-wider bg-white border border-line text-primary ">
            <Sparkles className="w-3.5 h-3.5 text-primary" />
            <span>Unified Multi-Tenant Diagnostic Intelligence</span>
          </div>

          {/* Main Hero Headline */}
          <div className="space-y-4">
            <h1 className="text-4xl sm:text-5xl md:text-6xl font-black text-ink tracking-tight leading-[1.12]">
              Connect Your Entire Diagnostic Ecosystem with{" "}
              <span className="text-primary underline decoration-[#003EED]/20 underline-offset-8">
                Imperium LIMS
              </span>
            </h1>

            <p className="max-w-3xl mx-auto text-base sm:text-lg text-ink-subtle leading-relaxed pt-2">
              A premium enterprise multi-tenant Laboratory Information Management System engineered
              by <strong className="text-ink">Imperium Official</strong>. Building state-of-the-art
              diagnostic ecosystems to seamlessly connect pathologists, automated biochemistry
              analyzers, technician teams, and multi-branch clinical networks.
            </p>
          </div>

          {/* Two Main Call-to-Action Buttons */}
          <div className="pt-4 flex flex-col sm:flex-row items-center justify-center gap-4">
            <button
              onClick={() => setIsDemoModalOpen(true)}
              className="w-full sm:w-auto inline-flex items-center justify-center gap-2.5 px-8 py-4 rounded-xl text-sm font-bold text-white bg-primary hover:bg-primary-700  hover:shadow-xl hover:-translate-y-0.5 transition-colors duration-200"
            >
              <CalendarCheck className="w-5 h-5 text-white" />
              <span>Book a Live Demo</span>
            </button>

            <Link
              href="/login"
              className="w-full sm:w-auto inline-flex items-center justify-center gap-2 px-8 py-4 rounded-xl text-sm font-bold text-ink bg-white border-2 border-line hover:border-primary hover:bg-surface-muted/30   transition-colors duration-200"
            >
              <span>Launch Platform</span>
              <ArrowRight className="w-4 h-4 text-primary" />
            </Link>
          </div>
        </div>
      </main>

      {/* Global Minimal Footer (No portal links) */}
      <footer className="border-t border-line bg-white py-6">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 flex items-center justify-center text-xs text-ink-subtle">
          <div className="flex items-center gap-2">
            <div className="w-5 h-5 rounded-md bg-primary text-white flex items-center justify-center">
              <Activity className="w-3 h-3" />
            </div>
            <span className="font-bold text-ink">{env.NEXT_PUBLIC_APP_NAME}</span>
            <span>•</span>
            <span>© {new Date().getFullYear()} Imperium Official. All rights reserved.</span>
          </div>
        </div>
      </footer>

      {/* Modals */}
      <BookLiveDemoModal isOpen={isDemoModalOpen} onClose={() => setIsDemoModalOpen(false)} />
    </div>
  );
}
