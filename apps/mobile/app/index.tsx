import React, { useState } from "react";
import {
  View,
  Text,
  StyleSheet,
  TouchableOpacity,
  ActivityIndicator,
  ScrollView,
} from "react-native";
import { useRouter } from "expo-router";
import { env } from "../src/config/env";
import { mobileApi } from "../src/services/api";
import { tokenStorage } from "../src/security/token-storage";
import { logger } from "../src/utils/logger";
import type { ApiHealthResponse } from "@lims/shared-types";

export default function HomeScreen() {
  const router = useRouter();
  const [healthStatus, setHealthStatus] = useState<ApiHealthResponse | null>(null);
  const [isLoading, setIsLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const handleTestConnection = async () => {
    setIsLoading(true);
    setErrorMsg(null);
    try {
      logger.info("Initiating /api/v1/health check to API...");
      const response = await mobileApi.get<ApiHealthResponse>("/api/v1/health");
      setHealthStatus(response);
      logger.info("Health probe succeeded:", response);
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : "Failed to connect to API server";
      setErrorMsg(msg);
      logger.error("Health probe error:", msg);
    } finally {
      setIsLoading(false);
    }
  };

  return (
    <ScrollView style={styles.container} contentContainerStyle={styles.contentContainer}>
      {/* Header Banner */}
      <View style={styles.card}>
        <View style={styles.badgeRow}>
          <View style={styles.envBadge}>
            <Text style={styles.envBadgeText}>{env.environment.toUpperCase()}</Text>
          </View>
          <View style={styles.secureBadge}>
            <Text style={styles.secureBadgeText}>Hardware SecureStore</Text>
          </View>
        </View>

        <Text style={styles.title}>Imperium LIMS Mobile</Text>
        <Text style={styles.subtitle}>
          React Native Expo foundation for Laboratory Testing Execution & Dynamic Datasheets.
        </Text>

        <TouchableOpacity
          style={[styles.button, { backgroundColor: "#003EED", marginTop: 14 }]}
          onPress={() => router.push("/testing")}
          activeOpacity={0.8}
        >
          <Text style={styles.buttonText}>Open Testing Workbench (Module 7)</Text>
        </TouchableOpacity>

        <TouchableOpacity
          style={[styles.button, { backgroundColor: "#0f172a", marginTop: 10 }]}
          onPress={() => router.push("/billing")}
          activeOpacity={0.8}
        >
          <Text style={styles.buttonText}>Open Billing &amp; Accounts (Module 9)</Text>
        </TouchableOpacity>

        <TouchableOpacity
          style={[styles.button, { backgroundColor: "#475569", marginTop: 10 }]}
          onPress={() => router.push("/login")}
          activeOpacity={0.8}
        >
          <Text style={styles.buttonText}>Laboratory Staff Sign-In</Text>
        </TouchableOpacity>
      </View>

      {/* Environment & Configuration Info Card */}
      <View style={styles.card}>
        <Text style={styles.sectionHeader}>Environment Configuration</Text>

        <View style={styles.infoRow}>
          <Text style={styles.label}>Application Name:</Text>
          <Text style={styles.value}>{env.appName}</Text>
        </View>

        <View style={styles.infoRow}>
          <Text style={styles.label}>Version:</Text>
          <Text style={styles.value}>v{env.appVersion}</Text>
        </View>

        <View style={styles.infoRow}>
          <Text style={styles.label}>API Base URL:</Text>
          <Text style={[styles.value, styles.monospace]}>{env.apiUrl}</Text>
        </View>

        <View style={styles.infoRow}>
          <Text style={styles.label}>Storage Driver:</Text>
          <Text style={styles.value}>
            {tokenStorage.isSecureHardwareStorage()
              ? "expo-secure-store (Hardware Encrypted)"
              : "AsyncStorage"}
          </Text>
        </View>
      </View>

      {/* Backend API Health Probe Card */}
      <View style={styles.card}>
        <Text style={styles.sectionHeader}>Backend Connectivity Probe</Text>
        <Text style={styles.cardDescription}>
          Verify end-to-end network communication between Expo mobile and FastAPI backend.
        </Text>

        <TouchableOpacity
          style={styles.button}
          onPress={handleTestConnection}
          disabled={isLoading}
          activeOpacity={0.8}
        >
          {isLoading ? (
            <ActivityIndicator color="#ffffff" size="small" />
          ) : (
            <Text style={styles.buttonText}>Call /api/v1/health Probe</Text>
          )}
        </TouchableOpacity>

        {errorMsg && (
          <View style={styles.errorBox}>
            <Text style={styles.errorText}>Connection Error: {errorMsg}</Text>
          </View>
        )}

        {healthStatus && (
          <View style={styles.successBox}>
            <Text style={styles.successTitle}>✓ Backend Response Received</Text>
            <Text style={styles.jsonText}>{JSON.stringify(healthStatus, null, 2)}</Text>
          </View>
        )}
      </View>
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  container: {
    flex: 1,
    backgroundColor: "#f8fafc",
  },
  contentContainer: {
    padding: 16,
    gap: 16,
  },
  card: {
    backgroundColor: "#ffffff",
    borderRadius: 12,
    padding: 16,
    borderWidth: 1,
    borderColor: "#e2e8f0",
    shadowColor: "#000",
    shadowOffset: { width: 0, height: 1 },
    shadowOpacity: 0.05,
    shadowRadius: 2,
    elevation: 2,
  },
  badgeRow: {
    flexDirection: "row",
    gap: 8,
    marginBottom: 12,
  },
  envBadge: {
    backgroundColor: "#dbeafe",
    paddingHorizontal: 8,
    paddingVertical: 3,
    borderRadius: 6,
  },
  envBadgeText: {
    color: "#1e40af",
    fontSize: 10,
    fontWeight: "700",
  },
  secureBadge: {
    backgroundColor: "#dcfce7",
    paddingHorizontal: 8,
    paddingVertical: 3,
    borderRadius: 6,
  },
  secureBadgeText: {
    color: "#166534",
    fontSize: 10,
    fontWeight: "700",
  },
  title: {
    fontSize: 20,
    fontWeight: "800",
    color: "#0f172a",
    marginBottom: 4,
  },
  subtitle: {
    fontSize: 13,
    color: "#64748b",
    lineHeight: 18,
  },
  sectionHeader: {
    fontSize: 14,
    fontWeight: "700",
    color: "#1e293b",
    marginBottom: 12,
  },
  cardDescription: {
    fontSize: 12,
    color: "#64748b",
    marginBottom: 14,
    lineHeight: 16,
  },
  infoRow: {
    flexDirection: "row",
    justifyContent: "space-between",
    paddingVertical: 6,
    borderBottomWidth: StyleSheet.hairlineWidth,
    borderBottomColor: "#f1f5f9",
  },
  label: {
    fontSize: 12,
    color: "#64748b",
    fontWeight: "500",
  },
  value: {
    fontSize: 12,
    color: "#0f172a",
    fontWeight: "600",
  },
  monospace: {
    fontFamily: "monospace",
    fontSize: 11,
  },
  button: {
    backgroundColor: "#2563eb",
    paddingVertical: 12,
    borderRadius: 8,
    alignItems: "center",
    justifyContent: "center",
  },
  buttonText: {
    color: "#ffffff",
    fontSize: 13,
    fontWeight: "600",
  },
  errorBox: {
    marginTop: 12,
    padding: 10,
    backgroundColor: "#fef2f2",
    borderRadius: 6,
    borderWidth: 1,
    borderColor: "#fecaca",
  },
  errorText: {
    color: "#991b1b",
    fontSize: 11,
    fontFamily: "monospace",
  },
  successBox: {
    marginTop: 12,
    padding: 10,
    backgroundColor: "#f0fdf4",
    borderRadius: 6,
    borderWidth: 1,
    borderColor: "#bbf7d0",
  },
  successTitle: {
    color: "#166534",
    fontSize: 12,
    fontWeight: "700",
    marginBottom: 4,
  },
  jsonText: {
    fontFamily: "monospace",
    fontSize: 11,
    color: "#14532d",
  },
});
