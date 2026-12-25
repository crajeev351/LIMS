"use client";

import { useState } from "react";
import Link from "next/link";
import { Activity, ArrowRight, CalendarCheck, Sparkles } from "lucide-react";
import { env } from "@/lib/env";
import { BookLiveDemoModal } from "@/components/marketing/BookLiveDemoModal";
import { GlowEffect } from "@/components/core/glow-effect";
import "./landing.css";

export default function HomePage() {
  const [isDemoModalOpen, setIsDemoModalOpen] = useState(false);

  return (
    <div className="min-h-screen flex flex-col bg-white text-ink font-sans selection:bg-primary/10 selection:text-primary">
      {/* Top Application Header */}
      <header className="sticky top-0 z-40 w-full border-b border-[#edf1f6] bg-white/95 backdrop-blur-sm">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 h-20 flex items-center justify-between">
          {/* Brand Logo */}
          <div className="flex items-center gap-3">
            <Link
              href="/"
              className="flex items-center gap-3 font-extrabold text-xl text-ink tracking-tight hover:opacity-90 transition"
            >
              <div className="w-10 h-10 rounded-[13px] bg-gradient-to-br from-[#3473f1] to-[#204dcc] border border-white/35 text-white flex items-center justify-center shadow-[0_7px_18px_rgba(40,88,216,0.2)]">
                <Activity className="w-6 h-6" />
              </div>
              <div className="flex flex-col">
                <span className="leading-none text-lg font-bold text-[#18253a]">
                  {env.NEXT_PUBLIC_APP_NAME}
                </span>
                <span className="text-[10px] font-bold tracking-widest uppercase text-[#8491a3] mt-0.5">
                  Clinical Diagnostic Platform
                </span>
              </div>
            </Link>
          </div>

          {/* Header Action Buttons */}
          <div className="flex items-center gap-3">
            {/* Blue button -> White light glow */}
            <div className="relative group">
              <GlowEffect
                colors={["#FFFFFF", "#DBEAFE", "#93C5FD", "#FFFFFF"]}
                mode="colorShift"
                blur="soft"
                duration={3}
                scale={1.01}
                className="rounded-xl opacity-85 group-hover:opacity-100 transition-opacity"
              />
              <button
                onClick={() => setIsDemoModalOpen(true)}
                className="relative z-10 overflow-hidden glow-sheen-white inline-flex items-center gap-2 px-5 py-2.5 rounded-xl text-xs font-bold text-white bg-primary hover:bg-primary-700 ring-1 ring-white/50 shadow-[0_0_18px_rgba(255,255,255,0.65),0_6px_18px_rgba(0,62,237,0.32)] transition-colors duration-200"
              >
                <CalendarCheck className="w-4 h-4 relative z-10" />
                <span className="relative z-10">Book a Demo</span>
              </button>
            </div>

            {/* White button -> Blue light glow strictly outside (stays pure white on hover) */}
            <div className="relative group">
              <GlowEffect
                colors={["#003EED", "#3B82F6", "#60A5FA", "#003EED"]}
                mode="colorShift"
                blur="soft"
                duration={3}
                scale={1.01}
                className="rounded-xl opacity-75 group-hover:opacity-100 transition-opacity"
              />
              <Link
                href="/login"
                className="relative z-10 overflow-hidden glow-sheen-blue inline-flex items-center gap-2 px-5 py-2.5 rounded-xl text-xs font-bold text-ink bg-white border border-primary/25 hover:border-primary/60 hover:bg-white shadow-[0_0_14px_rgba(0,62,237,0.22)] transition-colors duration-200"
              >
                <span className="relative z-10">Launch Platform</span>
                <ArrowRight className="w-3.5 h-3.5 text-primary relative z-10" />
              </Link>
            </div>
          </div>
        </div>
      </header>

      {/* Main Centered Hero Viewport with Animated Scientific Background */}
      <main className="imperium-landing-hero py-16 sm:py-24 animate-page-flow">
        {/* Animated Backdrop from imperiumlogin.zip LandingPage */}
        <div className="hero-backdrop" aria-hidden="true">
          <div className="hero-glow hero-glow-one" />
          <div className="hero-glow hero-glow-two" />
          <div className="hero-grid" />
          <svg
            className="hero-network"
            viewBox="0 0 1440 680"
            preserveAspectRatio="none"
            fill="none"
          >
            <path
              className="network-line network-line-a"
              d="M-40 470C185 470 184 305 390 305S620 440 820 330s275-128 660-128"
            />
            <path
              className="network-line network-line-b"
              d="M-80 550C155 550 236 400 420 400s228 106 410 48 295-164 690-164"
            />
            <circle className="network-node node-one" cx="390" cy="305" r="5" />
            <circle className="network-node node-two" cx="820" cy="330" r="5" />
            <circle className="network-node node-three" cx="1135" cy="245" r="4" />
          </svg>
          <span className="hero-particle particle-one" />
          <span className="hero-particle particle-two" />
          <span className="hero-particle particle-three" />
          <span className="hero-particle particle-four" />
        </div>

        <div className="relative z-10 max-w-5xl mx-auto px-4 sm:px-6 lg:px-8 text-center space-y-8">
          {/* Eyebrow Badge */}
          <div className="imperium-landing-eyebrow">
            <Sparkles className="w-3.5 h-3.5 text-[#4980e8] shrink-0" />
            <span>Unified Multi-Tenant Diagnostic Intelligence</span>
          </div>

          {/* Main Hero Headline */}
          <div className="space-y-4">
            <h1 className="text-4xl sm:text-5xl md:text-6xl font-black text-[#111b2b] tracking-tight leading-[1.08]">
              Connect Your Entire Diagnostic Ecosystem with{" "}
              <span className="imperium-landing-headline-accent">Imperium LIMS</span>
            </h1>

            <p className="max-w-3xl mx-auto text-base sm:text-lg text-[#77859a] leading-relaxed pt-2">
              A premium enterprise multi-tenant Laboratory Information Management System engineered
              by <strong className="text-[#18253a]">Imperium Official</strong>. Building
              state-of-the-art diagnostic ecosystems to seamlessly connect pathologists, automated
              biochemistry analyzers, technician teams, and multi-branch clinical networks.
            </p>
          </div>

          {/* Two Main Call-to-Action Buttons */}
          <div className="pt-4 flex flex-col sm:flex-row items-center justify-center gap-5">
            {/* Blue button -> White light glow */}
            <div className="relative group w-full sm:w-auto">
              <GlowEffect
                colors={["#FFFFFF", "#E0F2FE", "#93C5FD", "#FFFFFF"]}
                mode="colorShift"
                blur="medium"
                duration={3}
                scale={1.03}
                className="rounded-xl opacity-90 group-hover:opacity-100 transition-opacity"
              />
              <button
                onClick={() => setIsDemoModalOpen(true)}
                className="relative z-10 overflow-hidden glow-sheen-white w-full sm:w-auto inline-flex items-center justify-center gap-2.5 px-8 py-4 rounded-xl text-sm font-bold text-white bg-primary hover:bg-primary-700 ring-1 ring-white/60 shadow-[0_0_24px_rgba(255,255,255,0.85),0_10px_28px_rgba(0,62,237,0.38)] hover:-translate-y-0.5 transition-all duration-200"
              >
                <CalendarCheck className="w-5 h-5 text-white relative z-10" />
                <span className="relative z-10">Book a Live Demo</span>
              </button>
            </div>

            {/* White button -> Blue light glow strictly outside (stays pure white on hover) */}
            <div className="relative group w-full sm:w-auto">
              <GlowEffect
                colors={["#003EED", "#2563EB", "#60A5FA", "#003EED"]}
                mode="colorShift"
                blur="medium"
                duration={3}
                scale={1.03}
                className="rounded-xl opacity-80 group-hover:opacity-100 transition-opacity"
              />
              <Link
                href="/login"
                className="relative z-10 overflow-hidden glow-sheen-blue w-full sm:w-auto inline-flex items-center justify-center gap-2 px-8 py-4 rounded-xl text-sm font-bold text-ink bg-white border border-primary/30 hover:border-primary/70 hover:bg-white shadow-[0_0_22px_rgba(0,62,237,0.28)] hover:-translate-y-0.5 transition-all duration-200"
              >
                <span className="relative z-10">Launch Platform</span>
                <ArrowRight className="w-4 h-4 text-primary relative z-10" />
              </Link>
            </div>
          </div>
        </div>
      </main>

      {/* Global Minimal Footer (No portal links) */}
      <footer className="border-t border-[#edf1f6] bg-white py-6">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 flex items-center justify-center text-xs text-[#8491a3]">
          <div className="flex items-center gap-2">
            <div className="w-5 h-5 rounded-md bg-gradient-to-br from-[#3473f1] to-[#204dcc] text-white flex items-center justify-center">
              <Activity className="w-3 h-3" />
            </div>
            <span className="font-bold text-[#18253a]">{env.NEXT_PUBLIC_APP_NAME}</span>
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
