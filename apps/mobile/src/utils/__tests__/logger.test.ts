import { redactSensitiveData, logger } from "../logger";

describe("Mobile Logger & Redaction Utility (Level L0.8)", () => {
  describe("redactSensitiveData", () => {
    it("redacts Bearer tokens in raw strings", () => {
      const logMessage = "Request failed with header: Bearer secret_jwt_token_123456789";
      const sanitized = redactSensitiveData(logMessage);
      expect(sanitized).toBe("Request failed with header: Bearer [REDACTED_TOKEN]");
    });

    it("redacts license keys matching 16-digit patterns", () => {
      const logMessage = "Activating with license key 1234-5678-9012-3456 for lab workstation";
      const sanitized = redactSensitiveData(logMessage);
      expect(sanitized).toBe(
        "Activating with license key [REDACTED_LICENSE_KEY] for lab workstation"
      );
    });

    it("redacts sensitive fields in payload objects", () => {
      const payload = {
        userId: "usr_12345",
        password: "SuperSecretPassword123!",
        otp: "123456",
        accessToken: "jwt.token.payload",
        refreshToken: "jwt.refresh.payload",
        authorization: "Bearer secret",
        licenseKey: "1234-5678-9012-3456",
        safeMeta: "harmless-value",
      };

      const sanitized = redactSensitiveData(payload) as Record<string, unknown>;

      expect(sanitized.userId).toBe("usr_12345");
      expect(sanitized.safeMeta).toBe("harmless-value");
      expect(sanitized.password).toBe("[REDACTED]");
      expect(sanitized.otp).toBe("[REDACTED]");
      expect(sanitized.accessToken).toBe("[REDACTED]");
      expect(sanitized.refreshToken).toBe("[REDACTED]");
      expect(sanitized.authorization).toBe("[REDACTED]");
      expect(sanitized.licenseKey).toBe("[REDACTED]");
    });

    it("recursively redacts nested objects and arrays", () => {
      const nestedPayload = {
        meta: {
          requestId: "req_abc",
          user: {
            email: "tech@imperium.com",
            secret_code: "classified",
          },
        },
        items: [{ token: "abc123" }, "Header Bearer sample_token_string"],
      };

      const sanitized = redactSensitiveData(nestedPayload) as {
        meta: { requestId: string; user: { email: string; secret_code: string } };
        items: [{ token: string }, string];
      };

      expect(sanitized.meta.requestId).toBe("req_abc");
      expect(sanitized.meta.user.email).toBe("tech@imperium.com");
      expect(sanitized.meta.user.secret_code).toBe("[REDACTED]");
      expect(sanitized.items[0].token).toBe("[REDACTED]");
      expect(sanitized.items[1]).toBe("Header Bearer [REDACTED_TOKEN]");
    });

    it("handles primitives, null, and undefined cleanly", () => {
      expect(redactSensitiveData(null)).toBeNull();
      expect(redactSensitiveData(undefined)).toBeUndefined();
      expect(redactSensitiveData(42)).toBe(42);
      expect(redactSensitiveData(true)).toBe(true);
    });
  });

  describe("Logger Execution", () => {
    let consoleLogSpy: jest.SpyInstance;
    let consoleInfoSpy: jest.SpyInstance;
    let consoleWarnSpy: jest.SpyInstance;
    let consoleErrorSpy: jest.SpyInstance;

    beforeEach(() => {
      consoleLogSpy = jest.spyOn(console, "log").mockImplementation(() => {});
      consoleInfoSpy = jest.spyOn(console, "info").mockImplementation(() => {});
      consoleWarnSpy = jest.spyOn(console, "warn").mockImplementation(() => {});
      consoleErrorSpy = jest.spyOn(console, "error").mockImplementation(() => {});
    });

    afterEach(() => {
      consoleLogSpy.mockRestore();
      consoleInfoSpy.mockRestore();
      consoleWarnSpy.mockRestore();
      consoleErrorSpy.mockRestore();
    });

    it("logs sanitized info messages", () => {
      logger.info("User login attempt with Bearer token_sample", { password: "secret_pass" });
      expect(consoleInfoSpy).toHaveBeenCalledTimes(1);
      const [prefix, msg, args] = consoleInfoSpy.mock.calls[0];
      expect(prefix).toContain("[LIMS Mobile] [INFO]");
      expect(msg).toContain("Bearer [REDACTED_TOKEN]");
      expect(args.password).toBe("[REDACTED]");
    });

    it("logs sanitized warn and error messages", () => {
      logger.warn("Warning alert", { token: "token_xyz" });
      expect(consoleWarnSpy).toHaveBeenCalledTimes(1);
      expect(consoleWarnSpy.mock.calls[0][2].token).toBe("[REDACTED]");

      logger.error("Critical failure", { license_key: "9999-8888-7777-6666" });
      expect(consoleErrorSpy).toHaveBeenCalledTimes(1);
      expect(consoleErrorSpy.mock.calls[0][2].license_key).toBe("[REDACTED]");
    });
  });
});
