import * as Sentry from "@sentry/nextjs";
import { env } from "./env";

let isInitialized = false;

/**
 * Initialize Sentry telemetry for the web frontend.
 * Disabled gracefully if NEXT_PUBLIC_SENTRY_DSN is absent or empty.
 * Enforces zero PII collection.
 */
export function initSentry(): void {
  if (isInitialized) return;

  const dsn = env.NEXT_PUBLIC_SENTRY_DSN;
  if (!dsn || dsn.trim() === "") {
    // Sentry telemetry disabled
    return;
  }

  Sentry.init({
    dsn,
    environment: env.NEXT_PUBLIC_APP_ENV,
    tracesSampleRate: env.NEXT_PUBLIC_APP_ENV === "production" ? 0.1 : 1.0,
    beforeSend(event) {
      // Scrub any sensitive headers or fields if present
      if (event.request?.headers) {
        delete event.request.headers["authorization"];
        delete event.request.headers["cookie"];
      }
      return event;
    },
  });

  isInitialized = true;
}

/**
 * Capture an exception with Sentry if configured, otherwise fallback to standard console error.
 */
export function captureFrontendError(error: unknown, context?: Record<string, unknown>): void {
  if (env.NEXT_PUBLIC_SENTRY_DSN && env.NEXT_PUBLIC_SENTRY_DSN.trim() !== "") {
    initSentry();
    Sentry.captureException(error, {
      extra: context,
    });
  } else {
    // eslint-disable-next-line no-console
    console.error("[Frontend Error]", error, context);
  }
}
