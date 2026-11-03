import type { Metadata } from "next";
import type { ReactNode } from "react";
import "./globals.css";
import { Providers } from "./providers";
import { Shell } from "@/components/layout/Shell";
import { env } from "@/lib/env";

export const metadata: Metadata = {
  title: {
    template: `%s | ${env.NEXT_PUBLIC_APP_NAME}`,
    default: `${env.NEXT_PUBLIC_APP_NAME} — Enterprise Platform`,
  },
  description:
    "Multi-Tenant Laboratory Information Management System (LIMS) for Diagnostics and Pathology",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body className="antialiased">
        <Providers>
          <Shell>{children}</Shell>
        </Providers>
      </body>
    </html>
  );
}
