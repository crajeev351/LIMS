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
  Modal,
} from "react-native";
import { useLocalSearchParams } from "expo-router";
import { mobileApi } from "../../../src/services/api";
import { useMobileTestingMetadata } from "../../../src/hooks/useTestingMetadata";

interface EquipmentItem {
  id: string;
  instrument_id: string;
  instrument_name?: string | null;
  is_calibration_valid: boolean;
  calibration_certificate_number?: string | null;
  calibration_expiry_date?: string | null;
  override_applied: boolean;
  override_justification?: string | null;
}

export default function MobileEquipmentScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const { getReasonsByCategory, settings } = useMobileTestingMetadata();

  const [equipmentList, setEquipmentList] = useState<EquipmentItem[]>([]);
  const [isLoading, setIsLoading] = useState(true);

  // Add Instrument modal
  const [showAddModal, setShowAddModal] = useState(false);
  const [instrumentId, setInstrumentId] = useState("");
  const [isSubmitting, setIsSubmitting] = useState(false);

  // Supervisor Override State
  const [requiresOverride, setRequiresOverride] = useState(false);
  const [overrideReasonId, setOverrideReasonId] = useState("");
  const [overrideJustification, setOverrideJustification] = useState("");

  const calibrationReasons = getReasonsByCategory("CALIBRATION_OVERRIDE");

  const loadEquipment = async () => {
    try {
      setIsLoading(true);
      const res = await mobileApi.get<EquipmentItem[]>(`/api/v1/lab/executions/${id}/equipment`);
      setEquipmentList(res);
    } catch (err: unknown) {
      Alert.alert("Error", err instanceof Error ? err.message : "Failed to load equipment");
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    if (id) loadEquipment();
  }, [id]);

  const handleRecord = async () => {
    if (!instrumentId) {
      Alert.alert("Instrument ID Required", "Please enter or scan an instrument identifier.");
      return;
    }

    try {
      setIsSubmitting(true);
      await mobileApi.post(`/api/v1/lab/executions/${id}/equipment`, {
        instrument_id: instrumentId,
        override_reason_id: requiresOverride ? overrideReasonId : undefined,
        override_justification: requiresOverride ? overrideJustification : undefined,
      });

      Alert.alert("Success", "Instrument bound to execution.");
      setShowAddModal(false);
      setInstrumentId("");
      setRequiresOverride(false);
      loadEquipment();
    } catch (err: any) {
      if (err?.message?.includes("Calibration expired") || err?.status === 400) {
        setRequiresOverride(true);
        Alert.alert(
          "Calibration Expired",
          "Lockout active. Formal supervisor override reason and justification required."
        );
      } else {
        Alert.alert("Error", err instanceof Error ? err.message : "Failed to bind instrument");
      }
    } finally {
      setIsSubmitting(false);
    }
  };

  if (isLoading) {
    return (
      <View style={styles.center}>
        <ActivityIndicator size="large" color="#7c3aed" />
      </View>
    );
  }

  return (
    <ScrollView style={styles.container} contentContainerStyle={styles.contentContainer}>
      <View style={styles.card}>
        <Text style={styles.title}>Instrument Calibration Governance</Text>
        <Text style={styles.subtext}>
          Policy: {settings?.equipment_calibration_enforcement || "STRICT"} (ISO 17025)
        </Text>
        <TouchableOpacity style={[styles.btn, styles.btnAdd]} onPress={() => setShowAddModal(true)}>
          <Text style={styles.btnText}>+ Bind Equipment</Text>
        </TouchableOpacity>
      </View>

      <View style={styles.sectionHeader}>
        <Text style={styles.sectionTitle}>Bound Instruments ({equipmentList.length})</Text>
      </View>

      {equipmentList.map((item) => (
        <View key={item.id} style={styles.card}>
          <View style={styles.rowBetween}>
            <Text style={styles.itemTitle}>{item.instrument_name || "Testing Machine"}</Text>
            <View
              style={[
                styles.badge,
                item.is_calibration_valid ? styles.badgeValid : styles.badgeExpired,
              ]}
            >
              <Text
                style={[
                  styles.badgeText,
                  item.is_calibration_valid ? { color: "#059669" } : { color: "#dc2626" },
                ]}
              >
                {item.is_calibration_valid ? "Valid Cal" : "Expired"}
              </Text>
            </View>
          </View>

          <Text style={styles.subtext}>ID: {item.instrument_id}</Text>
          <Text style={styles.subtext}>Cert #: {item.calibration_certificate_number || "—"}</Text>
          <Text style={styles.subtext}>
            Expiry:{" "}
            {item.calibration_expiry_date
              ? new Date(item.calibration_expiry_date).toLocaleDateString()
              : "—"}
          </Text>

          {item.override_applied && (
            <View style={styles.overrideBox}>
              <Text style={styles.overrideText}>
                Supervisor Override: {item.override_justification}
              </Text>
            </View>
          )}
        </View>
      ))}

      {/* Bind Equipment Modal */}
      <Modal visible={showAddModal} transparent animationType="slide">
        <View style={styles.modalOverlay}>
          <View style={styles.modalContent}>
            <Text style={styles.modalTitle}>Bind Instrument</Text>
            <Text style={styles.subtext}>Enter Instrument UUID:</Text>

            <TextInput
              style={styles.textInput}
              placeholder="Instrument UUID..."
              value={instrumentId}
              onChangeText={setInstrumentId}
            />

            {requiresOverride && (
              <View style={styles.overrideSection}>
                <Text style={styles.overrideWarning}>Calibration Expired: Override Required</Text>

                <ScrollView style={{ maxHeight: 100, marginVertical: 6 }}>
                  {calibrationReasons.map((r) => (
                    <TouchableOpacity
                      key={r.id}
                      style={[
                        styles.reasonOption,
                        overrideReasonId === r.id && styles.reasonOptionSelected,
                      ]}
                      onPress={() => setOverrideReasonId(r.id)}
                    >
                      <Text style={styles.reasonText}>{r.title}</Text>
                    </TouchableOpacity>
                  ))}
                </ScrollView>

                <TextInput
                  style={styles.textInput}
                  placeholder="Supervisor technical rationale..."
                  value={overrideJustification}
                  onChangeText={setOverrideJustification}
                />
              </View>
            )}

            <View style={styles.modalBtnRow}>
              <TouchableOpacity
                style={[styles.btn, styles.btnCancel]}
                onPress={() => {
                  setShowAddModal(false);
                  setRequiresOverride(false);
                }}
              >
                <Text style={{ color: "#64748b", fontWeight: "bold" }}>Cancel</Text>
              </TouchableOpacity>
              <TouchableOpacity
                style={[styles.btn, styles.btnAdd]}
                onPress={handleRecord}
                disabled={isSubmitting}
              >
                <Text style={styles.btnText}>{isSubmitting ? "Binding..." : "Save Usage"}</Text>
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
  title: { fontSize: 16, fontWeight: "bold", color: "#0f172a" },
  itemTitle: { fontSize: 14, fontWeight: "bold", color: "#0f172a" },
  subtext: { fontSize: 11, color: "#64748b", marginTop: 2 },
  sectionHeader: { marginBottom: 8 },
  sectionTitle: { fontSize: 13, fontWeight: "bold", color: "#334155" },
  btn: { paddingVertical: 10, borderRadius: 8, alignItems: "center" },
  btnAdd: { backgroundColor: "#7c3aed", marginTop: 10 },
  btnCancel: { backgroundColor: "#f1f5f9" },
  btnText: { color: "#ffffff", fontWeight: "bold", fontSize: 12 },
  badge: { paddingHorizontal: 8, paddingVertical: 2, borderRadius: 12 },
  badgeValid: { backgroundColor: "#ecfdf5" },
  badgeExpired: { backgroundColor: "#fef2f2" },
  badgeText: { fontSize: 10, fontWeight: "bold" },
  overrideBox: { backgroundColor: "#fffbeb", padding: 8, borderRadius: 6, marginTop: 8 },
  overrideText: { fontSize: 10, color: "#b45309", fontStyle: "italic" },
  modalOverlay: {
    flex: 1,
    backgroundColor: "rgba(0,0,0,0.5)",
    justifyContent: "center",
    padding: 20,
  },
  modalContent: { backgroundColor: "#ffffff", padding: 20, borderRadius: 16 },
  modalTitle: { fontSize: 16, fontWeight: "bold", color: "#0f172a", marginBottom: 4 },
  textInput: {
    borderWidth: 1,
    borderColor: "#e2e8f0",
    borderRadius: 8,
    padding: 8,
    fontSize: 12,
    marginTop: 6,
    marginBottom: 8,
  },
  overrideSection: { backgroundColor: "#fffbeb", padding: 10, borderRadius: 8, marginVertical: 8 },
  overrideWarning: { fontSize: 11, fontWeight: "bold", color: "#b45309" },
  reasonOption: {
    padding: 8,
    borderRadius: 6,
    borderWidth: 1,
    borderColor: "#e2e8f0",
    marginBottom: 4,
  },
  reasonOptionSelected: { borderColor: "#7c3aed", backgroundColor: "#f5f3ff" },
  reasonText: { fontSize: 11, color: "#334155" },
  modalBtnRow: { flexDirection: "row", gap: 10, marginTop: 8 },
});
