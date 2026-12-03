import React, { useEffect, useState } from "react";
import {
  ActivityIndicator,
  ScrollView,
  StyleSheet,
  Text,
  TouchableOpacity,
  View,
} from "react-native";
import { mobileApi } from "../../src/services/api";
import { formatMobileCurrency, useMobileBillingMetadata } from "../../src/hooks/useBillingMetadata";

interface CustomerRow {
  id: string;
  customer_code: string;
  name: string;
}

interface AgeingResponse {
  customer_name: string;
  currency_code: string;
  total_outstanding_invoices: string;
  total_overdue: string;
  buckets: Array<{ bucket_code: string; label: string; invoice_count: number; amount: string }>;
  overdue_invoices: Array<{
    invoice_number: string;
    days_overdue: number;
    outstanding_amount: string;
  }>;
}

export default function MobileCustomerOutstandingScreen() {
  const { settings } = useMobileBillingMetadata();
  const [customers, setCustomers] = useState<CustomerRow[]>([]);
  const [selectedId, setSelectedId] = useState("");
  const [ageing, setAgeing] = useState<AgeingResponse | null>(null);
  const [isLoading, setIsLoading] = useState(false);

  useEffect(() => {
    (async () => {
      try {
        const res = await mobileApi.get<{ items?: CustomerRow[] }>("/api/v1/lab/customers", {
          params: { limit: 100 },
        });
        setCustomers(res?.items || []);
      } catch {
        // Offline / unauthenticated
      }
    })();
  }, []);

  useEffect(() => {
    if (!selectedId) return;
    let active = true;
    (async () => {
      try {
        setIsLoading(true);
        const res = await mobileApi.get<AgeingResponse>(
          `/api/v1/lab/billing/ledger/customers/${selectedId}/ageing`
        );
        if (active) setAgeing(res);
      } finally {
        if (active) setIsLoading(false);
      }
    })();
    return () => {
      active = false;
    };
  }, [selectedId]);

  return (
    <ScrollView style={styles.container} contentContainerStyle={styles.content}>
      <Text style={styles.title}>Customer Outstanding &amp; Ageing</Text>
      <View style={styles.chipWrap}>
        {customers.map((c) => (
          <TouchableOpacity
            key={c.id}
            style={[styles.chip, selectedId === c.id ? styles.chipActive : null]}
            onPress={() => setSelectedId(c.id)}
          >
            <Text style={[styles.chipText, selectedId === c.id ? styles.chipTextActive : null]}>
              {c.customer_code} • {c.name}
            </Text>
          </TouchableOpacity>
        ))}
      </View>

      {isLoading ? (
        <ActivityIndicator size="large" color="#0f172a" style={{ marginTop: 20 }} />
      ) : null}

      {ageing ? (
        <View style={styles.summary}>
          <View style={styles.card}>
            <Text style={styles.label}>Total Outstanding</Text>
            <Text style={styles.value}>
              {formatMobileCurrency(
                ageing.total_outstanding_invoices,
                settings,
                ageing.currency_code
              )}
            </Text>
            <Text style={[styles.overdueText]}>
              Overdue: {formatMobileCurrency(ageing.total_overdue, settings, ageing.currency_code)}
            </Text>
          </View>

          {ageing.buckets.map((b) => (
            <View key={b.bucket_code} style={styles.bucketRow}>
              <Text style={styles.bucketLabel}>
                {b.label} ({b.invoice_count})
              </Text>
              <Text style={styles.bucketAmt}>
                {formatMobileCurrency(b.amount, settings, ageing.currency_code)}
              </Text>
            </View>
          ))}
        </View>
      ) : null}
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: "#f8fafc" },
  content: { padding: 16, gap: 12 },
  title: { fontSize: 20, fontWeight: "700", color: "#0f172a" },
  chipWrap: { flexDirection: "row", flexWrap: "wrap", gap: 8 },
  chip: {
    backgroundColor: "#ffffff",
    borderWidth: 1,
    borderColor: "#cbd5e1",
    borderRadius: 16,
    paddingHorizontal: 10,
    paddingVertical: 6,
  },
  chipActive: { backgroundColor: "#0f172a", borderColor: "#0f172a" },
  chipText: { fontSize: 11, fontWeight: "600", color: "#334155" },
  chipTextActive: { color: "#ffffff" },
  summary: { gap: 8 },
  card: {
    backgroundColor: "#ffffff",
    borderRadius: 12,
    padding: 14,
    borderWidth: 1,
    borderColor: "#e2e8f0",
  },
  label: { fontSize: 11, fontWeight: "700", color: "#64748b", textTransform: "uppercase" },
  value: { fontSize: 22, fontWeight: "700", color: "#0f172a", marginTop: 4 },
  overdueText: { fontSize: 12, fontWeight: "700", color: "#b91c1c", marginTop: 4 },
  bucketRow: {
    flexDirection: "row",
    justifyContent: "space-between",
    backgroundColor: "#ffffff",
    borderRadius: 10,
    padding: 12,
    borderWidth: 1,
    borderColor: "#e2e8f0",
  },
  bucketLabel: { fontSize: 12, fontWeight: "600", color: "#334155" },
  bucketAmt: { fontSize: 12, fontWeight: "700", color: "#0f172a" },
});
