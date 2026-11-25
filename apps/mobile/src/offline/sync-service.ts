/**
 * Mobile Background Synchronization Service for Module 7 Testing Execution.
 *
 * Flushes offline mutation queues sequentially, manages idempotency tokens,
 * and handles optimistic concurrency conflict detection (HTTP 409).
 */

import { mobileApi } from "../services/api";
import { logger } from "../utils/logger";
import { offlineStore } from "./storage";

export interface SyncResult {
  syncedCount: number;
  failedCount: number;
  conflicts: Array<{
    mutationId: string;
    datasheetId: string;
    serverMessage: string;
  }>;
}

export class MobileSyncService {
  private isSyncing = false;

  public async syncQueue(): Promise<SyncResult> {
    if (this.isSyncing) {
      logger.info("Sync already in progress. Skipping concurrent run.");
      return { syncedCount: 0, failedCount: 0, conflicts: [] };
    }

    this.isSyncing = true;
    const result: SyncResult = {
      syncedCount: 0,
      failedCount: 0,
      conflicts: [],
    };

    try {
      const queue = await offlineStore.getQueuedMutations();
      if (queue.length === 0) {
        logger.info("Offline mutation queue is empty.");
        return result;
      }

      logger.info(`Starting synchronization of ${queue.length} offline mutations...`);

      for (const mutation of queue) {
        try {
          if (mutation.method === "POST") {
            await mobileApi.post(mutation.endpoint, mutation.payload);
          } else if (mutation.method === "PUT") {
            await mobileApi.put(mutation.endpoint, mutation.payload);
          } else if (mutation.method === "PATCH") {
            await mobileApi.patch(mutation.endpoint, mutation.payload);
          }

          // Successfully synchronized
          await offlineStore.removeMutation(mutation.client_mutation_id);
          result.syncedCount += 1;
          logger.info(`Synchronized mutation ${mutation.client_mutation_id} successfully.`);
        } catch (err: any) {
          const errMsg = err instanceof Error ? err.message : String(err);
          const isConflict =
            err?.status === 409 || errMsg.includes("conflict") || errMsg.includes("newer version");

          if (isConflict) {
            result.conflicts.push({
              mutationId: mutation.client_mutation_id,
              datasheetId: mutation.datasheet_id,
              serverMessage: errMsg,
            });
            logger.warn(
              `Concurrency conflict detected on mutation ${mutation.client_mutation_id}:`,
              errMsg
            );
          } else {
            result.failedCount += 1;
            logger.error(`Failed to synchronize mutation ${mutation.client_mutation_id}:`, errMsg);
          }

          await offlineStore.updateMutationError(mutation.client_mutation_id, errMsg);
        }
      }
    } finally {
      this.isSyncing = false;
    }

    return result;
  }
}

export const syncService = new MobileSyncService();
