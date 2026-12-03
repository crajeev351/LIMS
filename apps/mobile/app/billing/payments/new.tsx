import React, { useEffect, useState } from "react";
import {
  ActivityIndicator,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  TouchableOpacity,
  View,
} from "react-native";
import { useLocalSearchParams, useRouter } from "expo-router";
import { mobileApi } from "../../../src/services/api";
import {
  generateIdempotencyKey,
  useMobileBillingMetadata,
} from "../../../src/hooks/useBillingMetadata";
import { useNetworkStatus } from "../../../src/hooks/use-network-status";

interface CustomerRow {
  id: string;
  customer_code: string;
  name: string;
  billing_name?: string | null;
}

interface PaymentSubmitResult {
  id: string;
  status: string;
  receipt?: { id: string; receipt_number: string } | null;
}

export default function MobilePaymentEntryScreen() {
  const { customerId: initCustId, invoiceId: initInvId } = useLocalSearchParams<{
    customerId?: string;
    invoiceId?: string;
  }>();
  const router = useRouter();
  const network = useNetworkStatus();
  const { metadata, mobilePolicy } = useMobileBillingMetadata();

  const [customers, setCustomers] = useState<CustomerRow[]>([]);
  const [customerId, setCustomerId] = useState(initCustId || "");
  const [invoiceId] = useState(initInvId || "");
  const [amount, setAmount] = useState("");
  const [methodCode, setMethodCode] = useState("");
  const [paymentRef, setPaymentRef] = useState("");
  const [bankName, setBankName] = useState("");
  const [chequeNo, setChequeNo] = useState("");
  const [chequeDate, setChequeDate] = useState("");
  const [idempotencyKey, setIdempotencyKey] = useState(() => generateIdempotencyKey("pay"));
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    (async () => {
      try {
        const res = await mobileApi.get<{ items?: CustomerRow[] }>("/api/v1/lab/customers", {
          params: { limit: 100 },
        });
        if (active) setCustomers(res?.items || []);
      } catch {
        // Handled when offline
      }
    })();
    return () => {
      active = false;
    };
  }, []);

  const methods = metadata?.payment_methods || [];
  const activeMethod = methods.find((m) => m.code === methodCode) || methods[0];
  const effMethodCode = activeMethod?.code || "";

  if (mobilePolicy && !mobilePolicy.allow_mobile_payment_entry) {
    return (
      <View style={styles.container}>
        <View style={styles.blockedCard}>
          <Text style={styles.blockedTitle}>Mobile Payment Entry Disabled</Text>
          <Text style={styles.blockedText}>{mobilePolicy.web_only_handoff_message}</Text>
        </View>
      </View>
    );
  }

  const handleSubmit = async () => {
    if (!customerId || !amount || !effMethodCode) {
      setErrorMsg("Customer, payment method, and amount are required.");
      return;
    }
    if (!network.isConnected) {
      setErrorMsg(
        `Device offline. Retaining idempotency key ${idempotencyKey} until connection resumes.`
      );
      return;
    }
    try {
      setIsSubmitting(true);
      setErrorMsg(null);
      setStatusMsg(null);
      const res = await mobileApi.post<PaymentSubmitResult>("/api/v1/lab/billing/payments", {
        customer_id: customerId,
        primary_invoice_id: invoiceId || undefined,
        amount: amount.trim(),
        payment_method_code: effMethodCode,
        payment_reference: paymentRef.trim() || undefined,
        bank_details_json: activeMethod?.requires_bank_details
          ? { bank_name: bankName.trim() }
          : undefined,
        cheque_number: activeMethod?.requires_cheque_details ? chequeNo.trim() : undefined,
        cheque_date:
          activeMethod?.requires_cheque_details && chequeDate.trim()
            ? chequeDate.trim()
            : undefined,
        auto_allocate_fifo: Boolean(!invoiceId),
        allocations: invoiceId ? [{ invoice_id: invoiceId, allocated_amount: amount.trim() }] : [],
        idempotency_key: idempotencyKey,
      });
      setStatusMsg(`Payment saved (${res.status}). Key: ${idempotencyKey}`);
      setIdempotencyKey(generateIdempotencyKey("pay"));
      if (res.receipt) {
        router.push(`/billing/payments/receipt/${res.id}` as never);
      }
    } catch (err: unknown) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to submit payment");
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <ScrollView style={styles.container} contentContainerStyle={styles.content}>
      <Text style={styles.title}>Record Payment Entry</Text>
      <Text style={styles.idemBadge}>Idempotency Key: {idempotencyKey}</Text>

      <Text style={styles.label}>Customer</Text>
      <View style={styles.chipWrap}>
        {customers.map((c) => (
          <TouchableOpacity
            key={c.id}
            style={[styles.chip, customerId === c.id ? styles.chipActive : null]}
            onPress={() => setCustomerId(c.id)}
          >
            <Text style={[styles.chipText, customerId === c.id ? styles.chipTextActive : null]}>
              {c.customer_code} • {c.billing_name || c.name}
            </Text>
          </TouchableOpacity>
        ))}
      </View>

      <Text style={styles.label}>Payment Method</Text>
      <View style={styles.chipWrap}>
        {methods.map((m) => (
          <TouchableOpacity
            key={m.code}
            style={[styles.chip, effMethodCode === m.code ? styles.chipActive : null]}
            onPress={() => setMethodCode(m.code)}
          >
            <Text
              style={[styles.chipText, effMethodCode === m.code ? styles.chipTextActive : null]}
            >
              {m.display_name}
            </Text>
          </TouchableOpacity>
        ))}
      </View>

      <Text style={styles.label}>Amount *</Text>
      <TextInput
        style={styles.input}
        keyboardType="decimal-pad"
        value={amount}
        onChangeText={setAmount}
        placeholder="0.00"
      />

      {activeMethod?.requires_reference ?? true ? (
        <>
          <Text style={styles.label}>Reference / UTR</Text>
          <TextInput
            style={styles.input}
            value={paymentRef}
            onChangeText={setPaymentRef}
            placeholder="Transaction reference"
          />
        </>
      ) : null}

      {activeMethod?.requires_bank_details ? (
        <>
          <Text style={styles.label}>Bank Name *</Text>
          <TextInput
            style={styles.input}
            value={bankName}
            onChangeText={setBankName}
            placeholder="Bank name"
          />
        </>
      ) : null}

      {activeMethod?.requires_cheque_details ? (
        <>
          <Text style={styles.label}>Cheque Number *</Text>
          <TextInput style={styles.input} value={chequeNo} onChangeText={setChequeNo} />
          <Text style={styles.label}>Cheque Date *</Text>
          <TextInput
            style={styles.input}
            value={chequeDate}
            onChangeText={setChequeDate}
            placeholder="YYYY-MM-DD"
          />
        </>
      ) : null}

      {errorMsg ? <Text style={styles.error}>{errorMsg}</Text> : null}
      {statusMsg ? <Text style={styles.success}>{statusMsg}</Text> : null}

      <TouchableOpacity
        style={styles.submitButton}
        onPress={() => void handleSubmit()}
        disabled={isSubmitting}
      >
        {isSubmitting ? (
          <ActivityIndicator color="#ffffff" />
        ) : (
          <Text style={styles.submitText}>Submit Payment</Text>
        )}
      </TouchableOpacity>
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: "#f8fafc" },
  content: { padding: 16 },
  title: { fontSize: 20, fontWeight: "700", color: "#0f172a" },
  idemBadge: { fontSize: 11, color: "#475569", marginTop: 4, marginBottom: 10 },
  label: { fontSize: 12, fontWeight: "700", color: "#334155", marginTop: 12, marginBottom: 4 },
  input: {
    backgroundColor: "#ffffff",
    borderWidth: 1,
    borderColor: "#cbd5e1",
    borderRadius: 10,
    paddingHorizontal: 12,
    paddingVertical: 10,
    fontSize: 14,
  },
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
  error: { color: "#dc2626", fontSize: 12, marginTop: 10, fontWeight: "600" },
  success: { color: "#047857", fontSize: 12, marginTop: 10, fontWeight: "600" },
  submitButton: {
    backgroundColor: "#0f172a",
    borderRadius: 10,
    paddingVertical: 14,
    alignItems: "center",
    marginTop: 18,
  },
  submitText: { color: "#ffffff", fontSize: 14, fontWeight: "700" },
  blockedCard: {
    margin: 16,
    backgroundColor: "#fffbeb",
    borderColor: "#fde68a",
    borderWidth: 1,
    borderRadius: 12,
    padding: 16,
  },
  blockedTitle: { fontSize: 15, fontWeight: "700", color: "#92400e" },
  blockedText: { fontSize: 12, color: "#78350f", marginTop: 6 },
});
