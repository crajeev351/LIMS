import React, { useEffect, useState } from "react";
import {
  View,
  Text,
  StyleSheet,
  TouchableOpacity,
  ScrollView,
  ActivityIndicator,
  Alert,
} from "react-native";
import { useLocalSearchParams, useRouter } from "expo-router";
import { mobileApi } from "../../../src/services/api";
import { useMobileTestingMetadata } from "../../../src/hooks/useTestingMetadata";

interface TestItemContext {
  test_record_id: string;
  test_id_number: string;
  test_name: string;
  specimen_number: string;
  status: string;
  execution?: { id: string; status: string } | null;
}

interface JobCardContext {
  job_card_id: string;
  job_card_number: string;
  scheduled_date: string;
  status: string;
  section_name: string;
  items: TestItemContext[];
  required_verification_checks: string[];
}

export default function MobileJobCardDetailScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const router = useRouter();
  const { getStateMeta } = useMobileTestingMetadata();

  const [context, setContext] = useState<JobCardContext | null>(null);
  const [checks, setChecks] = useState<Record<string, boolean>>({});
  const [isLoading, setIsLoading] = useState(true);
  const [isStarting, setIsStarting] = useState(false);

  const loadJobCard = async () => {
    try {
      setIsLoading(true);
      const res = await mobileApi.get<JobCardContext>(
        `/api/v1/lab/job-cards/${id}/execution-context`
      );
      setContext(res);

      const initialChecks: Record<string, boolean> = {};
      (res.required_verification_checks || []).forEach((c) => {
        initialChecks[c] = true;
      });
      setChecks(initialChecks);
    } catch (err: unknown) {
      Alert.alert("Error", err instanceof Error ? err.message : "Failed to load job card");
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    if (id) loadJobCard();
  }, [id]);

  const handleStartTesting = async (testRecordId: string) => {
    try {
      setIsStarting(true);
      const res = await mobileApi.post<any>("/api/v1/lab/executions/start", {
        job_card_id: id,
        test_record_id: testRecordId,
        verification_passed: true,
        verification_checklist: checks,
      });
      router.push(`/testing/executions/${res.id}`);
    } catch (err: unknown) {
      Alert.alert(
        "Execution Start Failed",
        err instanceof Error ? err.message : "Error starting run"
      );
    } finally {
      setIsStarting(false);
    }
  };

  if (isLoading) {
    return (
      <View style={styles.center}>
        <ActivityIndicator size="large" color="#003EED" />
      </View>
    );
  }

  const statusMeta = getStateMeta(context?.status || "ASSIGNED", "JOB_CARD");

  return (
    <ScrollView style={styles.container} contentContainerStyle={styles.contentContainer}>
      {/* Header Info */}
      <View style={styles.card}>
        <View style={styles.rowBetween}>
          <Text style={styles.title}>{context?.job_card_number}</Text>
          <View style={[styles.badge, { backgroundColor: `${statusMeta.colorCode}20` }]}>
            <Text style={[styles.badgeText, { color: statusMeta.colorCode }]}>
              {statusMeta.displayName}
            </Text>
          </View>
        </View>
        <Text style={styles.subtext}>Section: {context?.section_name}</Text>
        <Text style={styles.subtext}>
          Scheduled:{" "}
          {context?.scheduled_date ? new Date(context.scheduled_date).toLocaleDateString() : "—"}
        </Text>
      </View>

      {/* Mandatory Physical Sample Verification Checklist */}
      <View style={styles.card}>
        <Text style={styles.sectionTitle}>Physical Sample Verification Checklist</Text>
        <Text style={styles.subtext}>
          ISO/IEC 17025 mandatory physical inspection before breaking seal:
        </Text>

        <View style={styles.checklist}>
          {context?.required_verification_checks.map((chk) => (
            <TouchableOpacity
              key={chk}
              style={styles.checkItem}
              onPress={() => setChecks({ ...checks, [chk]: !checks[chk] })}
            >
              <Text style={styles.checkbox}>{checks[chk] ? "☑" : "☐"}</Text>
              <Text style={styles.checkText}>{chk.replace(/_/g, " ")}</Text>
            </TouchableOpacity>
          ))}
        </View>
      </View>

      {/* Test Items under Job Card */}
      <View style={styles.sectionHeader}>
        <Text style={styles.sectionTitle}>Tests in this Card ({context?.items.length})</Text>
      </View>

      {context?.items.map((item) => {
        const itemMeta = getStateMeta(item.status, "TEST_RECORD");
        const hasExecution = Boolean(item.execution?.id);

        return (
          <View key={item.test_record_id} style={styles.card}>
            <View style={styles.rowBetween}>
              <Text style={styles.itemTitle}>{item.test_name}</Text>
              <View style={[styles.badge, { backgroundColor: `${itemMeta.colorCode}20` }]}>
                <Text style={[styles.badgeText, { color: itemMeta.colorCode }]}>
                  {itemMeta.displayName}
                </Text>
              </View>
            </View>

            <Text style={styles.subtext}>Test ID: {item.test_id_number}</Text>
            <Text style={styles.subtext}>Physical Specimen: {item.specimen_number}</Text>

            <View style={styles.actionRow}>
              {hasExecution ? (
                <TouchableOpacity
                  style={[styles.btn, styles.btnResume]}
                  onPress={() => router.push(`/testing/executions/${item.execution?.id}`)}
                >
                  <Text style={styles.btnText}>Open Active Execution</Text>
                </TouchableOpacity>
              ) : (
                <TouchableOpacity
                  style={[styles.btn, styles.btnStart]}
                  disabled={isStarting}
                  onPress={() => handleStartTesting(item.test_record_id)}
                >
                  <Text style={styles.btnText}>
                    {isStarting ? "Initiating..." : "Start Testing Execution"}
                  </Text>
                </TouchableOpacity>
              )}
            </View>
          </View>
        );
      })}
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
  itemTitle: { fontSize: 15, fontWeight: "bold", color: "#0f172a" },
  subtext: { fontSize: 12, color: "#64748b", marginTop: 4 },
  sectionHeader: { marginTop: 8, marginBottom: 8 },
  sectionTitle: { fontSize: 14, fontWeight: "bold", color: "#334155" },
  badge: { paddingHorizontal: 8, paddingVertical: 2, borderRadius: 12 },
  badgeText: { fontSize: 11, fontWeight: "bold" },
  checklist: { marginTop: 10 },
  checkItem: { flexDirection: "row", alignItems: "center", paddingVertical: 6 },
  checkbox: { fontSize: 18, color: "#059669", marginRight: 8 },
  checkText: { fontSize: 13, color: "#334155" },
  actionRow: { marginTop: 12 },
  btn: { paddingVertical: 10, borderRadius: 8, alignItems: "center" },
  btnStart: { backgroundColor: "#003EED" },
  btnResume: { backgroundColor: "#059669" },
  btnText: { color: "#ffffff", fontWeight: "bold", fontSize: 13 },
});
