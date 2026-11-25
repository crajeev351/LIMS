import React, { useEffect, useState } from "react";
import {
  View,
  Text,
  StyleSheet,
  TouchableOpacity,
  ScrollView,
  ActivityIndicator,
  Alert,
  Modal,
  TextInput,
} from "react-native";
import { useLocalSearchParams, useRouter } from "expo-router";
import { mobileApi } from "../../../src/services/api";
import { useMobileTestingMetadata } from "../../../src/hooks/useTestingMetadata";

interface TestExecutionEvent {
  id: string;
  from_status?: string | null;
  to_status: string;
  event_type: string;
  reason_text?: string | null;
  created_at: string;
}

interface TestExecutionDetail {
  id: string;
  test_record_id: string;
  job_card_id: string;
  technician_id: string;
  status: string;
  started_at?: string | null;
  paused_at?: string | null;
  completed_at?: string | null;
  total_pause_duration_minutes: number;
  events?: TestExecutionEvent[];
}

export default function MobileExecutionDetailScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const router = useRouter();
  const { getStateMeta, getReasonsByCategory } = useMobileTestingMetadata();

  const [execution, setExecution] = useState<TestExecutionDetail | null>(null);
  const [isLoading, setIsLoading] = useState(true);

  // Pause Modal
  const [showPauseModal, setShowPauseModal] = useState(false);
  const [pauseReasonId, setPauseReasonId] = useState("");
  const [pauseRemarks, setPauseRemarks] = useState("");
  const [isSubmittingPause, setIsSubmittingPause] = useState(false);

  const pauseReasons = getReasonsByCategory("PAUSE");

  const loadExecution = async () => {
    try {
      setIsLoading(true);
      const res = await mobileApi.get<TestExecutionDetail>(`/api/v1/lab/executions/${id}`);
      setExecution(res);
    } catch (err: unknown) {
      Alert.alert("Error", err instanceof Error ? err.message : "Failed to load execution");
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    if (id) loadExecution();
  }, [id]);

  const handlePause = async () => {
    if (!pauseReasonId) {
      Alert.alert("Reason Required", "Please select a pause reason from the catalogue.");
      return;
    }
    try {
      setIsSubmittingPause(true);
      await mobileApi.post(`/api/v1/lab/executions/${id}/pause`, {
        reason_id: pauseReasonId,
        remarks: pauseRemarks || undefined,
      });
      setShowPauseModal(false);
      loadExecution();
    } catch (err: unknown) {
      Alert.alert("Pause Failed", err instanceof Error ? err.message : "Error pausing run");
    } finally {
      setIsSubmittingPause(false);
    }
  };

  const handleResume = async () => {
    try {
      await mobileApi.post(`/api/v1/lab/executions/${id}/resume`, {});
      loadExecution();
    } catch (err: unknown) {
      Alert.alert("Resume Failed", err instanceof Error ? err.message : "Error resuming run");
    }
  };

  const handleComplete = async () => {
    Alert.alert("Complete Test Execution", "Are you sure you want to conclude testing?", [
      { text: "Cancel", style: "cancel" },
      {
        text: "Complete",
        onPress: async () => {
          try {
            await mobileApi.post(`/api/v1/lab/executions/${id}/complete`, {});
            loadExecution();
          } catch (err: unknown) {
            Alert.alert("Error", err instanceof Error ? err.message : "Could not complete run");
          }
        },
      },
    ]);
  };

  if (isLoading) {
    return (
      <View style={styles.center}>
        <ActivityIndicator size="large" color="#003EED" />
      </View>
    );
  }

  const statusMeta = getStateMeta(execution?.status || "IN_PROGRESS", "TEST_EXECUTION");

  return (
    <ScrollView style={styles.container} contentContainerStyle={styles.contentContainer}>
      {/* Header */}
      <View style={styles.card}>
        <View style={styles.rowBetween}>
          <Text style={styles.title}>Execution #{id?.slice(0, 8)}</Text>
          <View style={[styles.badge, { backgroundColor: `${statusMeta.colorCode}20` }]}>
            <Text style={[styles.badgeText, { color: statusMeta.colorCode }]}>
              {statusMeta.displayName}
            </Text>
          </View>
        </View>

        <Text style={styles.subtext}>
          Started: {execution?.started_at ? new Date(execution.started_at).toLocaleString() : "—"}
        </Text>
        <Text style={styles.subtext}>
          Total Pause Time: {execution?.total_pause_duration_minutes ?? 0} mins
        </Text>
      </View>

      {/* Main Navigation Actions */}
      <View style={styles.actionGrid}>
        <TouchableOpacity
          style={[styles.hubBtn, { borderColor: "#003EED" }]}
          onPress={() => router.push(`/testing/datasheet/${id}`)}
        >
          <Text style={[styles.hubBtnTitle, { color: "#003EED" }]}>📋 Datasheet</Text>
          <Text style={styles.hubBtnSub}>Observations & AST Formula</Text>
        </TouchableOpacity>

        <TouchableOpacity
          style={[styles.hubBtn, { borderColor: "#7C3AED" }]}
          onPress={() => router.push(`/testing/equipment/${id}`)}
        >
          <Text style={[styles.hubBtnTitle, { color: "#7C3AED" }]}>⚙ Equipment</Text>
          <Text style={styles.hubBtnSub}>Calibration & Lockout</Text>
        </TouchableOpacity>

        <TouchableOpacity
          style={[styles.hubBtn, { borderColor: "#0891B2" }]}
          onPress={() => router.push(`/testing/camera/${id}`)}
        >
          <Text style={[styles.hubBtnTitle, { color: "#0891B2" }]}>📷 Photo Evidence</Text>
          <Text style={styles.hubBtnSub}>Capture Specimen S3 Photos</Text>
        </TouchableOpacity>

        <TouchableOpacity
          style={[styles.hubBtn, { borderColor: "#D97706" }]}
          onPress={() => router.push(`/testing/deviations/${id}`)}
        >
          <Text style={[styles.hubBtnTitle, { color: "#D97706" }]}>⚠ Deviations</Text>
          <Text style={styles.hubBtnSub}>Method Exception Log</Text>
        </TouchableOpacity>

        <TouchableOpacity
          style={[styles.hubBtn, { borderColor: "#059669" }]}
          onPress={() => router.push(`/testing/calculations/${id}`)}
        >
          <Text style={[styles.hubBtnTitle, { color: "#059669" }]}>∑ Calculations</Text>
          <Text style={styles.hubBtnSub}>Arbitrary Precision AST</Text>
        </TouchableOpacity>

        <TouchableOpacity
          style={[styles.hubBtn, { borderColor: "#DC2626" }]}
          onPress={() => router.push(`/testing/retest/${id}`)}
        >
          <Text style={[styles.hubBtnTitle, { color: "#DC2626" }]}>↻ Retest Hub</Text>
          <Text style={styles.hubBtnSub}>Traceable Resampling (-R1)</Text>
        </TouchableOpacity>
      </View>

      {/* Lifecycle Actions */}
      <View style={styles.card}>
        <Text style={styles.sectionTitle}>Lifecycle Controls</Text>
        <View style={styles.btnRow}>
          {execution?.status === "IN_PROGRESS" && (
            <>
              <TouchableOpacity
                style={[styles.btn, styles.btnPause]}
                onPress={() => setShowPauseModal(true)}
              >
                <Text style={styles.btnText}>Pause Run</Text>
              </TouchableOpacity>
              <TouchableOpacity style={[styles.btn, styles.btnComplete]} onPress={handleComplete}>
                <Text style={styles.btnText}>Complete Run</Text>
              </TouchableOpacity>
            </>
          )}

          {execution?.status === "PAUSED" && (
            <TouchableOpacity style={[styles.btn, styles.btnResume]} onPress={handleResume}>
              <Text style={styles.btnText}>Resume Run</Text>
            </TouchableOpacity>
          )}
        </View>
      </View>

      {/* Lifecycle Event History */}
      <View style={styles.card}>
        <Text style={styles.sectionTitle}>Progression Trail</Text>
        {execution?.events && execution.events.length > 0 ? (
          execution.events.map((evt, idx) => (
            <View key={evt.id || idx} style={styles.eventItem}>
              <Text style={styles.eventTitle}>
                {evt.event_type} &rarr; {evt.to_status}
              </Text>
              <Text style={styles.eventDate}>{new Date(evt.created_at).toLocaleTimeString()}</Text>
              {evt.reason_text && (
                <Text style={styles.eventReason}>&ldquo;{evt.reason_text}&rdquo;</Text>
              )}
            </View>
          ))
        ) : (
          <Text style={styles.subtext}>No events recorded yet.</Text>
        )}
      </View>

      {/* Pause Modal */}
      <Modal visible={showPauseModal} transparent animationType="slide">
        <View style={styles.modalOverlay}>
          <View style={styles.modalContent}>
            <Text style={styles.modalTitle}>Pause Test Execution</Text>
            <Text style={styles.subtext}>Select reason from laboratory catalogue:</Text>

            <ScrollView style={{ maxHeight: 150, marginVertical: 10 }}>
              {pauseReasons.map((r) => (
                <TouchableOpacity
                  key={r.id}
                  style={[
                    styles.reasonOption,
                    pauseReasonId === r.id && styles.reasonOptionSelected,
                  ]}
                  onPress={() => setPauseReasonId(r.id)}
                >
                  <Text
                    style={[
                      styles.reasonOptionText,
                      pauseReasonId === r.id && { color: "#003EED", fontWeight: "bold" },
                    ]}
                  >
                    {r.title} ({r.code})
                  </Text>
                </TouchableOpacity>
              ))}
            </ScrollView>

            <TextInput
              style={styles.textInput}
              placeholder="Enter remarks..."
              value={pauseRemarks}
              onChangeText={setPauseRemarks}
            />

            <View style={styles.modalBtnRow}>
              <TouchableOpacity
                style={[styles.btn, styles.btnCancel]}
                onPress={() => setShowPauseModal(false)}
              >
                <Text style={{ color: "#64748b", fontWeight: "bold" }}>Cancel</Text>
              </TouchableOpacity>
              <TouchableOpacity
                style={[styles.btn, styles.btnPause]}
                onPress={handlePause}
                disabled={isSubmittingPause}
              >
                <Text style={styles.btnText}>
                  {isSubmittingPause ? "Pausing..." : "Confirm Pause"}
                </Text>
              </TouchableOpacity>
            </View>
          </View>
        </View>
      </Modal>
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: "#f8fafc" },
  contentContainer: { padding: 16 },
  center: { flex: 1, justifyContent: "center", alignItems: "center" },
  card: {
    backgroundColor: "#ffffff",
    padding: 16,
    borderRadius: 12,
    borderWidth: 1,
    borderColor: "#e2e8f0",
    marginBottom: 12,
  },
  rowBetween: { flexDirection: "row", justifyContent: "space-between", alignItems: "center" },
  title: { fontSize: 18, fontWeight: "bold", color: "#0f172a" },
  subtext: { fontSize: 12, color: "#64748b", marginTop: 4 },
  sectionTitle: { fontSize: 14, fontWeight: "bold", color: "#334155", marginBottom: 8 },
  badge: { paddingHorizontal: 8, paddingVertical: 2, borderRadius: 12 },
  badgeText: { fontSize: 11, fontWeight: "bold" },
  actionGrid: {
    flexDirection: "row",
    flexWrap: "wrap",
    justifyContent: "space-between",
    marginBottom: 12,
  },
  hubBtn: {
    width: "48%",
    backgroundColor: "#ffffff",
    padding: 14,
    borderRadius: 12,
    borderWidth: 1.5,
    marginBottom: 10,
  },
  hubBtnTitle: { fontSize: 14, fontWeight: "bold" },
  hubBtnSub: { fontSize: 10, color: "#64748b", marginTop: 2 },
  btnRow: { flexDirection: "row", gap: 10, marginTop: 4 },
  btn: { flex: 1, paddingVertical: 10, borderRadius: 8, alignItems: "center" },
  btnPause: { backgroundColor: "#d97706" },
  btnResume: { backgroundColor: "#059669" },
  btnComplete: { backgroundColor: "#003EED" },
  btnCancel: { backgroundColor: "#f1f5f9" },
  btnText: { color: "#ffffff", fontWeight: "bold", fontSize: 13 },
  eventItem: {
    paddingVertical: 8,
    borderBottomWidth: 1,
    borderBottomColor: "#f1f5f9",
  },
  eventTitle: { fontSize: 13, fontWeight: "bold", color: "#1e293b" },
  eventDate: { fontSize: 10, color: "#94a3b8", marginTop: 2 },
  eventReason: { fontSize: 11, color: "#475569", fontStyle: "italic", marginTop: 2 },
  modalOverlay: {
    flex: 1,
    backgroundColor: "rgba(0,0,0,0.5)",
    justifyContent: "center",
    padding: 20,
  },
  modalContent: { backgroundColor: "#ffffff", padding: 20, borderRadius: 16 },
  modalTitle: { fontSize: 16, fontWeight: "bold", color: "#0f172a" },
  reasonOption: {
    padding: 10,
    borderRadius: 8,
    borderWidth: 1,
    borderColor: "#e2e8f0",
    marginBottom: 6,
  },
  reasonOptionSelected: { borderColor: "#003EED", backgroundColor: "#eff6ff" },
  reasonOptionText: { fontSize: 12, color: "#334155" },
  textInput: {
    borderWidth: 1,
    borderColor: "#e2e8f0",
    borderRadius: 8,
    padding: 10,
    fontSize: 12,
    marginBottom: 12,
  },
  modalBtnRow: { flexDirection: "row", gap: 10 },
});
