import React, { useEffect, useState } from "react";
import { View, Text, StyleSheet, TouchableOpacity, ScrollView, Alert } from "react-native";
import { useNetworkStatus } from "../../src/hooks/use-network-status";
import { offlineStore, type OfflineMutation } from "../../src/offline/storage";
import { syncService, type SyncResult } from "../../src/offline/sync-service";

export default function MobileSyncStatusScreen() {
  const network = useNetworkStatus();

  const [queue, setQueue] = useState<OfflineMutation[]>([]);
  const [isSyncing, setIsSyncing] = useState(false);
  const [syncResult, setSyncResult] = useState<SyncResult | null>(null);

  const loadQueue = async () => {
    const q = await offlineStore.getQueuedMutations();
    setQueue(q);
  };

  useEffect(() => {
    loadQueue();
  }, []);

  const handleSyncNow = async () => {
    if (!network.isConnected) {
      Alert.alert("Offline", "Cannot synchronize while device is offline.");
      return;
    }

    try {
      setIsSyncing(true);
      const res = await syncService.syncQueue();
      setSyncResult(res);
      await loadQueue();
      Alert.alert(
        "Sync Complete",
        `Synchronized ${res.syncedCount} mutation(s). Failed: ${res.failedCount}. Conflicts: ${res.conflicts.length}`
      );
    } catch (err: unknown) {
      Alert.alert("Sync Error", err instanceof Error ? err.message : "Synchronization failed");
    } finally {
      setIsSyncing(false);
    }
  };

  return (
    <ScrollView style={styles.container} contentContainerStyle={styles.contentContainer}>
      {/* Network Connectivity Card */}
      <View style={styles.card}>
        <View style={styles.rowBetween}>
          <Text style={styles.title}>Offline Storage & Sync</Text>
          <View
            style={[styles.badge, network.isConnected ? styles.badgeOnline : styles.badgeOffline]}
          >
            <Text
              style={[
                styles.badgeText,
                network.isConnected ? { color: "#059669" } : { color: "#d97706" },
              ]}
            >
              {network.isConnected ? "Online" : "Offline"}
            </Text>
          </View>
        </View>

        <Text style={styles.subtext}>
          Pending Mutations in SQLite / Storage Queue: {queue.length}
        </Text>

        <TouchableOpacity
          style={[styles.btn, styles.btnSync]}
          onPress={handleSyncNow}
          disabled={isSyncing || queue.length === 0}
        >
          <Text style={styles.btnText}>
            {isSyncing ? "Synchronizing..." : "⟳ Synchronize Queue Now"}
          </Text>
        </TouchableOpacity>
      </View>

      {/* Conflicts Banner if detected */}
      {syncResult && syncResult.conflicts.length > 0 && (
        <View style={[styles.card, { borderColor: "#ef4444", backgroundColor: "#fef2f2" }]}>
          <Text style={[styles.title, { color: "#dc2626" }]}>Concurrency Conflicts Detected</Text>
          <Text style={styles.subtext}>
            {syncResult.conflicts.length} mutation(s) encountered HTTP 409 newer server version
            conflicts.
          </Text>
          {syncResult.conflicts.map((c) => (
            <View key={c.mutationId} style={styles.conflictItem}>
              <Text style={styles.conflictText}>Mutation: {c.mutationId.slice(0, 8)}</Text>
              <Text style={styles.conflictMsg}>{c.serverMessage}</Text>
            </View>
          ))}
        </View>
      )}

      {/* Queued Mutations List */}
      <View style={styles.sectionHeader}>
        <Text style={styles.sectionTitle}>Queued Offline Actions ({queue.length})</Text>
      </View>

      {queue.map((m) => (
        <View key={m.client_mutation_id} style={styles.card}>
          <View style={styles.rowBetween}>
            <Text style={styles.itemTitle}>
              {m.method} {m.endpoint}
            </Text>
            <Text style={styles.retryBadge}>Retry: {m.retry_count}</Text>
          </View>
          <Text style={styles.subtext}>Datasheet: {m.datasheet_id}</Text>
          <Text style={styles.subtext}>
            Queued At: {new Date(m.created_at).toLocaleTimeString()}
          </Text>
          {m.last_error && <Text style={styles.errorText}>Error: {m.last_error}</Text>}
        </View>
      ))}
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: "#f8fafc" },
  contentContainer: { padding: 16 },
  card: {
    backgroundColor: "#ffffff",
    padding: 16,
    borderRadius: 12,
    borderWidth: 1,
    borderColor: "#e2e8f0",
    marginBottom: 12,
  },
  rowBetween: { flexDirection: "row", justifyContent: "space-between", alignItems: "center" },
  title: { fontSize: 16, fontWeight: "bold", color: "#0f172a" },
  itemTitle: { fontSize: 13, fontWeight: "bold", color: "#0f172a" },
  subtext: { fontSize: 11, color: "#64748b", marginTop: 2 },
  sectionHeader: { marginBottom: 8 },
  sectionTitle: { fontSize: 13, fontWeight: "bold", color: "#334155" },
  badge: { paddingHorizontal: 8, paddingVertical: 2, borderRadius: 12 },
  badgeOnline: { backgroundColor: "#ecfdf5" },
  badgeOffline: { backgroundColor: "#fef3c7" },
  badgeText: { fontSize: 11, fontWeight: "bold" },
  retryBadge: { fontSize: 10, fontWeight: "bold", color: "#64748b" },
  btn: { paddingVertical: 10, borderRadius: 8, alignItems: "center", marginTop: 10 },
  btnSync: { backgroundColor: "#003eed" },
  btnText: { color: "#ffffff", fontWeight: "bold", fontSize: 12 },
  conflictItem: { marginTop: 6, borderTopWidth: 1, borderTopColor: "#fecaca", paddingTop: 4 },
  conflictText: { fontSize: 11, fontWeight: "bold", color: "#991b1b" },
  conflictMsg: { fontSize: 10, color: "#b91c1c" },
  errorText: { fontSize: 10, color: "#ef4444", marginTop: 2 },
});
