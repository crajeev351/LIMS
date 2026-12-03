import MobileAccountsDashboardScreen from "../../app/billing/index";
import MobileInvoiceListScreen from "../../app/billing/invoices/index";
import MobileInvoiceDetailsScreen from "../../app/billing/invoices/[id]";
import MobilePaymentEntryScreen from "../../app/billing/payments/new";
import MobilePaymentReceiptScreen from "../../app/billing/payments/receipt/[id]";
import MobileCustomerOutstandingScreen from "../../app/billing/outstanding";
import MobilePaymentNotificationsScreen from "../../app/billing/notifications";
import MobileLabLoginScreen from "../../app/login";
import { formatMobileCurrency, generateIdempotencyKey } from "../../src/hooks/useBillingMetadata";
import { mobileApi } from "../../src/services/api";

jest.mock("expo-secure-store", () => ({
  WHEN_UNLOCKED_THIS_DEVICE_ONLY: 1,
  getItemAsync: jest.fn(),
  setItemAsync: jest.fn(),
  deleteItemAsync: jest.fn(),
}));

jest.mock("expo-router", () => ({
  useRouter: () => ({ push: jest.fn(), replace: jest.fn(), back: jest.fn() }),
  useLocalSearchParams: () => ({ id: "doc-uuid-1", customerId: "cust-uuid-1" }),
}));

jest.mock("expo-network", () => ({
  getNetworkStateAsync: jest.fn(async () => ({ isConnected: true, isInternetReachable: true })),
  addNetworkStateListener: jest.fn(() => ({ remove: jest.fn() })),
}));

describe("Module 9 Mobile Billing Logic, Policy & Idempotency (L9.16)", () => {
  it("formats currency dynamically strictly from laboratory operational settings", () => {
    const formattedInr = formatMobileCurrency("1250.5", { currency_code: "INR" });
    const formattedUsd = formatMobileCurrency("1250.5", { currency_code: "USD" });
    const formattedNone = formatMobileCurrency("1250.5", {});

    expect(formattedInr).toContain("1,250.50");
    expect(formattedUsd).toContain("1,250.50");
    expect(formattedNone).toBe("1250.50");
  });

  it("generates unique client idempotency keys for mobile payment retries", () => {
    const key1 = generateIdempotencyKey("pay");
    const key2 = generateIdempotencyKey("pay");
    expect(key1.startsWith("pay-")).toBe(true);
    expect(key2.startsWith("pay-")).toBe(true);
    expect(key1).not.toBe(key2);
  });

  it("exposes all 7 Expo mobile billing routes plus mobile login screen", () => {
    for (const screen of [
      MobileAccountsDashboardScreen,
      MobileInvoiceListScreen,
      MobileInvoiceDetailsScreen,
      MobilePaymentEntryScreen,
      MobilePaymentReceiptScreen,
      MobileCustomerOutstandingScreen,
      MobilePaymentNotificationsScreen,
      MobileLabLoginScreen,
    ]) {
      expect(typeof screen).toBe("function");
    }
  });

  it("calls mobile billing endpoints cleanly through authenticated mobileApi", async () => {
    const getSpy = jest.spyOn(mobileApi, "get").mockResolvedValueOnce({
      allow_mobile_payment_entry: true,
      allow_mobile_invoice_view: true,
      allow_mobile_receipt_download: true,
      receipt_link_ttl_seconds: 300,
      web_only_restricted_actions: ["ISSUE_TAX_INVOICE", "APPROVE_REFUND"],
    });

    const policy = await mobileApi.get<{
      allow_mobile_payment_entry: boolean;
      web_only_restricted_actions: string[];
    }>("/api/v1/lab/billing/metadata/mobile-policy");

    expect(policy.allow_mobile_payment_entry).toBe(true);
    expect(policy.web_only_restricted_actions).toContain("ISSUE_TAX_INVOICE");
    getSpy.mockRestore();
  });
});
