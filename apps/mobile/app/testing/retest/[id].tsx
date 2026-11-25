import React, { useEffect, useState } from "react";
import {
  View,
  Text,
  StyleSheet,
  TouchableOpacity,
  ScrollView,
  ActivityIndicator,
  Alert,
  TextInput,
} from "react-native";
import { useLocalSearchParams } from "expo-router";
import { mobileApi } from "../../../src/services/api";
import { useMobileTestingMetadata } from "../../../src/hooks/useTestingMetadata";

interface RetestOutcome {
  new_test_id_number: string;
  retest_type: string;
  status: string;
  initiated_at: string;
}

export default function MobileRetestScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const { getReasonsByCategory } = useMobileTestingMetadata();

  const [datasheetId, setDatasheetId] = useState<string | null>(null);
  const [reasonId, setReasonId] = useState("");
  const [justification, setJustification] = useState("");
  const [outcome, setOutcome] = useState<RetestOutcome | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [isSubmitting, setIsSubmitting] = useState(false);

  const reasons = getReasonsByCategory("RETEST");

  const loadContext = async () => {
    try {
      setIsLoading(true);
      const ds = await mobileApi.get<any>(`/api/v1/lab/datasheets/by-execution/${id}`);
      setDatasheetId(ds.datasheet_id);
    } catch (err: unknown) {
      Alert.alert("Error", err instanceof Error ? err.message : "Failed to load retest context");
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    if (id) loadContext();
  }, [id]);

  const handleInitiate = async () => {
    if (!datasheetId) return;
    if (!reasonId) {
      Alert.alert("Reason Required", "Please select a retest reason.");
      return;
    }
    if (justification.length < 5) {
      Alert.alert("Justification Required", "Please provide detailed justification.");
      return;
    }

    try {
      setIsSubmitting(true);
      const res = await mobileApi.post<RetestOutcome>(
        `/api/v1/lab/datasheets/${datasheetId}/retest`,
        {
          retest_type: "FULL_TEST_REPEAT",
          reason_id: reasonId,
          justification,
        }
      );
      setOutcome(res);
      Alert.alert("Success", `Spawned retest: ${res.new_test_id_number}`);
    } catch (err: unknown) {
      Alert.alert("Error", err instanceof Error ? err.message : "Failed to initiate retest");
    } finally {
      setIsSubmitting(false);
    }
  };

  if (isLoading) {
    return (
      <View style={styles.center}>
        <ActivityIndicator size="large" color="#dc2626" />
      </View>
    );
  }

  return (
    <ScrollView style={styles.container} contentContainerStyle={styles.contentContainer}>
      <View style={styles.card}>
        <Text style={styles.title}>Initiate Non-Conformance Retest</Text>
        <Text style={styles.subtext}>
          ISO/IEC 17025 Clause 7.7. Spawns child TestRecord with revision suffix (-R1).
        </Text>

        <TextInput
          style={styles.textInput}
          placeholder="Technical rationale for non-conformance..."
          value={justification}
          onChangeText={setJustification}
        />

        <ScrollView style={{ maxHeight: 120, marginVertical: 8 }}>
          {reasons.map((r) => (
            <TouchableOpacity
              key={r.id}
              style={[styles.reasonItem, reasonId === r.id && styles.reasonItemSelected]}
              onPress={() => setReasonId(r.id)}
            >
              <Text
                style={[
                  styles.reasonText,
                  reasonId === r.id && { color: "#dc2626", fontWeight: "bold" },
                ]}
              >
                {r.title} ({r.code})
              </Text>
            </TouchableOpacity>
          ))}
        </ScrollView>

        <TouchableOpacity
          style={[styles.btn, styles.btnRetest]}
          onPress={handleInitiate}
          disabled={isSubmitting}
        >
          <Text style={styles.btnText}>
            {isSubmitting ? "Initiating..." : "Spawn Retest (-R1)"}
          </Text>
        </TouchableOpacity>
      </View>

      {outcome && (
        <View style={styles.card}>
          <Text style={styles.successTitle}>Retest Commissioned</Text>
          <Text style={styles.subtext}>New Test ID: {outcome.new_test_id_number}</Text>
          <Text style={styles.subtext}>Status: {outcome.status}</Text>
          <Text style={styles.subtext}>
            Initiated: {new Date(outcome.initiated_at).toLocaleTimeString()}
          </Text>
        </View>
      )}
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
  title: { fontSize: 16, fontWeight: "bold", color: "#0f172a" },
  successTitle: { fontSize: 14, fontWeight: "bold", color: "#059669" },
  subtext: { fontSize: 11, color: "#64748b", marginTop: 2 },
  textInput: {
    borderWidth: 1,
    borderColor: "#e2e8f0",
    borderRadius: 8,
    padding: 8,
    fontSize: 12,
    marginTop: 10,
    marginBottom: 6,
  },
  reasonItem: {
    padding: 8,
    borderRadius: 6,
    borderWidth: 1,
    borderColor: "#e2e8f0",
    marginBottom: 4,
  },
  reasonItemSelected: { borderColor: "#dc2626", backgroundColor: "#fef2f2" },
  reasonText: { fontSize: 11, color: "#334155" },
  btn: { paddingVertical: 10, borderRadius: 8, alignItems: "center" },
  btnRetest: { backgroundColor: "#dc2626", marginTop: 8 },
  btnText: { color: "#ffffff", fontWeight: "bold", fontSize: 12 },
});
