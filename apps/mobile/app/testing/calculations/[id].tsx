import React, { useEffect, useState } from "react";
import { View, Text, StyleSheet, ScrollView, ActivityIndicator, Alert } from "react-native";
import { useLocalSearchParams } from "expo-router";
import { mobileApi } from "../../../src/services/api";

interface CalculationResponse {
  datasheet_id: string;
  formula_version_number: number;
  status: string;
  results: Array<{
    parameter_id: string;
    formatted_value: string;
    unit_symbol?: string | null;
    is_out_of_range: boolean;
  }>;
  rounding_places: number;
}

export default function MobileCalculationsScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();

  const [calculation, setCalculation] = useState<CalculationResponse | null>(null);
  const [isLoading, setIsLoading] = useState(true);

  const loadCalculation = async () => {
    try {
      setIsLoading(true);
      const ds = await mobileApi.get<any>(`/api/v1/lab/datasheets/by-execution/${id}`);
      const res = await mobileApi.post<CalculationResponse>(
        `/api/v1/lab/datasheets/${ds.datasheet_id}/calculate`,
        {}
      );
      setCalculation(res);
    } catch (err: unknown) {
      Alert.alert("Error", err instanceof Error ? err.message : "Calculation failed");
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    if (id) loadCalculation();
  }, [id]);

  if (isLoading) {
    return (
      <View style={styles.center}>
        <ActivityIndicator size="large" color="#059669" />
      </View>
    );
  }

  return (
    <ScrollView style={styles.container} contentContainerStyle={styles.contentContainer}>
      <View style={styles.card}>
        <Text style={styles.title}>Formula AST Execution Ledger</Text>
        <Text style={styles.subtext}>
          Arbitrary-precision arithmetic (decimal.Decimal) with {calculation?.rounding_places}{" "}
          decimals.
        </Text>
        <Text style={styles.badgeText}>
          Status: {calculation?.status} &bull; Formula v{calculation?.formula_version_number}
        </Text>
      </View>

      <View style={styles.sectionHeader}>
        <Text style={styles.sectionTitle}>Calculated Parameter Outcomes</Text>
      </View>

      {calculation?.results.map((r) => (
        <View key={r.parameter_id} style={styles.card}>
          <View style={styles.rowBetween}>
            <Text style={styles.itemTitle}>{r.parameter_id}</Text>
            {r.is_out_of_range && <Text style={styles.outOfRange}>Out of Range</Text>}
          </View>
          <View style={styles.valueRow}>
            <Text style={styles.valueText}>{r.formatted_value}</Text>
            {r.unit_symbol && <Text style={styles.unitText}>{r.unit_symbol}</Text>}
          </View>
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
  badgeText: { fontSize: 11, fontWeight: "bold", color: "#059669", marginTop: 6 },
  sectionHeader: { marginBottom: 8 },
  sectionTitle: { fontSize: 13, fontWeight: "bold", color: "#334155" },
  valueRow: { flexDirection: "row", alignItems: "baseline", marginTop: 8 },
  valueText: { fontSize: 22, fontWeight: "bold", color: "#059669" },
  unitText: { fontSize: 12, color: "#64748b", marginLeft: 6 },
  outOfRange: { fontSize: 10, fontWeight: "bold", color: "#ef4444" },
});
