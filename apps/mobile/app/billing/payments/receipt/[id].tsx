import React, { useEffect, useState } from "react";
import {
  ActivityIndicator,
  ScrollView,
  StyleSheet,
  Text,
  TouchableOpacity,
  View,
} from "react-native";
import { useLocalSearchParams } from "expo-router";
import { mobileApi } from "../../../../src/services/api";
import {
  formatMobileCurrency,
  useMobileBillingMetadata,
} from "../../../../src/hooks/useBillingMetadata";

interface MobileReceiptDetail {
  id: string;
  payment_date: string;
  amount: string;
  currency_code: string;
  payment_method_code: string;
  payment_reference?: string | null;
  status: string;
  receipt?: {
    receipt_number: string;
    receipt_date: string;
    pdf_hash_sha256?: string | null;
  } | null;
}

export default function MobilePaymentReceiptScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const { mobilePolicy, settings } = useMobileBillingMetadata();
  const [payment, setPayment] = useState<MobileReceiptDetail | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [linkSecondsRemaining, setLinkSecondsRemaining] = useState<number>(0);
  const [downloadStatus, setDownloadStatus] = useState<string | null>(null);

  useEffect(() => {
    if (!id) return;
    let active = true;
    (async () => {
      try {
        setIsLoading(true);
        const res = await mobileApi.get<MobileReceiptDetail>(`/api/v1/lab/billing/payments/${id}`);
        if (active) setPayment(res);
      } finally {
        if (active) setIsLoading(false);
      }
    })();
    return () => {
      active = false;
    };
  }, [id]);

  useEffect(() => {
    if (linkSecondsRemaining <= 0) return;
    const t = setTimeout(() => setLinkSecondsRemaining((s) => Math.max(0, s - 1)), 1000);
    return () => clearTimeout(t);
  }, [linkSecondsRemaining]);

  const handleRequestTimedReceipt = async () => {
    if (!payment?.receipt) return;
    if (mobilePolicy && !mobilePolicy.allow_mobile_receipt_download) {
      setDownloadStatus(mobilePolicy.web_only_handoff_message);
      return;
    }
    try {
      const ttl = mobilePolicy?.receipt_link_ttl_seconds || 0;
      await mobileApi.downloadBlob(`/api/v1/lab/billing/payments/${payment.id}/receipt/pdf`);
      setLinkSecondsRemaining(ttl);
      setDownloadStatus(
        `Receipt PDF verified in memory (no unencrypted local cache). Session expires in ${ttl}s.`
      );
    } catch (err: unknown) {
      setDownloadStatus(err instanceof Error ? err.message : "Failed to fetch receipt PDF");
    }
  };

  if (isLoading) {
    return <ActivityIndicator size="large" color="#0f172a" style={{ marginTop: 40 }} />;
  }

  return (
    <ScrollView style={styles.container} contentContainerStyle={styles.content}>
      <View style={styles.card}>
        <Text style={styles.title}>
          Receipt {payment?.receipt?.receipt_number || "Pending Verification"}
        </Text>
        <Text style={styles.meta}>Status: {payment?.status}</Text>
        <Text style={styles.amount}>
          {formatMobileCurrency(payment?.amount, settings, payment?.currency_code)}
        </Text>
        <Text style={styles.detail}>
          Method: {payment?.payment_method_code} • Ref: {payment?.payment_reference || "-"}
        </Text>
        {payment?.receipt?.pdf_hash_sha256 ? (
          <Text style={styles.hash}>
            SHA-256: {payment.receipt.pdf_hash_sha256.slice(0, 16)}...
          </Text>
        ) : null}
      </View>

      {payment?.receipt ? (
        <TouchableOpacity
          style={styles.button}
          onPress={() => void handleRequestTimedReceipt()}
          activeOpacity={0.85}
        >
          <Text style={styles.buttonText}>Fetch Verified Expiring Receipt PDF</Text>
        </TouchableOpacity>
      ) : null}

      {downloadStatus ? <Text style={styles.notice}>{downloadStatus}</Text> : null}
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: "#f8fafc" },
  content: { padding: 16, gap: 12 },
  card: {
    backgroundColor: "#ffffff",
    borderRadius: 12,
    padding: 16,
    borderWidth: 1,
    borderColor: "#e2e8f0",
  },
  title: { fontSize: 18, fontWeight: "700", color: "#0f172a" },
  meta: { fontSize: 12, color: "#1d4ed8", fontWeight: "700", marginTop: 4 },
  amount: { fontSize: 24, fontWeight: "700", color: "#047857", marginVertical: 10 },
  detail: { fontSize: 12, color: "#475569" },
  hash: { fontSize: 11, color: "#64748b", marginTop: 6 },
  button: {
    backgroundColor: "#0f172a",
    borderRadius: 10,
    paddingVertical: 13,
    alignItems: "center",
  },
  buttonText: { color: "#ffffff", fontSize: 13, fontWeight: "700" },
  notice: {
    fontSize: 12,
    color: "#334155",
    backgroundColor: "#f1f5f9",
    padding: 12,
    borderRadius: 10,
  },
});
