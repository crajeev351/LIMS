import Constants from "expo-constants";
import type { AppExtraConfig } from "../../app.config";

/**
 * Validates and provides typed access to active runtime environment configuration.
 */
export function getAppConfig(): AppExtraConfig {
  const extra = Constants.expoConfig?.extra as AppExtraConfig | undefined;

  return {
    apiUrl: extra?.apiUrl || "http://10.0.2.2:8001",
    environment: extra?.environment || "development",
    appName: extra?.appName || "Imperium LIMS Mobile Technician",
    appVersion: extra?.appVersion || "0.1.0",
  };
}

export const env = getAppConfig();
