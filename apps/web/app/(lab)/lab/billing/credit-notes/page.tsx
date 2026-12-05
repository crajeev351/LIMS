"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";

export default function CreditNotesRedirectPage() {
  const router = useRouter();
  useEffect(() => {
    router.replace("/lab/billing/credit-debit-notes?tab=credit");
  }, [router]);
  return null;
}
