/**
 * Mobile Offline Storage Service for Module 7 Testing Execution.
 *
 * Persists:
 * - Active draft observations locally when offline
 * - Mutation queue for sequential background synchronization
 * - Cached template rendering schemas and laboratory metadata
 */

import * as SecureStore from "expo-secure-store";
import { logger } from "../utils/logger";

const DRAFT_PREFIX = "lims_offline_draft_";
const MUTATION_QUEUE_KEY = "lims_offline_mutation_queue";

export interface OfflineMutation {
  client_mutation_id: string;
  datasheet_id: string;
  execution_id: string;
  endpoint: string;
  method: "POST" | "PUT" | "PATCH";
  payload: any;
  created_at: string;
  retry_count: number;
  last_error?: string | null;
}

export class MobileOfflineStorage {
  private inMemoryDrafts: Map<string, any> = new Map();
  private inMemoryQueue: OfflineMutation[] = [];
  private isLoaded = false;

  private async ensureLoaded(): Promise<void> {
    if (this.isLoaded) return;
    try {
      const queueRaw = await SecureStore.getItemAsync(MUTATION_QUEUE_KEY);
      if (queueRaw) {
        this.inMemoryQueue = JSON.parse(queueRaw);
      }
      this.isLoaded = true;
    } catch (err) {
      logger.error("Failed to initialize offline mutation queue from SecureStore:", err);
      this.inMemoryQueue = [];
      this.isLoaded = true;
    }
  }

  public async saveDraft(datasheetId: string, payload: any): Promise<void> {
    await this.ensureLoaded();
    this.inMemoryDrafts.set(datasheetId, payload);
    try {
      await SecureStore.setItemAsync(
        `${DRAFT_PREFIX}${datasheetId}`,
        JSON.stringify({ payload, saved_at: new Date().toISOString() })
      );
    } catch (err) {
      logger.warn(`Could not persist draft ${datasheetId} to SecureStore, keeping in memory:`, err);
    }
  }

  public async getDraft(datasheetId: string): Promise<any | null> {
    await this.ensureLoaded();
    if (this.inMemoryDrafts.has(datasheetId)) {
      return this.inMemoryDrafts.get(datasheetId);
    }
    try {
      const raw = await SecureStore.getItemAsync(`${DRAFT_PREFIX}${datasheetId}`);
      if (raw) {
        const parsed = JSON.parse(raw);
        this.inMemoryDrafts.set(datasheetId, parsed.payload);
        return parsed.payload;
      }
    } catch (err) {
      logger.error(`Error reading draft ${datasheetId}:`, err);
    }
    return null;
  }

  public async queueMutation(mutation: OfflineMutation): Promise<void> {
    await this.ensureLoaded();
    this.inMemoryQueue.push(mutation);
    await this.persistQueue();
  }

  public async getQueuedMutations(): Promise<OfflineMutation[]> {
    await this.ensureLoaded();
    return [...this.inMemoryQueue];
  }

  public async removeMutation(clientMutationId: string): Promise<void> {
    await this.ensureLoaded();
    this.inMemoryQueue = this.inMemoryQueue.filter(
      (m) => m.client_mutation_id !== clientMutationId
    );
    await this.persistQueue();
  }

  public async updateMutationError(clientMutationId: string, errorMsg: string): Promise<void> {
    await this.ensureLoaded();
    const item = this.inMemoryQueue.find((m) => m.client_mutation_id === clientMutationId);
    if (item) {
      item.retry_count += 1;
      item.last_error = errorMsg;
      await this.persistQueue();
    }
  }

  public async clearDraft(datasheetId: string): Promise<void> {
    await this.ensureLoaded();
    this.inMemoryDrafts.delete(datasheetId);
    try {
      await SecureStore.deleteItemAsync(`${DRAFT_PREFIX}${datasheetId}`);
    } catch {
      // Ignored
    }
  }

  private async persistQueue(): Promise<void> {
    try {
      await SecureStore.setItemAsync(MUTATION_QUEUE_KEY, JSON.stringify(this.inMemoryQueue));
    } catch (err) {
      logger.error("Failed to persist offline mutation queue:", err);
    }
  }
}

export const offlineStore = new MobileOfflineStorage();
