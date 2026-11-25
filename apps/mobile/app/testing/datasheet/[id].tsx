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
  Switch,
} from "react-native";
import { useLocalSearchParams, useRouter } from "expo-router";
import { mobileApi } from "../../../src/services/api";
import { useNetworkStatus } from "../../../src/hooks/use-network-status";
import { useMobileTestingMetadata } from "../../../src/hooks/useTestingMetadata";
import { offlineStore } from "../../../src/offline/storage";

interface ParameterDefinition {
  id: string;
  code: string;
  name: string;
  type: string;
  unit?: string | null;
  required?: boolean;
}

interface DatasheetRenderData {
  datasheet_id: string;
  test_record_id: string;
  execution_id: string;
  template_name: string;
  version: number;
  status: string;
  is_locked: boolean;
  parameters: ParameterDefinition[];
  field_values: Array<{
    parameter_id: string;
    text_value?: string | null;
    numeric_value?: number | null;
    boolean_value?: boolean | null;
  }>;
  observations: Array<{
    row_index: number;
    specimen_identifier?: string | null;
    observation_data: Record<string, any>;
  }>;
}

export default function MobileDatasheetEditorScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const router = useRouter();
  const network = useNetworkStatus();
  const { getStateMeta } = useMobileTestingMetadata();

  const [datasheet, setDatasheet] = useState<DatasheetRenderData | null>(null);
  const [fieldValues, setFieldValues] = useState<Record<string, any>>({});
  const [observations, setObservations] = useState<any[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [saveStatus, setSaveStatus] = useState<string>("Synced");
  const [isCalculating, setIsCalculating] = useState(false);

  const loadDatasheet = async () => {
    try {
      setIsLoading(true);
      // Check offline local draft first
      const cachedDraft = await offlineStore.getDraft(id);

      if (network.isConnected) {
        const res = await mobileApi.get<DatasheetRenderData>(
          `/api/v1/lab/datasheets/by-execution/${id}`
        );
        setDatasheet(res);

        const fvMap: Record<string, any> = {};
        (res.field_values || []).forEach((fv) => {
          if (fv.numeric_value !== null && fv.numeric_value !== undefined) {
            fvMap[fv.parameter_id] = fv.numeric_value;
          } else if (fv.boolean_value !== null && fv.boolean_value !== undefined) {
            fvMap[fv.parameter_id] = fv.boolean_value;
          } else if (fv.text_value !== null && fv.text_value !== undefined) {
            fvMap[fv.parameter_id] = fv.text_value;
          }
        });

        // Overlay local offline draft if newer
        if (cachedDraft) {
          setFieldValues({ ...fvMap, ...(cachedDraft.fieldValues || {}) });
          setObservations(cachedDraft.observations || res.observations || []);
          setSaveStatus("Local Draft");
        } else {
          setFieldValues(fvMap);
          setObservations(res.observations || []);
          setSaveStatus("Synced");
        }
      } else if (cachedDraft) {
        setDatasheet(cachedDraft.datasheet);
        setFieldValues(cachedDraft.fieldValues || {});
        setObservations(cachedDraft.observations || []);
        setSaveStatus("Offline Draft");
      }
    } catch (err: unknown) {
      Alert.alert("Error", err instanceof Error ? err.message : "Failed to load datasheet");
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    if (id) loadDatasheet();
  }, [id, network.isConnected]);

  const handleFieldChange = async (paramId: string, val: any) => {
    const nextFv = { ...fieldValues, [paramId]: val };
    setFieldValues(nextFv);
    setSaveStatus("Saving...");

    // Persist to local offline storage immediately
    await offlineStore.saveDraft(id, {
      datasheet,
      fieldValues: nextFv,
      observations,
    });

    if (network.isConnected && datasheet) {
      try {
        const payloadFieldValues = Object.entries(nextFv).map(([pId, v]) => ({
          parameter_id: pId,
          text_value: typeof v === "string" ? v : undefined,
          numeric_value: typeof v === "number" ? v : undefined,
          boolean_value: typeof v === "boolean" ? v : undefined,
        }));

        await mobileApi.post(`/api/v1/lab/datasheets/${datasheet.datasheet_id}/draft`, {
          version: datasheet.version,
          field_values: payloadFieldValues,
          observations,
        });
        setSaveStatus("Synced");
      } catch {
        setSaveStatus("Queued Offline");
      }
    } else {
      setSaveStatus("Queued Offline");
    }
  };

  const handleAddObservation = () => {
    const nextIndex = observations.length + 1;
    const newObs = [
      ...observations,
      { row_index: nextIndex, specimen_identifier: `SP-${nextIndex}`, observation_data: {} },
    ];
    setObservations(newObs);
    offlineStore.saveDraft(id, { datasheet, fieldValues, observations: newObs });
  };

  const handleCalculate = async () => {
    if (!datasheet || !network.isConnected) {
      Alert.alert("Offline", "AST Formula Evaluation requires an active connection.");
      return;
    }
    try {
      setIsCalculating(true);
      const res = await mobileApi.post<any>(
        `/api/v1/lab/datasheets/${datasheet.datasheet_id}/calculate`,
        {}
      );
      Alert.alert("Calculated", `Calculated ${res.results?.length ?? 0} parameters successfully.`);
      loadDatasheet();
    } catch (err: unknown) {
      Alert.alert("Calculation Failed", err instanceof Error ? err.message : "Calculation error");
    } finally {
      setIsCalculating(false);
    }
  };

  const handleSubmit = async () => {
    if (!datasheet || !network.isConnected) {
      Alert.alert("Offline", "Final ISO 17025 submission requires an active network connection.");
      return;
    }

    Alert.alert(
      "Submit Datasheet",
      "Submitting locks the datasheet and sends it to the Section Head Review Queue.",
      [
        { text: "Cancel", style: "cancel" },
        {
          text: "Lock & Submit",
          onPress: async () => {
            try {
              await mobileApi.post(`/api/v1/lab/datasheets/${datasheet.datasheet_id}/submit`, {});
              Alert.alert("Submitted", "Datasheet submitted for review.");
              await offlineStore.clearDraft(id);
              router.back();
            } catch (err: unknown) {
              Alert.alert("Submission Failed", err instanceof Error ? err.message : "Submit error");
            }
          },
        },
      ]
    );
  };

  if (isLoading) {
    return (
      <View style={styles.center}>
        <ActivityIndicator size="large" color="#003EED" />
      </View>
    );
  }

  const statusMeta = getStateMeta(datasheet?.status || "DRAFT", "DATASHEET");

  return (
    <ScrollView style={styles.container} contentContainerStyle={styles.contentContainer}>
      {/* Top Status Banner */}
      <View style={styles.card}>
        <View style={styles.rowBetween}>
          <Text style={styles.title}>{datasheet?.template_name || "Datasheet"}</Text>
          <View style={[styles.badge, { backgroundColor: `${statusMeta.colorCode}20` }]}>
            <Text style={[styles.badgeText, { color: statusMeta.colorCode }]}>
              {statusMeta.displayName} (v{datasheet?.version})
            </Text>
          </View>
        </View>
        <Text style={styles.syncStatusText}>Status: {saveStatus}</Text>
      </View>

      {/* Action Buttons Row */}
      <View style={styles.btnRow}>
        <TouchableOpacity
          style={[styles.btn, styles.btnCalc]}
          onPress={handleCalculate}
          disabled={isCalculating || !network.isConnected}
        >
          <Text style={styles.btnText}>{isCalculating ? "Evaluating..." : "∑ Calculate"}</Text>
        </TouchableOpacity>

        <TouchableOpacity
          style={[styles.btn, styles.btnSubmit]}
          onPress={handleSubmit}
          disabled={Boolean(datasheet?.is_locked) || !network.isConnected}
        >
          <Text style={styles.btnText}>Lock & Submit</Text>
        </TouchableOpacity>
      </View>

      {/* Observation Parameters */}
      <View style={styles.card}>
        <Text style={styles.sectionTitle}>Observation Parameters</Text>
        {datasheet?.parameters.map((param) => {
          const val = fieldValues[param.id] ?? "";
          const isCalculated = param.type === "CALCULATED";
          const isLocked = Boolean(datasheet.is_locked);

          return (
            <View key={param.id} style={styles.paramItem}>
              <View style={styles.rowBetween}>
                <Text style={styles.paramLabel}>
                  {param.name} {param.unit ? `(${param.unit})` : ""}{" "}
                  {param.required && <Text style={{ color: "#ef4444" }}>*</Text>}
                </Text>
                {isCalculated && <Text style={styles.calcTag}>AST Formula</Text>}
              </View>

              {param.type === "BOOLEAN" || param.type === "CHECKBOX" ? (
                <View style={styles.rowBetween}>
                  <Text style={styles.subtext}>
                    {Boolean(val) ? "Verified / Pass" : "Unverified / Fail"}
                  </Text>
                  <Switch
                    value={Boolean(val)}
                    disabled={isLocked || isCalculated}
                    onValueChange={(checked) => handleFieldChange(param.id, checked)}
                  />
                </View>
              ) : (
                <TextInput
                  style={[styles.input, isCalculated && styles.inputCalculated]}
                  value={String(val)}
                  keyboardType={
                    param.type === "DECIMAL" || param.type === "INTEGER" ? "decimal-pad" : "default"
                  }
                  editable={!isLocked && !isCalculated}
                  placeholder={`Enter ${param.name.toLowerCase()}...`}
                  onChangeText={(text) => handleFieldChange(param.id, text)}
                />
              )}
            </View>
          );
        })}
      </View>

      {/* Sub-sample Physical Observations */}
      <View style={styles.card}>
        <View style={styles.rowBetween}>
          <Text style={styles.sectionTitle}>Specimen Readings</Text>
          {!datasheet?.is_locked && (
            <TouchableOpacity onPress={handleAddObservation}>
              <Text style={styles.addLink}>+ Add Replicate</Text>
            </TouchableOpacity>
          )}
        </View>

        {observations.map((row) => (
          <View key={row.row_index} style={styles.obsRow}>
            <Text style={styles.obsIndex}>#{row.row_index}</Text>
            <TextInput
              style={[styles.input, { flex: 1, marginRight: 8 }]}
              value={row.specimen_identifier}
              editable={!datasheet?.is_locked}
              placeholder="Specimen Tag"
            />
            <TextInput
              style={[styles.input, { flex: 2 }]}
              value={
                typeof row.observation_data === "object"
                  ? JSON.stringify(row.observation_data)
                  : String(row.observation_data || "")
              }
              editable={!datasheet?.is_locked}
              placeholder="Reading JSON / Value"
            />
          </View>
        ))}
      </View>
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
  title: { fontSize: 17, fontWeight: "bold", color: "#0f172a" },
  subtext: { fontSize: 12, color: "#64748b" },
  syncStatusText: { fontSize: 11, fontWeight: "bold", color: "#059669", marginTop: 4 },
  sectionTitle: { fontSize: 14, fontWeight: "bold", color: "#334155", marginBottom: 10 },
  badge: { paddingHorizontal: 8, paddingVertical: 2, borderRadius: 12 },
  badgeText: { fontSize: 11, fontWeight: "bold" },
  btnRow: { flexDirection: "row", gap: 10, marginBottom: 12 },
  btn: { flex: 1, paddingVertical: 10, borderRadius: 8, alignItems: "center" },
  btnCalc: { backgroundColor: "#7c3aed" },
  btnSubmit: { backgroundColor: "#003eed" },
  btnText: { color: "#ffffff", fontWeight: "bold", fontSize: 13 },
  paramItem: { marginBottom: 12 },
  paramLabel: { fontSize: 12, fontWeight: "600", color: "#1e293b", marginBottom: 4 },
  calcTag: { fontSize: 10, fontWeight: "bold", color: "#7c3aed" },
  input: {
    borderWidth: 1,
    borderColor: "#e2e8f0",
    borderRadius: 8,
    padding: 8,
    fontSize: 12,
    color: "#0f172a",
    backgroundColor: "#ffffff",
  },
  inputCalculated: { backgroundColor: "#faf5ff", borderColor: "#d8b4fe", fontWeight: "bold" },
  addLink: { fontSize: 12, fontWeight: "bold", color: "#003eed" },
  obsRow: { flexDirection: "row", alignItems: "center", marginBottom: 8 },
  obsIndex: { fontSize: 12, fontWeight: "bold", color: "#64748b", width: 26 },
});
