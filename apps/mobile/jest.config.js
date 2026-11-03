module.exports = {
  preset: "jest-expo",
  testMatch: ["**/__tests__/**/*.test.[jt]s?(x)"],
  transformIgnorePatterns: [
    "node_modules[\\/](?!(?:.*?[\\/])?((?:jest-)?react-native.*|@react-native.*|expo.*|@expo.*|@lims.*)[\\/])",
  ],
};
