import React, { useCallback, useEffect, useState } from "react";
import {
  ActivityIndicator,
  RefreshControl,
  ScrollView,
  StyleSheet,
  Text,
  TouchableOpacity,
  View,
} from "react-native";
import { useRouter } from "expo-router";
import { mobileApi } from "../../src/services/api";
import { formatMobileCurrency, useMobileBillingMetadata } from "../../src/hooks/useBillingMetadata";

interface MobileDashboardKpis {
  as_of_date: string;
  currency_code: string;
  financial_year_label: string;
  total_billed_this_month: string;
  total_collected_this_month: string;
  total_open_invoice_outstanding: string;
  total_overdue_amount: string;
  pending_payments_count: number;
}

export default function MobileAccountsDashboardScreen() {
  const router = useRouter();
  const { mobilePolicy, settings, isLoading: metaLoading } = useMobileBillingMetadata();
  const [kpis, setKpis] = useState<MobileDashboardKpis | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const loadKpis = useCallback(async () => {
    try {
      setIsLoading(true);
      setErrorMsg(null);
      const data = await mobileApi.get<MobileDashboardKpis>("/api/v1/lab/billing/dashboard/kpis");
      setKpis(data);
    } catch (err: unknown) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to load accounts dashboard");
    } finally {
      setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadKpis();
  }, [loadKpis]);

  const currency = kpis?.currency_code || settings?.currency_code;

  return (
    <ScrollView
      style={styles.container}
      contentContainerStyle={styles.content}
      refreshControl={
        <RefreshControl refreshing={isLoading || metaLoading} onRefresh={() => void loadKpis()} />
      }
    >
      <Text style={styles.title}>Accounts Dashboard</Text>
      {kpis ? (
        <Text style={styles.subtitle}>
          FY {kpis.financial_year_label} • Currency: {currency}
        </Text>
      ) : null}

      {errorMsg ? <Text style={styles.error}>{errorMsg}</Text> : null}

      {isLoading && !kpis ? (
        <ActivityIndicator size="large" color="#0f172a" style={{ marginVertical: 20 }} />
      ) : kpis ? (
        <View style={styles.kpiGrid}>
          <View style={styles.kpiCard}>
            <Text style={styles.kpiLabel}>Billed This Month</Text>
            <Text style={styles.kpiValue}>
              {formatMobileCurrency(kpis.total_billed_this_month, settings, currency)}
            </Text>
          </View>
          <View style={styles.kpiCard}>
            <Text style={styles.kpiLabel}>Collected This Month</Text>
            <Text style={[styles.kpiValue, { color: "#047857" }]}>
              {formatMobileCurrency(kpis.total_collected_this_month, settings, currency)}
            </Text>
          </View>
          <View style={styles.kpiCard}>
            <Text style={styles.kpiLabel}>Open Outstanding</Text>
            <Text style={[styles.kpiValue, { color: "#1d4ed8" }]}>
              {formatMobileCurrency(kpis.total_open_invoice_outstanding, settings, currency)}
            </Text>
          </View>
          <View style={styles.kpiCard}>
            <Text style={styles.kpiLabel}>Overdue ({kpis.pending_payments_count} Pending)</Text>
            <Text style={[styles.kpiValue, { color: "#b91c1c" }]}>
              {formatMobileCurrency(kpis.total_overdue_amount, settings, currency)}
            </Text>
          </View>
        </View>
      ) : null}

      {mobilePolicy?.web_only_handoff_message ? (
        <View style={styles.policyBanner}>
          <Text style={styles.policyTitle}>Web-Only Security Policy</Text>
          <Text style={styles.policyText}>{mobilePolicy.web_only_handoff_message}</Text>
        </View>
      ) : null}

      <View style={styles.navStack}>
        {[
          { route: "/billing/invoices", label: "Invoice List" },
          { route: "/billing/payments/new", label: "Record Payment Entry" },
          { route: "/billing/outstanding", label: "Customer Outstanding & Ageing" },
          { route: "/billing/notifications", label: "Payment & Billing Notifications" },
        ].map((item) => (
          <TouchableOpacity
            key={item.route}
            style={styles.navButton}
            onPress={() => router.push(item.route as never)}
            activeOpacity={0.8}
          >
            <Text style={styles.navButtonText}>{item.label}</Text>
          </TouchableOpacity>
        ))}
      </View>
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: "#f8fafc" },
  content: { padding: 16 },
  title: { fontSize: 22, fontWeight: "700", color: "#0f172a" },
  subtitle: { fontSize: 12, color: "#64748b", marginTop: 4, marginBottom: 14 },
  error: { color: "#dc2626", fontSize: 12, marginBottom: 10 },
  kpiGrid: { gap: 10 },
  kpiCard: {
    backgroundColor: "#ffffff",
    borderRadius: 12,
    padding: 14,
    borderWidth: 1,
    borderColor: "#e2e8f0",
  },
  kpiLabel: { fontSize: 11, fontWeight: "700", color: "#64748b", textTransform: "uppercase" },
  kpiValue: { fontSize: 20, fontWeight: "700", color: "#0f172a", marginTop: 4 },
  policyBanner: {
    marginTop: 14,
    backgroundColor: "#fffbeb",
    borderColor: "#fde68a",
    borderWidth: 1,
    borderRadius: 12,
    padding: 12,
  },
  policyTitle: { fontSize: 12, fontWeight: "700", color: "#92400e" },
  policyText: { fontSize: 11, color: "#78350f", marginTop: 4 },
  navStack: { marginTop: 16, gap: 10 },
  navButton: {
    backgroundColor: "#0f172a",
    borderRadius: 10,
    paddingVertical: 13,
    paddingHorizontal: 14,
  },
  navButtonText: { color: "#ffffff", fontSize: 13, fontWeight: "700" },
});
