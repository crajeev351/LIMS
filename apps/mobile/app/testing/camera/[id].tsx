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

interface AttachmentItem {
  id: string;
  file_name: string;
  file_size_bytes: number;
  sha256_hash: string;
  attachment_type: string;
  caption?: string | null;
  created_at: string;
}

export default function MobileCameraScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();

  const [attachments, setAttachments] = useState<AttachmentItem[]>([]);
  const [caption, setCaption] = useState("");
  const [isLoading, setIsLoading] = useState(true);
  const [isUploading, setIsUploading] = useState(false);

  const loadAttachments = async () => {
    try {
      setIsLoading(true);
      const res = await mobileApi.get<AttachmentItem[]>(`/api/v1/lab/executions/${id}/attachments`);
      setAttachments(res);
    } catch (err: unknown) {
      Alert.alert("Error", err instanceof Error ? err.message : "Failed to load evidence");
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    if (id) loadAttachments();
  }, [id]);

  const handleSimulateCapture = async () => {
    try {
      setIsUploading(true);
      // In mobile environment, upload simulated evidence bytes or photo file
      const formData = new FormData();
      const mockFile = {
        uri: "file:///mock/specimen_fracture.jpg",
        name: `evidence_${Date.now()}.jpg`,
        type: "image/jpeg",
      } as any;

      formData.append("file", mockFile);
      formData.append("caption", caption || "Technician mobile visual inspection");
      formData.append("attachment_type", "EVIDENCE_PHOTO");

      await mobileApi.post(`/api/v1/lab/executions/${id}/attachments`, formData, {
        headers: { "Content-Type": "multipart/form-data" },
      });

      Alert.alert("Success", "Evidence photo uploaded with SHA-256 integrity hash.");
      setCaption("");
      loadAttachments();
    } catch (err: unknown) {
      Alert.alert("Upload Failed", err instanceof Error ? err.message : "Error uploading evidence");
    } finally {
      setIsUploading(false);
    }
  };

  if (isLoading) {
    return (
      <View style={styles.center}>
        <ActivityIndicator size="large" color="#0891b2" />
      </View>
    );
  }

  return (
    <ScrollView style={styles.container} contentContainerStyle={styles.contentContainer}>
      <View style={styles.card}>
        <Text style={styles.title}>Visual Evidence & Photo Ingestion</Text>
        <Text style={styles.subtext}>
          ISO/IEC 17025 specimen fracture / rupture condition documentation.
        </Text>

        <TextInput
          style={styles.textInput}
          placeholder="Caption / Notes (e.g. Rupture at neck)..."
          value={caption}
          onChangeText={setCaption}
        />

        <TouchableOpacity
          style={[styles.btn, styles.btnCapture]}
          onPress={handleSimulateCapture}
          disabled={isUploading}
        >
          <Text style={styles.btnText}>
            {isUploading ? "Uploading..." : "📷 Capture & Upload Evidence"}
          </Text>
        </TouchableOpacity>
      </View>

      <View style={styles.sectionHeader}>
        <Text style={styles.sectionTitle}>Recorded Evidence Files ({attachments.length})</Text>
      </View>

      {attachments.map((att) => (
        <View key={att.id} style={styles.card}>
          <Text style={styles.itemTitle}>{att.file_name}</Text>
          <Text style={styles.subtext}>
            {(att.file_size_bytes / 1024).toFixed(1)} KB &bull; {att.attachment_type}
          </Text>
          {att.caption && <Text style={styles.captionText}>&ldquo;{att.caption}&rdquo;</Text>}
          <Text style={styles.hashText}>SHA-256: {att.sha256_hash.slice(0, 16)}...</Text>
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
  btnCapture: { backgroundColor: "#0891b2" },
  btnText: { color: "#ffffff", fontWeight: "bold", fontSize: 12 },
  captionText: { fontSize: 11, color: "#334155", fontStyle: "italic", marginTop: 4 },
  hashText: { fontSize: 10, fontFamily: "monospace", color: "#94a3b8", marginTop: 4 },
});
