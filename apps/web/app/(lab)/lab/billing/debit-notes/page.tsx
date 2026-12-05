"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";

export default function DebitNotesRedirectPage() {
  const router = useRouter();
  useEffect(() => {
    router.replace("/lab/billing/credit-debit-notes?tab=debit");
  }, [router]);
  return null;
}
