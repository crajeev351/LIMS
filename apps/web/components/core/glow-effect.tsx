"use client";

import React from "react";

export interface GlowEffectProps {
  colors?: string[];
  mode?: "colorShift" | "static" | "pulse";
  blur?: "none" | "subtle" | "soft" | "medium" | "strong";
  duration?: number;
  scale?: number;
  className?: string;
}

const BLUR_CLASS_MAP: Record<NonNullable<GlowEffectProps["blur"]>, string> = {
  none: "blur-none",
  subtle: "blur-[2px]",
  soft: "blur-sm",
  medium: "blur-md",
  strong: "blur-xl",
};

export function GlowEffect({
  colors = ["#003EED", "#3B82F6", "#60A5FA", "#003EED"],
  mode = "colorShift",
  blur = "soft",
  duration = 3,
  scale = 1,
  className = "",
}: GlowEffectProps) {
  const safeColors = colors.length >= 2 ? colors : [colors[0] || "#003EED", colors[0] || "#003EED"];
  const gradient = `linear-gradient(120deg, ${safeColors.join(", ")}, ${safeColors[0]})`;

  const animationStyle: React.CSSProperties =
    mode === "colorShift"
      ? {
          backgroundImage: gradient,
          backgroundSize: "240% 240%",
          animation: `glowShift ${duration}s ease-in-out infinite`,
        }
      : mode === "pulse"
        ? {
            backgroundImage: gradient,
            backgroundSize: "200% 200%",
            animation: `glowPulse ${duration}s ease-in-out infinite`,
          }
        : {
            backgroundImage: gradient,
          };

  return (
    <div
      aria-hidden="true"
      style={{
        transform: `scale(${scale})`,
        ...animationStyle,
      }}
      className={`pointer-events-none absolute -inset-[2px] z-0 rounded-xl opacity-90 will-change-transform ${BLUR_CLASS_MAP[blur]} ${className}`}
    />
  );
}
