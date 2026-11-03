import type { ConfigContext, ExpoConfig } from "expo/config";

export interface AppExtraConfig {
  apiUrl: string;
  environment: "development" | "staging" | "production";
  appName: string;
  appVersion: string;
}

export default ({ config }: ConfigContext): ExpoConfig => {
  const appEnv = (process.env.APP_ENV || "development") as "development" | "staging" | "production";

  const apiUrls: Record<"development" | "staging" | "production", string> = {
    development: process.env.API_URL || "http://10.0.2.2:8001", // Android loopback default; iOS/web override via env
    staging: "https://staging-api.imperiumofficial.in",
    production: "https://api.imperiumofficial.in",
  };

  return {
    ...config,
    name: appEnv === "production" ? "Imperium LIMS" : `Imperium LIMS (${appEnv})`,
    slug: "lims-mobile",
    version: "0.1.0",
    orientation: "portrait",
    icon: "./assets/icon.png",
    scheme: "limsmobile",
    userInterfaceStyle: "automatic",
    splash: {
      image: "./assets/splash.png",
      resizeMode: "contain",
      backgroundColor: "#0f172a",
    },
    assetBundlePatterns: ["**/*"],
    ios: {
      supportsTablet: true,
      bundleIdentifier: "in.imperiumofficial.lims.mobile",
    },
    android: {
      adaptiveIcon: {
        foregroundImage: "./assets/adaptive-icon.png",
        backgroundColor: "#0f172a",
      },
      package: "in.imperiumofficial.lims.mobile",
    },
    web: {
      favicon: "./assets/favicon.png",
      bundler: "metro",
    },
    plugins: ["expo-router", "expo-secure-store"],
    experiments: {
      typedRoutes: true,
    },
    extra: {
      apiUrl: apiUrls[appEnv],
      environment: appEnv,
      appName: "Imperium LIMS Mobile Technician",
      appVersion: "0.1.0",
    } satisfies AppExtraConfig,
  };
};
