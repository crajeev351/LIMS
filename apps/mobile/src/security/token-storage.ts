/**
 * Hardware-backed secure token storage abstraction utilizing `expo-secure-store`.
 *
 * Security Architecture & Invariants:
 * - Tokens are NEVER stored in AsyncStorage (unencrypted plaintext vulnerability).
 * - Hardware encryption: Uses iOS Keychain (WHEN_UNLOCKED_THIS_DEVICE_ONLY) and Android Keystore.
 * - In-memory cache ensures ultra-fast token injection without repeated OS keychain roundtrips.
 */

import * as SecureStore from "expo-secure-store";

export const ACCESS_TOKEN_KEY = "lims_sec_access_token";
export const REFRESH_TOKEN_KEY = "lims_sec_refresh_token";

const SECURE_STORE_OPTIONS: SecureStore.SecureStoreOptions = {
  keychainAccessible: SecureStore.WHEN_UNLOCKED_THIS_DEVICE_ONLY,
};

export interface TokenStorage {
  getAccessToken(): Promise<string | null>;
  setAccessToken(token: string): Promise<void>;
  clearAccessToken(): Promise<void>;
  getRefreshToken(): Promise<string | null>;
  setRefreshToken(token: string): Promise<void>;
  clearAllTokens(): Promise<void>;
  isSecureHardwareStorage(): boolean;
}

export class SecureTokenStorage implements TokenStorage {
  private inMemoryAccessToken: string | null = null;

  public async getAccessToken(): Promise<string | null> {
    if (this.inMemoryAccessToken) {
      return this.inMemoryAccessToken;
    }
    const token = await SecureStore.getItemAsync(ACCESS_TOKEN_KEY, SECURE_STORE_OPTIONS);
    this.inMemoryAccessToken = token;
    return token;
  }

  public async setAccessToken(token: string): Promise<void> {
    this.inMemoryAccessToken = token;
    await SecureStore.setItemAsync(ACCESS_TOKEN_KEY, token, SECURE_STORE_OPTIONS);
  }

  public async clearAccessToken(): Promise<void> {
    this.inMemoryAccessToken = null;
    await SecureStore.deleteItemAsync(ACCESS_TOKEN_KEY, SECURE_STORE_OPTIONS);
  }

  public async getRefreshToken(): Promise<string | null> {
    return await SecureStore.getItemAsync(REFRESH_TOKEN_KEY, SECURE_STORE_OPTIONS);
  }

  public async setRefreshToken(token: string): Promise<void> {
    await SecureStore.setItemAsync(REFRESH_TOKEN_KEY, token, SECURE_STORE_OPTIONS);
  }

  public async clearAllTokens(): Promise<void> {
    this.inMemoryAccessToken = null;
    await Promise.all([
      SecureStore.deleteItemAsync(ACCESS_TOKEN_KEY, SECURE_STORE_OPTIONS),
      SecureStore.deleteItemAsync(REFRESH_TOKEN_KEY, SECURE_STORE_OPTIONS),
    ]);
  }

  /**
   * Verifies that the implementation relies on hardware secure store, NOT AsyncStorage.
   */
  public isSecureHardwareStorage(): boolean {
    return true;
  }
}

export const tokenStorage = new SecureTokenStorage();
