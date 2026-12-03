import React, { useEffect, useState } from "react";
import {
  ActivityIndicator,
  ScrollView,
  StyleSheet,
  Text,
  TouchableOpacity,
  View,
} from "react-native";
import { useLocalSearchParams, useRouter } from "expo-router";
import { mobileApi } from "../../../src/services/api";
import {
  formatMobileCurrency,
  useMobileBillingMetadata,
} from "../../../src/hooks/useBillingMetadata";

interface MobileInvoiceDetail {
  id: string;
  invoice_number?: string | null;
  draft_reference: string;
  invoice_date: string;
  due_date: string;
  customer_id: string;
  currency_code: string;
  subtotal_amount: string;
  cgst_amount: string;
  sgst_amount: string;
  igst_amount: string;
  total_amount: string;
  paid_amount: string;
  outstanding_amount: string;
  status: string;
  is_locked: boolean;
  items: Array<{ id: string; description: string; quantity: string; line_total: string }>;
}

export default function MobileInvoiceDetailsScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const router = useRouter();
  const { mobilePolicy, settings, getStateLabel, isWebOnlyAction } = useMobileBillingMetadata();
  const [inv, setInv] = useState<MobileInvoiceDetail | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  useEffect(() => {
    if (!id) return;
    let active = true;
    (async () => {
      try {
        setIsLoading(true);
        const res = await mobileApi.get<MobileInvoiceDetail>(`/api/v1/lab/billing/invoices/${id}`);
        if (active) setInv(res);
      } catch (err: unknown) {
        if (active) setErrorMsg(err instanceof Error ? err.message : "Failed to load invoice");
      } finally {
        if (active) setIsLoading(false);
      }
    })();
    return () => {
      active = false;
    };
  }, [id]);

  if (isLoading) {
    return <ActivityIndicator size="large" color="#0f172a" style={{ marginTop: 40 }} />;
  }

  if (errorMsg || !inv) {
    return (
      <View style={styles.container}>
        <Text style={styles.error}>{errorMsg || "Invoice not found."}</Text>
      </View>
    );
  }

  const issueBlockedOnMobile = isWebOnlyAction("ISSUE_TAX_INVOICE");

  return (
    <ScrollView style={styles.container} contentContainerStyle={styles.content}>
      <View style={styles.card}>
        <Text style={styles.title}>{inv.invoice_number || inv.draft_reference}</Text>
        <Text style={styles.status}>Status: {getStateLabel("TAX_INVOICE", inv.status)}</Text>
        <Text style={styles.meta}>
          Date: {inv.invoice_date} • Due: {inv.due_date}
        </Text>
      </View>

      <View style={styles.card}>
        <Text style={styles.sectionHeader}>GST &amp; Settlement Breakdown</Text>
        <Text style={styles.lineText}>
          Subtotal: {formatMobileCurrency(inv.subtotal_amount, settings, inv.currency_code)}
        </Text>
        <Text style={styles.lineText}>
          CGST / SGST / IGST: {formatMobileCurrency(inv.cgst_amount, settings, inv.currency_code)} /{" "}
          {formatMobileCurrency(inv.sgst_amount, settings, inv.currency_code)} /{" "}
          {formatMobileCurrency(inv.igst_amount, settings, inv.currency_code)}
        </Text>
        <Text style={styles.boldText}>
          Total: {formatMobileCurrency(inv.total_amount, settings, inv.currency_code)}
        </Text>
        <Text style={[styles.boldText, { color: "#b91c1c" }]}>
          Outstanding: {formatMobileCurrency(inv.outstanding_amount, settings, inv.currency_code)}
        </Text>
      </View>

      <View style={styles.card}>
        <Text style={styles.sectionHeader}>Line Items ({inv.items.length})</Text>
        {inv.items.map((it) => (
          <View key={it.id} style={styles.itemRow}>
            <Text style={styles.itemTitle}>
              {it.description} (x{it.quantity})
            </Text>
            <Text style={styles.itemAmt}>
              {formatMobileCurrency(it.line_total, settings, inv.currency_code)}
            </Text>
          </View>
        ))}
      </View>

      {inv.is_locked &&
      Number(inv.outstanding_amount) > 0 &&
      mobilePolicy?.allow_mobile_payment_entry ? (
        <TouchableOpacity
          style={styles.payButton}
          onPress={() =>
            router.push(
              `/billing/payments/new?customerId=${inv.customer_id}&invoiceId=${inv.id}` as never
            )
          }
        >
          <Text style={styles.payButtonText}>Record Payment</Text>
        </TouchableOpacity>
      ) : null}

      {issueBlockedOnMobile ? (
        <View style={styles.restrictedBox}>
          <Text style={styles.restrictedTitle}>Restricted to Web Application</Text>
          <Text style={styles.restrictedText}>
            {mobilePolicy?.web_only_handoff_message ||
              "Invoice issuance and cancellation require the Web Portal."}
          </Text>
        </View>
      ) : null}
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: "#f8fafc" },
  content: { padding: 16, gap: 12 },
  card: {
    backgroundColor: "#ffffff",
    borderRadius: 12,
    padding: 14,
    borderWidth: 1,
    borderColor: "#e2e8f0",
  },
  title: { fontSize: 18, fontWeight: "700", color: "#0f172a" },
  status: { fontSize: 12, fontWeight: "700", color: "#1d4ed8", marginTop: 4 },
  meta: { fontSize: 11, color: "#64748b", marginTop: 4 },
  sectionHeader: { fontSize: 13, fontWeight: "700", color: "#0f172a", marginBottom: 6 },
  lineText: { fontSize: 12, color: "#334155", marginVertical: 2 },
  boldText: { fontSize: 13, fontWeight: "700", color: "#0f172a", marginTop: 4 },
  itemRow: {
    flexDirection: "row",
    justifyContent: "space-between",
    paddingVertical: 6,
    borderTopWidth: 1,
    borderTopColor: "#f1f5f9",
  },
  itemTitle: { fontSize: 12, color: "#334155", flex: 1, paddingRight: 8 },
  itemAmt: { fontSize: 12, fontWeight: "700", color: "#0f172a" },
  payButton: {
    backgroundColor: "#0f172a",
    borderRadius: 10,
    paddingVertical: 13,
    alignItems: "center",
  },
  payButtonText: { color: "#ffffff", fontSize: 13, fontWeight: "700" },
  restrictedBox: {
    backgroundColor: "#fffbeb",
    borderWidth: 1,
    borderColor: "#fde68a",
    borderRadius: 12,
    padding: 12,
  },
  restrictedTitle: { fontSize: 12, fontWeight: "700", color: "#92400e" },
  restrictedText: { fontSize: 11, color: "#78350f", marginTop: 4 },
  error: { color: "#dc2626", padding: 16, fontSize: 13 },
});
