import React, { useCallback, useEffect, useState } from "react";
import {
  ActivityIndicator,
  RefreshControl,
  ScrollView,
  StyleSheet,
  Text,
  View,
} from "react-native";
import { mobileApi } from "../../src/services/api";

interface BillingNotificationItem {
  id: string;
  event_code: string;
  severity: string;
  title: string;
  message: string;
  created_at: string;
  is_read: boolean;
}

export default function MobilePaymentNotificationsScreen() {
  const [items, setItems] = useState<BillingNotificationItem[]>([]);
  const [unreadCount, setUnreadCount] = useState(0);
  const [isLoading, setIsLoading] = useState(true);

  const loadNotifications = useCallback(async () => {
    try {
      setIsLoading(true);
      const res = await mobileApi.get<{ items?: BillingNotificationItem[]; unread_count?: number }>(
        "/api/v1/lab/billing/automations/notifications"
      );
      setItems(res?.items || []);
      setUnreadCount(res?.unread_count || 0);
    } catch {
      setItems([]);
    } finally {
      setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadNotifications();
  }, [loadNotifications]);

  return (
    <ScrollView
      style={styles.container}
      contentContainerStyle={styles.content}
      refreshControl={
        <RefreshControl refreshing={isLoading} onRefresh={() => void loadNotifications()} />
      }
    >
      <Text style={styles.title}>Billing &amp; Payment Alerts ({unreadCount} Unread)</Text>
      {isLoading && items.length === 0 ? (
        <ActivityIndicator size="large" color="#0f172a" style={{ marginTop: 24 }} />
      ) : (
        items.map((n) => (
          <View key={n.id} style={styles.card}>
            <View style={styles.row}>
              <Text style={styles.severity}>{n.severity}</Text>
              <Text style={styles.event}>{n.event_code}</Text>
            </View>
            <Text style={styles.notifTitle}>{n.title}</Text>
            <Text style={styles.notifBody}>{n.message}</Text>
          </View>
        ))
      )}
      {!isLoading && items.length === 0 ? (
        <Text style={styles.empty}>No payment or billing alerts at this time.</Text>
      ) : null}
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: "#f8fafc" },
  content: { padding: 16, gap: 10 },
  title: { fontSize: 20, fontWeight: "700", color: "#0f172a", marginBottom: 4 },
  card: {
    backgroundColor: "#ffffff",
    borderRadius: 12,
    padding: 14,
    borderWidth: 1,
    borderColor: "#e2e8f0",
  },
  row: { flexDirection: "row", justifyContent: "space-between", marginBottom: 4 },
  severity: { fontSize: 10, fontWeight: "700", color: "#b91c1c" },
  event: { fontSize: 10, fontWeight: "600", color: "#64748b" },
  notifTitle: { fontSize: 14, fontWeight: "700", color: "#0f172a" },
  notifBody: { fontSize: 12, color: "#475569", marginTop: 4 },
  empty: { textAlign: "center", fontSize: 12, color: "#94a3b8", paddingVertical: 20 },
});
