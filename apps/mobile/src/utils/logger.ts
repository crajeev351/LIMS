/**
 * Enterprise Mobile Logging Utility with automated credential and token redaction.
 */

const SENSITIVE_KEY_PATTERNS = [
  /password/i,
  /secret/i,
  /token/i,
  /authorization/i,
  /license[_-]?key/i,
  /\botp\b/i,
  /access[_-]?token/i,
  /refresh[_-]?token/i,
];

const BEARER_TOKEN_REGEX = /(Bearer\s+)[A-Za-z0-9\-._~+/]+=*/gi;
const LICENSE_KEY_REGEX = /\b\d{4}[ -]?\d{4}[ -]?\d{4}[ -]?\d{4}\b/g;

/**
 * Recursively redacts sensitive keys and values from arbitrary log payloads.
 */
export function redactSensitiveData(data: unknown): unknown {
  if (data === null || data === undefined) {
    return data;
  }

  if (typeof data === "string") {
    let sanitized = data.replace(BEARER_TOKEN_REGEX, "$1[REDACTED_TOKEN]");
    sanitized = sanitized.replace(LICENSE_KEY_REGEX, "[REDACTED_LICENSE_KEY]");
    return sanitized;
  }

  if (Array.isArray(data)) {
    return data.map((item) => redactSensitiveData(item));
  }

  if (typeof data === "object") {
    const sanitizedObj: Record<string, unknown> = {};
    for (const [key, value] of Object.entries(data as Record<string, unknown>)) {
      if (SENSITIVE_KEY_PATTERNS.some((pattern) => pattern.test(key))) {
        sanitizedObj[key] = "[REDACTED]";
      } else {
        sanitizedObj[key] = redactSensitiveData(value);
      }
    }
    return sanitizedObj;
  }

  return data;
}

export type LogLevel = "DEBUG" | "INFO" | "WARN" | "ERROR";

class MobileLogger {
  private formatPrefix(level: LogLevel): string {
    const timestamp = new Date().toISOString();
    return `[${timestamp}] [LIMS Mobile] [${level}]`;
  }

  public debug(message: string, ...args: unknown[]): void {
    if (__DEV__) {
      const sanitizedArgs = args.map(redactSensitiveData);
      // eslint-disable-next-line no-console
      console.log(this.formatPrefix("DEBUG"), redactSensitiveData(message), ...sanitizedArgs);
    }
  }

  public info(message: string, ...args: unknown[]): void {
    const sanitizedArgs = args.map(redactSensitiveData);
    // eslint-disable-next-line no-console
    console.info(this.formatPrefix("INFO"), redactSensitiveData(message), ...sanitizedArgs);
  }

  public warn(message: string, ...args: unknown[]): void {
    const sanitizedArgs = args.map(redactSensitiveData);
    // eslint-disable-next-line no-console
    console.warn(this.formatPrefix("WARN"), redactSensitiveData(message), ...sanitizedArgs);
  }

  public error(message: string, ...args: unknown[]): void {
    const sanitizedArgs = args.map(redactSensitiveData);
    // eslint-disable-next-line no-console
    console.error(this.formatPrefix("ERROR"), redactSensitiveData(message), ...sanitizedArgs);
  }
}

export const logger = new MobileLogger();
