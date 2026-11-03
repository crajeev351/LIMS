import React from "react";
import { View, Text, StyleSheet } from "react-native";
import { useNetworkStatus } from "../hooks/use-network-status";

/**
 * Global offline alert banner. Automatically surfaces when connectivity drops.
 */
export function NetworkBanner() {
  const { isConnected, isInternetReachable } = useNetworkStatus();
  const isOffline = !isConnected || !isInternetReachable;

  if (!isOffline) {
    return null;
  }

  return (
    <View style={styles.banner} testID="network-offline-banner">
      <Text style={styles.text}>⚠️ No Internet Connection — Offline Diagnostics Mode</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  banner: {
    backgroundColor: "#b45309", // Amber-700
    paddingVertical: 8,
    paddingHorizontal: 16,
    alignItems: "center",
    justifyContent: "center",
    zIndex: 9999,
  },
  text: {
    color: "#ffffff",
    fontSize: 12,
    fontWeight: "600",
  },
});
