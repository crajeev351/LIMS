import { useState, useEffect, useCallback } from "react";
import * as Network from "expo-network";

export interface NetworkStatus {
  isConnected: boolean;
  isInternetReachable: boolean;
  type: Network.NetworkStateType;
  refresh: () => Promise<void>;
}

/**
 * Hook to detect and monitor device connectivity and internet reachability.
 */
export function useNetworkStatus(): NetworkStatus {
  const [status, setStatus] = useState<Omit<NetworkStatus, "refresh">>({
    isConnected: true,
    isInternetReachable: true,
    type: Network.NetworkStateType.UNKNOWN,
  });

  const checkConnection = useCallback(async () => {
    try {
      const state = await Network.getNetworkStateAsync();
      setStatus({
        isConnected: Boolean(state.isConnected),
        isInternetReachable: Boolean(state.isInternetReachable ?? state.isConnected),
        type: state.type ?? Network.NetworkStateType.UNKNOWN,
      });
    } catch {
      // In case network lookup fails (e.g. airplane mode)
      setStatus({
        isConnected: false,
        isInternetReachable: false,
        type: Network.NetworkStateType.NONE,
      });
    }
  }, []);

  useEffect(() => {
    checkConnection();
    // Periodic poll every 5 seconds to catch transitions on mobile
    const interval = setInterval(checkConnection, 5000);
    return () => clearInterval(interval);
  }, [checkConnection]);

  return {
    ...status,
    refresh: checkConnection,
  };
}
