import { createApiClient, type ApiClient } from "@lims/api-client";
import { env } from "../config/env";
import { tokenStorage } from "../security/token-storage";
import { logger } from "../utils/logger";

/**
 * Mobile-configured API Client singleton reusing '@lims/api-client'.
 * Bridges hardware-backed SecureStore with in-memory request execution.
 */
export const mobileApi: ApiClient = createApiClient({
  baseUrl: env.apiUrl,
  timeoutMs: 20000,
  getAccessToken: async () => {
    return await tokenStorage.getAccessToken();
  },
  onUnauthorized: async () => {
    logger.warn("Received 401 Unauthorized from backend. Clearing credentials.");
    await tokenStorage.clearAllTokens();
  },
});
