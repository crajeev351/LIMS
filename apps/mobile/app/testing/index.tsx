import React, { useEffect, useState } from "react";
import { View, Text, StyleSheet, TouchableOpacity, ScrollView, RefreshControl } from "react-native";
import { useRouter } from "expo-router";
import { mobileApi } from "../../src/services/api";
import { useNetworkStatus } from "../../src/hooks/use-network-status";
import { useMobileTestingMetadata } from "../../src/hooks/useTestingMetadata";
import { offlineStore } from "../../src/offline/storage";

interface ExecutionSummary {
  id: string;
  test_record_id: string;
  job_card_id: string;
  status: string;
  started_at?: string | null;
  total_pause_duration_minutes: number;
}

interface AssignedJobCard {
  id: string;
  job_card_number: string;
  scheduled_date: string;
  status: string;
  section_id: string;
}

interface DashboardData {
  assigned_count: number;
  in_progress_count: number;
  draft_datasheets_count: number;
  submitted_count: number;
  overdue_count: number;
  active_executions: ExecutionSummary[];
  assigned_job_cards: AssignedJobCard[];
}

export default function TestingWorklistScreen() {
  const router = useRouter();
  const network = useNetworkStatus();
  const { getStateMeta } = useMobileTestingMetadata();

  const [dashboard, setDashboard] = useState<DashboardData | null>(null);
  const [queuedMutationsCount, setQueuedMutationsCount] = useState(0);
  const [isRefreshing, setIsRefreshing] = useState(false);

  const loadData = async () => {
    try {
      const queue = await offlineStore.getQueuedMutations();
      setQueuedMutationsCount(queue.length);

      if (network.isConnected) {
        const res = await mobileApi.get<DashboardData>("/api/v1/lab/technician/dashboard");
        setDashboard(res);
      }
    } catch {
      // Offline fallback: retains last dashboard state
    } finally {
      setIsRefreshing(false);
    }
  };

  useEffect(() => {
    loadData();
  }, [network.isConnected]);

  const onRefresh = () => {
    setIsRefreshing(true);
    loadData();
  };

  return (
    <ScrollView
      style={styles.container}
      contentContainerStyle={styles.contentContainer}
      refreshControl={<RefreshControl refreshing={isRefreshing} onRefresh={onRefresh} />}
    >
      {/* Top Offline Sync Banner */}
      <TouchableOpacity
        style={[
          styles.syncBanner,
          queuedMutationsCount > 0 ? styles.syncBannerPending : styles.syncBannerClean,
        ]}
        onPress={() => router.push("/testing/sync-status")}
      >
        <Text style={styles.syncBannerText}>
          {network.isConnected ? "🟢 ONLINE" : "🟠 OFFLINE MODE"} &bull; {queuedMutationsCount}{" "}
          pending sync mutations
        </Text>
      </TouchableOpacity>

      {/* KPI Summary Cards */}
      <View style={styles.kpiRow}>
        <View style={styles.kpiCard}>
          <Text style={styles.kpiNumber}>{dashboard?.assigned_count ?? 0}</Text>
          <Text style={styles.kpiLabel}>Assigned</Text>
        </View>
        <View style={styles.kpiCard}>
          <Text style={[styles.kpiNumber, { color: "#003EED" }]}>
            {dashboard?.in_progress_count ?? 0}
          </Text>
          <Text style={styles.kpiLabel}>In Progress</Text>
        </View>
        <View style={styles.kpiCard}>
          <Text style={[styles.kpiNumber, { color: "#059669" }]}>
            {dashboard?.draft_datasheets_count ?? 0}
          </Text>
          <Text style={styles.kpiLabel}>Drafts</Text>
        </View>
      </View>

      {/* Assigned Job Cards Section */}
      <View style={styles.sectionHeader}>
        <Text style={styles.sectionTitle}>Assigned Job Cards</Text>
      </View>

      {dashboard?.assigned_job_cards && dashboard.assigned_job_cards.length > 0 ? (
        dashboard.assigned_job_cards.map((card) => {
          const statusMeta = getStateMeta(card.status, "JOB_CARD");
          return (
            <TouchableOpacity
              key={card.id}
              style={styles.cardItem}
              onPress={() => router.push(`/testing/job-cards/${card.id}`)}
            >
              <View style={styles.cardHeader}>
                <Text style={styles.cardTitle}>{card.job_card_number}</Text>
                <View style={[styles.badge, { backgroundColor: `${statusMeta.colorCode}20` }]}>
                  <Text style={[styles.badgeText, { color: statusMeta.colorCode }]}>
                    {statusMeta.displayName}
                  </Text>
                </View>
              </View>
              <Text style={styles.cardSubtext}>
                Scheduled: {new Date(card.scheduled_date).toLocaleDateString()}
              </Text>
            </TouchableOpacity>
          );
        })
      ) : (
        <View style={styles.emptyCard}>
          <Text style={styles.emptyText}>No assigned job cards in queue.</Text>
        </View>
      )}

      {/* Active Runs Section */}
      <View style={[styles.sectionHeader, { marginTop: 24 }]}>
        <Text style={styles.sectionTitle}>Active Test Executions</Text>
      </View>

      {dashboard?.active_executions && dashboard.active_executions.length > 0 ? (
        dashboard.active_executions.map((ex) => {
          const statusMeta = getStateMeta(ex.status, "TEST_EXECUTION");
          return (
            <TouchableOpacity
              key={ex.id}
              style={styles.cardItem}
              onPress={() => router.push(`/testing/executions/${ex.id}`)}
            >
              <View style={styles.cardHeader}>
                <Text style={styles.cardTitle}>Run #{ex.id.slice(0, 8)}</Text>
                <View style={[styles.badge, { backgroundColor: `${statusMeta.colorCode}20` }]}>
                  <Text style={[styles.badgeText, { color: statusMeta.colorCode }]}>
                    {statusMeta.displayName}
                  </Text>
                </View>
              </View>
              <Text style={styles.cardSubtext}>
                Started: {ex.started_at ? new Date(ex.started_at).toLocaleTimeString() : "Pending"}
              </Text>
            </TouchableOpacity>
          );
        })
      ) : (
        <View style={styles.emptyCard}>
          <Text style={styles.emptyText}>No active test runs in progress.</Text>
        </View>
      )}
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: "#f8fafc" },
  contentContainer: { padding: 16 },
  syncBanner: {
    padding: 12,
    borderRadius: 8,
    marginBottom: 16,
    alignItems: "center",
  },
  syncBannerPending: { backgroundColor: "#fef3c7" },
  syncBannerClean: { backgroundColor: "#ecfdf5" },
  syncBannerText: { fontSize: 12, fontWeight: "bold", color: "#1e293b" },
  kpiRow: { flexDirection: "row", gap: 12, marginBottom: 20 },
  kpiCard: {
    flex: 1,
    backgroundColor: "#ffffff",
    padding: 14,
    borderRadius: 12,
    alignItems: "center",
    borderWidth: 1,
    borderColor: "#e2e8f0",
  },
  kpiNumber: { fontSize: 22, fontWeight: "bold", color: "#0f172a" },
  kpiLabel: { fontSize: 11, color: "#64748b", marginTop: 2 },
  sectionHeader: { marginBottom: 10 },
  sectionTitle: { fontSize: 14, fontWeight: "bold", color: "#334155" },
  cardItem: {
    backgroundColor: "#ffffff",
    padding: 14,
    borderRadius: 10,
    borderWidth: 1,
    borderColor: "#e2e8f0",
    marginBottom: 10,
  },
  cardHeader: { flexDirection: "row", justifyContent: "space-between", alignItems: "center" },
  cardTitle: { fontSize: 14, fontWeight: "bold", color: "#0f172a" },
  cardSubtext: { fontSize: 12, color: "#64748b", marginTop: 4 },
  badge: { paddingHorizontal: 8, paddingVertical: 2, borderRadius: 12 },
  badgeText: { fontSize: 11, fontWeight: "bold" },
  emptyCard: {
    padding: 24,
    borderRadius: 10,
    borderWidth: 1,
    borderColor: "#e2e8f0",
    borderStyle: "dashed",
    alignItems: "center",
  },
  emptyText: { fontSize: 12, color: "#94a3b8" },
});
