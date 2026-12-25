import React from "react";
import { GlowEffect } from "@/components/core/glow-effect";
import { ArrowRight } from "lucide-react";

interface GlowEffectButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: "blue" | "white" | "dark" | "amber" | "emerald";
  children?: React.ReactNode;
  icon?: React.ReactNode;
}

export function GlowEffectButton({
  variant = "blue",
  children = "Explore",
  icon = <ArrowRight className="h-4 w-4" />,
  className = "",
  ...props
}: GlowEffectButtonProps) {
  // Alternative lighting: blue button gets white/light cyan glow, white/light button gets rich blue glow
  const glowColors =
    variant === "blue"
      ? ["#FFFFFF", "#93C5FD", "#60A5FA", "#E0F2FE"] // White & light blue light on blue button
      : variant === "white"
        ? ["#3B82F6", "#60A5FA", "#2563EB", "#93C5FD"] // Blue light on white button
        : variant === "emerald"
          ? ["#6EE7B7", "#34D399", "#A7F3D0", "#059669"]
          : ["#3B82F6", "#60A5FA", "#93C5FD", "#2563EB"];

  const buttonStyles =
    variant === "blue"
      ? "bg-blue-600 text-white hover:bg-blue-700 outline outline-1 outline-blue-400/30 shadow-lg shadow-blue-500/20"
      : variant === "white"
        ? "bg-white text-zinc-900 hover:bg-zinc-100 outline outline-1 outline-zinc-200 shadow-lg shadow-blue-500/10"
        : variant === "emerald"
          ? "bg-emerald-600 text-white hover:bg-emerald-700 outline outline-1 outline-emerald-400/30 shadow-lg shadow-emerald-500/20"
          : "bg-zinc-950 text-zinc-50 hover:bg-zinc-900 outline outline-1 outline-[#fff2f21f]";

  return (
    <div className="relative inline-block">
      <GlowEffect colors={glowColors} mode="colorShift" blur="soft" duration={3} scale={0.95} />
      <button
        className={`relative z-10 inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-sm font-medium transition-all duration-200 active:scale-95 ${buttonStyles} ${className}`}
        {...props}
      >
        {children}
        {icon}
      </button>
    </div>
  );
}
