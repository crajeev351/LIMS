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

interface DeviationItem {
  id: string;
  deviation_type: string;
  severity: string;
  description: string;
  immediate_action_taken?: string | null;
  created_at: string;
}

export default function MobileDeviationsScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const { getReasonsByCategory } = useMobileTestingMetadata();

  const [deviations, setDeviations] = useState<DeviationItem[]>([]);
  const [description, setDescription] = useState("");
  const [severity, setSeverity] = useState("MAJOR");
  const [reasonId, setReasonId] = useState("");
  const [isLoading, setIsLoading] = useState(true);
  const [isSubmitting, setIsSubmitting] = useState(false);

  const deviationReasons = getReasonsByCategory("DEVIATION");

  const loadDeviations = async () => {
    try {
      setIsLoading(true);
      const res = await mobileApi.get<DeviationItem[]>(`/api/v1/lab/executions/${id}/deviations`);
      setDeviations(res);
    } catch (err: unknown) {
      Alert.alert("Error", err instanceof Error ? err.message : "Failed to load deviations");
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    if (id) loadDeviations();
  }, [id]);

  const handleLog = async () => {
    if (!description) {
      Alert.alert("Description Required", "Please enter a detailed description of the deviation.");
      return;
    }

    try {
      setIsSubmitting(true);
      await mobileApi.post(`/api/v1/lab/executions/${id}/deviations`, {
        deviation_type: "PROCEDURAL",
        severity,
        description,
        reason_id: reasonId || undefined,
      });

      Alert.alert("Logged", "Method deviation flagged for supervisor review.");
      setDescription("");
      loadDeviations();
    } catch (err: unknown) {
      Alert.alert("Failed", err instanceof Error ? err.message : "Error logging deviation");
    } finally {
      setIsSubmitting(false);
    }
  };

  if (isLoading) {
    return (
      <View style={styles.center}>
        <ActivityIndicator size="large" color="#d97706" />
      </View>
    );
  }

  return (
    <ScrollView style={styles.container} contentContainerStyle={styles.contentContainer}>
      <View style={styles.card}>
        <Text style={styles.title}>Log Method Deviation</Text>
        <Text style={styles.subtext}>ISO/IEC 17025 Clause 7.10 Control of Nonconforming Work.</Text>

        <TextInput
          style={styles.textInput}
          placeholder="Describe environmental or procedural anomaly..."
          value={description}
          onChangeText={setDescription}
        />

        {deviationReasons.length > 0 && (
          <ScrollView horizontal style={{ marginVertical: 6 }}>
            {deviationReasons.map((r) => (
              <TouchableOpacity
                key={r.id}
                style={[styles.reasonChip, reasonId === r.id && styles.reasonChipSelected]}
                onPress={() => setReasonId(r.id)}
              >
                <Text
                  style={[
                    styles.reasonChipText,
                    reasonId === r.id && { color: "#d97706", fontWeight: "bold" },
                  ]}
                >
                  {r.title}
                </Text>
              </TouchableOpacity>
            ))}
          </ScrollView>
        )}

        <View style={styles.severityRow}>
          {["MINOR", "MAJOR", "CRITICAL"].map((sev) => (
            <TouchableOpacity
              key={sev}
              style={[styles.sevBtn, severity === sev && styles.sevBtnActive]}
              onPress={() => setSeverity(sev)}
            >
              <Text style={[styles.sevBtnText, severity === sev && { color: "#ffffff" }]}>
                {sev}
              </Text>
            </TouchableOpacity>
          ))}
        </View>

        <TouchableOpacity
          style={[styles.btn, styles.btnLog]}
          onPress={handleLog}
          disabled={isSubmitting}
        >
          <Text style={styles.btnText}>{isSubmitting ? "Logging..." : "Log Non-Conformance"}</Text>
        </TouchableOpacity>
      </View>

      <View style={styles.sectionHeader}>
        <Text style={styles.sectionTitle}>Recorded Deviations ({deviations.length})</Text>
      </View>

      {deviations.map((d) => (
        <View key={d.id} style={styles.card}>
          <View style={styles.rowBetween}>
            <Text style={styles.itemTitle}>{d.deviation_type}</Text>
            <Text style={styles.severityBadge}>{d.severity}</Text>
          </View>
          <Text style={styles.subtext}>{d.description}</Text>
          <Text style={styles.dateText}>{new Date(d.created_at).toLocaleString()}</Text>
        </View>
      ))}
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
  title: { fontSize: 16, fontWeight: "bold", color: "#0f172a" },
  itemTitle: { fontSize: 13, fontWeight: "bold", color: "#0f172a" },
  subtext: { fontSize: 11, color: "#64748b", marginTop: 2 },
  sectionHeader: { marginBottom: 8 },
  sectionTitle: { fontSize: 13, fontWeight: "bold", color: "#334155" },
  textInput: {
    borderWidth: 1,
    borderColor: "#e2e8f0",
    borderRadius: 8,
    padding: 8,
    fontSize: 12,
    marginTop: 10,
    marginBottom: 10,
  },
  btn: { paddingVertical: 10, borderRadius: 8, alignItems: "center" },
  btnLog: { backgroundColor: "#d97706" },
  btnText: { color: "#ffffff", fontWeight: "bold", fontSize: 12 },
  reasonChip: {
    paddingHorizontal: 10,
    paddingVertical: 6,
    borderRadius: 16,
    borderWidth: 1,
    borderColor: "#e2e8f0",
    marginRight: 6,
  },
  reasonChipSelected: { borderColor: "#d97706", backgroundColor: "#fffbeb" },
  reasonChipText: { fontSize: 11, color: "#475569" },
  severityRow: { flexDirection: "row", gap: 8, marginVertical: 8 },
  sevBtn: {
    flex: 1,
    paddingVertical: 6,
    borderRadius: 6,
    borderWidth: 1,
    borderColor: "#e2e8f0",
    alignItems: "center",
  },
  sevBtnActive: { backgroundColor: "#d97706", borderColor: "#d97706" },
  sevBtnText: { fontSize: 10, fontWeight: "bold", color: "#64748b" },
  severityBadge: {
    fontSize: 10,
    fontWeight: "bold",
    color: "#b45309",
    backgroundColor: "#fef3c7",
    paddingHorizontal: 6,
    paddingVertical: 2,
    borderRadius: 8,
  },
  dateText: { fontSize: 10, color: "#94a3b8", marginTop: 4 },
});
