"use client";

import React, { useEffect, useState } from "react";

interface GlowEffectProps {
  colors?: string[];
  mode?: "colorShift" | "static" | "pulse";
  blur?: "soft" | "medium" | "strong";
  duration?: number;
  scale?: number;
  className?: string;
}

export function GlowEffect({
  colors = ["#3B82F6", "#60A5FA", "#93C5FD", "#2563EB"],
  mode = "colorShift",
  blur = "soft",
  duration = 3,
  scale = 0.9,
  className = "",
}: GlowEffectProps) {
  const [hue, setHue] = useState(0);

  useEffect(() => {
    if (mode !== "colorShift") return;

    const interval = setInterval(
      () => {
        setHue((prev) => (prev + 1) % 360);
      },
      (duration * 1000) / 360
    );

    return () => clearInterval(interval);
  }, [mode, duration]);

  const blurValue = blur === "soft" ? "blur-md" : blur === "strong" ? "blur-xl" : "blur-lg";

  const gradientColors = colors.map((color) => color);

  return (
    <div
      className={`absolute -inset-0.5 rounded-lg ${blurValue} opacity-75 z-0 pointer-events-none ${className}`}
    >
      <div
        className="absolute inset-0 rounded-lg"
        style={{
          background: `linear-gradient(90deg, ${gradientColors.join(", ")}, ${gradientColors[0]})`,
          filter: blur === "soft" ? "blur(8px)" : blur === "strong" ? "blur(12px)" : "blur(10px)",
          scale: mode === "pulse" ? `${scale * 1.1}` : "1",
          opacity: mode === "pulse" ? 0.5 : 0.75,
        }}
      />
      {mode === "colorShift" && (
        <div
          className="absolute inset-0 rounded-lg transition-all duration-100"
          style={{
            background: `linear-gradient(90deg, hsl(${hue}, 100%, 60%), hsl(${
              (hue + 60) % 360
            }, 100%, 60%), hsl(${(hue + 120) % 360}, 100%, 60%))`,
            scale: scale,
          }}
        />
      )}
    </div>
  );
}
