import type { Config } from "tailwindcss";

const config: Config = {
  content: [
    "./app/**/*.{js,ts,jsx,tsx,mdx}",
    "./components/**/*.{js,ts,jsx,tsx,mdx}",
    "./modules/**/*.{js,ts,jsx,tsx,mdx}",
  ],
  // Strict light theme only (NO dark theme / NO dark mode)
  darkMode: ["class", '[data-mode="never"]'],
  theme: {
    extend: {
      colors: {
        background: "hsl(var(--background))",
        foreground: "hsl(var(--foreground))",
        // KAVRON Design System Core Palette
        kavron: {
          blue: "#003EED",
          "blue-hover": "#0033C7",
          black: "#0E0E0F",
          yellow: "#FDC603",
          white: "#FFFFFF",
          "cool-grey": "#EDF0F3",
          "metal-grey": "#8794A2",
          "text-secondary": "#525E6B",
          "border-strong": "#D5DBE3",
        },
        "near-black": "#0E0E0F",
        "cool-grey": "#EDF0F3",
        "metal-grey": "#8794A2",
        "signal-yellow": "#FDC603",
        "text-secondary": "#525E6B",
        "border-strong": "#D5DBE3",
        canvas: "#F7F9FB",
        surface: {
          DEFAULT: "#FFFFFF",
          muted: "#EDF0F3",
          subtle: "#F7F9FB",
        },
        line: {
          DEFAULT: "#EDF0F3",
          strong: "#D5DBE3",
        },
        ink: {
          DEFAULT: "#0E0E0F",
          muted: "#525E6B",
          subtle: "#8794A2",
        },
        status: {
          success: "#0C875E",
          "success-tint": "#ECFDF5",
          "success-ink": "#065F46",
          error: "#D83D3D",
          "error-tint": "#FEF2F2",
          "error-ink": "#991B1B",
          "warning-tint": "#FEF9E7",
          "warning-ink": "#854D0E",
          "info-tint": "#EFF4FF",
        },
        primary: {
          50: "#eef3ff",
          100: "#d9e5ff",
          200: "#bcd2ff",
          300: "#8eb5ff",
          400: "#598dff",
          500: "#2d63ff",
          600: "#003EED", // Vivid Blue (Official KAVRON primary brand)
          700: "#0033C7", // Vivid Blue Hover
          800: "#00299e",
          900: "#00237e",
          950: "#00134f",
          DEFAULT: "#003EED",
          foreground: "#ffffff",
        },
        clinical: {
          teal: "#003EED",
          cyan: "#0033C7",
          navy: "#0E0E0F",
          amber: "#FDC603",
          rose: "#D83D3D",
          emerald: "#0C875E",
        },
        card: {
          DEFAULT: "hsl(var(--card))",
          foreground: "hsl(var(--card-foreground))",
        },
        muted: {
          DEFAULT: "hsl(var(--muted))",
          foreground: "hsl(var(--muted-foreground))",
        },
        border: "hsl(var(--border))",
        input: "hsl(var(--input))",
      },
      boxShadow: {
        glass: "0 8px 32px 0 rgba(14, 14, 15, 0.05)",
        "glass-sm": "0 2px 8px 0 rgba(14, 14, 15, 0.03)",
        "glass-lg": "0 16px 48px 0 rgba(14, 14, 15, 0.07)",
        xs: "0 1px 2px 0 rgba(0, 0, 0, 0.04)",
        "2xs": "0 1px 1px 0 rgba(0, 0, 0, 0.02)",
      },
      fontSize: {
        "2xs": ["0.6875rem", { lineHeight: "0.875rem" }],
      },
      borderRadius: {
        lg: "var(--radius)",
        md: "calc(var(--radius) - 2px)",
        sm: "calc(var(--radius) - 4px)",
      },
      fontFamily: {
        sans: [
          "var(--font-inter)",
          "Inter",
          "-apple-system",
          "BlinkMacSystemFont",
          '"Segoe UI"',
          "Roboto",
          "sans-serif",
        ],
        mono: [
          "var(--font-jetbrains-mono)",
          '"JetBrains Mono"',
          "ui-monospace",
          "SFMono-Regular",
          "Menlo",
          "monospace",
        ],
      },
    },
  },
  plugins: [],
};

export default config;
