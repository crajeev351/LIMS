import React, { useState } from "react";
import {
  ActivityIndicator,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  TouchableOpacity,
  View,
} from "react-native";
import { useRouter } from "expo-router";
import { mobileApi } from "../src/services/api";
import { tokenStorage } from "../src/security/token-storage";

interface LabLoginResult {
  access_token: string;
  refresh_token?: string;
}

export default function MobileLabLoginScreen() {
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const handleLogin = async () => {
    if (!email.trim() || !password) {
      setErrorMsg("Email and password are required.");
      return;
    }
    try {
      setIsSubmitting(true);
      setErrorMsg(null);
      const res = await mobileApi.post<LabLoginResult>("/api/v1/lab/auth/login", {
        email: email.trim(),
        password,
      });
      if (!res?.access_token) {
        throw new Error("Invalid authentication response.");
      }
      await tokenStorage.setAccessToken(res.access_token);
      if (res.refresh_token) {
        await tokenStorage.setRefreshToken(res.refresh_token);
      }
      router.replace("/billing");
    } catch (err: unknown) {
      setErrorMsg(err instanceof Error ? err.message : "Authentication failed");
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <ScrollView style={styles.container} contentContainerStyle={styles.content}>
      <View style={styles.card}>
        <Text style={styles.title}>Laboratory Staff Sign-In</Text>
        <Text style={styles.subtitle}>
          Tokens are encrypted in hardware SecureStore (never stored in plaintext).
        </Text>

        <Text style={styles.label}>Official Email</Text>
        <TextInput
          style={styles.input}
          autoCapitalize="none"
          keyboardType="email-address"
          value={email}
          onChangeText={setEmail}
          placeholder="staff@laboratory.domain"
        />

        <Text style={styles.label}>Password</Text>
        <TextInput
          style={styles.input}
          secureTextEntry
          value={password}
          onChangeText={setPassword}
          placeholder="Enter password"
        />

        {errorMsg ? <Text style={styles.error}>{errorMsg}</Text> : null}

        <TouchableOpacity
          style={styles.button}
          onPress={() => void handleLogin()}
          disabled={isSubmitting}
          activeOpacity={0.85}
        >
          {isSubmitting ? (
            <ActivityIndicator color="#ffffff" />
          ) : (
            <Text style={styles.buttonText}>Sign In Securely</Text>
          )}
        </TouchableOpacity>
      </View>
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: "#f8fafc" },
  content: { padding: 16 },
  card: {
    backgroundColor: "#ffffff",
    borderRadius: 14,
    padding: 18,
    borderWidth: 1,
    borderColor: "#e2e8f0",
  },
  title: { fontSize: 20, fontWeight: "700", color: "#0f172a" },
  subtitle: { fontSize: 12, color: "#64748b", marginTop: 4, marginBottom: 14 },
  label: { fontSize: 12, fontWeight: "700", color: "#334155", marginTop: 10, marginBottom: 4 },
  input: {
    borderWidth: 1,
    borderColor: "#cbd5e1",
    borderRadius: 10,
    paddingHorizontal: 12,
    paddingVertical: 10,
    fontSize: 14,
    backgroundColor: "#ffffff",
  },
  error: { color: "#dc2626", fontSize: 12, marginTop: 10, fontWeight: "600" },
  button: {
    backgroundColor: "#0f172a",
    borderRadius: 10,
    paddingVertical: 13,
    alignItems: "center",
    marginTop: 18,
  },
  buttonText: { color: "#ffffff", fontSize: 14, fontWeight: "700" },
});
