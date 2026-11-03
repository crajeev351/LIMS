import * as SecureStore from "expo-secure-store";
import { SecureTokenStorage, ACCESS_TOKEN_KEY, REFRESH_TOKEN_KEY } from "../token-storage";

// Mock expo-secure-store
jest.mock("expo-secure-store", () => ({
  WHEN_UNLOCKED_THIS_DEVICE_ONLY: 1,
  getItemAsync: jest.fn(),
  setItemAsync: jest.fn(),
  deleteItemAsync: jest.fn(),
}));

describe("SecureTokenStorage (Level L0.8 Security Invariants)", () => {
  let storage: SecureTokenStorage;

  beforeEach(() => {
    jest.clearAllMocks();
    storage = new SecureTokenStorage();
  });

  it("verifies hardware-backed storage driver is active and not AsyncStorage", () => {
    expect(storage.isSecureHardwareStorage()).toBe(true);
  });

  describe("Access Token Handling", () => {
    it("stores access token in expo-secure-store with hardware keychain security option", async () => {
      const mockToken = "jwt_access_token_sample_12345";
      await storage.setAccessToken(mockToken);

      expect(SecureStore.setItemAsync).toHaveBeenCalledTimes(1);
      expect(SecureStore.setItemAsync).toHaveBeenCalledWith(
        ACCESS_TOKEN_KEY,
        mockToken,
        expect.objectContaining({
          keychainAccessible: SecureStore.WHEN_UNLOCKED_THIS_DEVICE_ONLY,
        })
      );
    });

    it("retrieves access token from SecureStore and caches in-memory for zero repeated keychain latency", async () => {
      const mockToken = "jwt_access_token_sample_12345";
      (SecureStore.getItemAsync as jest.Mock).mockResolvedValueOnce(mockToken);

      // First fetch: hits SecureStore
      const token1 = await storage.getAccessToken();
      expect(token1).toBe(mockToken);
      expect(SecureStore.getItemAsync).toHaveBeenCalledTimes(1);

      // Second fetch: served from in-memory cache
      const token2 = await storage.getAccessToken();
      expect(token2).toBe(mockToken);
      expect(SecureStore.getItemAsync).toHaveBeenCalledTimes(1); // Not called again
    });

    it("clears access token from both in-memory cache and SecureStore", async () => {
      await storage.setAccessToken("token_to_delete");
      await storage.clearAccessToken();

      expect(SecureStore.deleteItemAsync).toHaveBeenCalledWith(
        ACCESS_TOKEN_KEY,
        expect.objectContaining({
          keychainAccessible: SecureStore.WHEN_UNLOCKED_THIS_DEVICE_ONLY,
        })
      );

      (SecureStore.getItemAsync as jest.Mock).mockResolvedValueOnce(null);
      const token = await storage.getAccessToken();
      expect(token).toBeNull();
    });
  });

  describe("Refresh Token Handling", () => {
    it("stores refresh token in expo-secure-store", async () => {
      const mockRefreshToken = "jwt_refresh_token_sample_67890";
      await storage.setRefreshToken(mockRefreshToken);

      expect(SecureStore.setItemAsync).toHaveBeenCalledWith(
        REFRESH_TOKEN_KEY,
        mockRefreshToken,
        expect.objectContaining({
          keychainAccessible: SecureStore.WHEN_UNLOCKED_THIS_DEVICE_ONLY,
        })
      );
    });

    it("retrieves refresh token from expo-secure-store", async () => {
      const mockRefreshToken = "jwt_refresh_token_sample_67890";
      (SecureStore.getItemAsync as jest.Mock).mockResolvedValueOnce(mockRefreshToken);

      const token = await storage.getRefreshToken();
      expect(token).toBe(mockRefreshToken);
      expect(SecureStore.getItemAsync).toHaveBeenCalledWith(REFRESH_TOKEN_KEY, expect.any(Object));
    });
  });

  describe("Full Credential Flush", () => {
    it("clears both access and refresh tokens on logout or 401 unauthorized", async () => {
      await storage.clearAllTokens();

      expect(SecureStore.deleteItemAsync).toHaveBeenCalledWith(
        ACCESS_TOKEN_KEY,
        expect.any(Object)
      );
      expect(SecureStore.deleteItemAsync).toHaveBeenCalledWith(
        REFRESH_TOKEN_KEY,
        expect.any(Object)
      );
    });
  });
});
