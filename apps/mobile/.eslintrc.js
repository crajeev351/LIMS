/* eslint-disable @typescript-eslint/no-require-imports */
const baseConfig = require("@lims/config/eslint/base.js");

module.exports = {
  ...baseConfig,
  globals: {
    ...baseConfig.globals,
    __DEV__: "readonly",
  },
  rules: {
    ...baseConfig.rules,
    "no-restricted-imports": [
      "error",
      {
        paths: [
          {
            name: "@react-native-async-storage/async-storage",
            message:
              "Tokens and sensitive data must NEVER be stored in AsyncStorage. Use expo-secure-store via SecureTokenStorage instead.",
          },
        ],
      },
    ],
  },
  overrides: [
    {
      files: ["*.js"],
      rules: {
        "@typescript-eslint/no-require-imports": "off",
      },
    },
  ],
};
