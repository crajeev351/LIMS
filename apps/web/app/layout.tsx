import type { Metadata } from "next";
import type { ReactNode } from "react";
import "./globals.css";
import { Providers } from "./providers";
import { env } from "@/lib/env";

export const metadata: Metadata = {
  title: {
    template: `%s | ${env.NEXT_PUBLIC_APP_NAME}`,
    default: `${env.NEXT_PUBLIC_APP_NAME} — Enterprise LIMS Platform`,
  },
  description:
    "Multi-Tenant Laboratory Information Management System (LIMS) for Diagnostics and Pathology",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body className="antialiased bg-slate-50 text-slate-900 font-sans min-h-screen">
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
