import React, { useCallback, useEffect, useState } from "react";
import {
  ActivityIndicator,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  TouchableOpacity,
  View,
} from "react-native";
import { useRouter } from "expo-router";
import { mobileApi } from "../../../src/services/api";
import {
  formatMobileCurrency,
  useMobileBillingMetadata,
} from "../../../src/hooks/useBillingMetadata";

interface MobileInvoiceRow {
  id: string;
  invoice_number?: string | null;
  draft_reference: string;
  invoice_date: string;
  due_date: string;
  currency_code: string;
  total_amount: string;
  outstanding_amount: string;
  status: string;
}

export default function MobileInvoiceListScreen() {
  const router = useRouter();
  const { settings, getStateLabel } = useMobileBillingMetadata();
  const [invoices, setInvoices] = useState<MobileInvoiceRow[]>([]);
  const [search, setSearch] = useState("");
  const [isLoading, setIsLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const loadInvoices = useCallback(async () => {
    try {
      setIsLoading(true);
      setErrorMsg(null);
      const data = await mobileApi.get<MobileInvoiceRow[]>("/api/v1/lab/billing/invoices", {
        params: search.trim() ? { search: search.trim() } : undefined,
      });
      setInvoices(Array.isArray(data) ? data : []);
    } catch (err: unknown) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to load invoices");
    } finally {
      setIsLoading(false);
    }
  }, [search]);

  useEffect(() => {
    void loadInvoices();
  }, [loadInvoices]);

  return (
    <ScrollView style={styles.container} contentContainerStyle={styles.content}>
      <Text style={styles.title}>Tax Invoices</Text>
      <TextInput
        style={styles.searchInput}
        value={search}
        onChangeText={setSearch}
        placeholder="Search invoice # or customer reference..."
      />

      {errorMsg ? <Text style={styles.error}>{errorMsg}</Text> : null}

      {isLoading ? (
        <ActivityIndicator size="large" color="#0f172a" style={{ marginVertical: 20 }} />
      ) : (
        <View style={styles.list}>
          {invoices.map((inv) => (
            <TouchableOpacity
              key={inv.id}
              style={styles.card}
              onPress={() => router.push(`/billing/invoices/${inv.id}` as never)}
              activeOpacity={0.8}
            >
              <View style={styles.rowBetween}>
                <Text style={styles.docNumber}>{inv.invoice_number || inv.draft_reference}</Text>
                <Text style={styles.status}>{getStateLabel("TAX_INVOICE", inv.status)}</Text>
              </View>
              <Text style={styles.meta}>
                Date: {inv.invoice_date} • Due: {inv.due_date}
              </Text>
              <View style={styles.rowBetween}>
                <Text style={styles.total}>
                  Total: {formatMobileCurrency(inv.total_amount, settings, inv.currency_code)}
                </Text>
                <Text style={styles.outstanding}>
                  Bal: {formatMobileCurrency(inv.outstanding_amount, settings, inv.currency_code)}
                </Text>
              </View>
            </TouchableOpacity>
          ))}
          {invoices.length === 0 ? (
            <Text style={styles.empty}>No invoices found matching query.</Text>
          ) : null}
        </View>
      )}
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: "#f8fafc" },
  content: { padding: 16 },
  title: { fontSize: 20, fontWeight: "700", color: "#0f172a", marginBottom: 10 },
  searchInput: {
    backgroundColor: "#ffffff",
    borderWidth: 1,
    borderColor: "#cbd5e1",
    borderRadius: 10,
    paddingHorizontal: 12,
    paddingVertical: 10,
    fontSize: 13,
    marginBottom: 12,
  },
  error: { color: "#dc2626", fontSize: 12, marginBottom: 8 },
  list: { gap: 10 },
  card: {
    backgroundColor: "#ffffff",
    borderRadius: 12,
    padding: 14,
    borderWidth: 1,
    borderColor: "#e2e8f0",
  },
  rowBetween: { flexDirection: "row", justifyContent: "space-between", alignItems: "center" },
  docNumber: { fontSize: 14, fontWeight: "700", color: "#0f172a" },
  status: { fontSize: 11, fontWeight: "700", color: "#1d4ed8" },
  meta: { fontSize: 11, color: "#64748b", marginVertical: 6 },
  total: { fontSize: 12, fontWeight: "600", color: "#334155" },
  outstanding: { fontSize: 12, fontWeight: "700", color: "#b91c1c" },
  empty: { textAlign: "center", fontSize: 12, color: "#94a3b8", paddingVertical: 20 },
});
