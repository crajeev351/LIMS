"use client";

import { Suspense } from "react";
import { useSearchParams } from "next/navigation";
import { NoteManagementPanel } from "@/components/billing/NoteManagementPanel";

function CreditDebitNotesContent() {
  const searchParams = useSearchParams();
  const initialMode =
    searchParams.get("tab")?.toLowerCase() === "debit" ? "DEBIT_NOTE" : "CREDIT_NOTE";
  return <NoteManagementPanel mode={initialMode} allowModeSwitch />;
}

export default function CreditDebitNotesPage() {
  return (
    <Suspense fallback={<NoteManagementPanel mode="CREDIT_NOTE" allowModeSwitch />}>
      <CreditDebitNotesContent />
    </Suspense>
  );
}
