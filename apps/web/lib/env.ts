import { z } from "zod";

/**
 * Client and server environment configuration schema.
 * Enforces that only safe 'NEXT_PUBLIC_' variables are accessed by the frontend runtime.
 */
const envSchema = z.object({
  NEXT_PUBLIC_API_URL: z
    .string()
    .url("NEXT_PUBLIC_API_URL must be a valid URL")
    .default("http://localhost:8001"),
  NEXT_PUBLIC_APP_ENV: z.enum(["development", "staging", "production"]).default("development"),
  NEXT_PUBLIC_APP_NAME: z.string().default("Imperium LIMS"),
  NEXT_PUBLIC_SENTRY_DSN: z.string().optional().default(""),
});

export type Env = z.infer<typeof envSchema>;

function validateEnv(): Env {
  const parsed = envSchema.safeParse({
    NEXT_PUBLIC_API_URL: process.env.NEXT_PUBLIC_API_URL,
    NEXT_PUBLIC_APP_ENV: process.env.NEXT_PUBLIC_APP_ENV,
    NEXT_PUBLIC_APP_NAME: process.env.NEXT_PUBLIC_APP_NAME,
    NEXT_PUBLIC_SENTRY_DSN: process.env.NEXT_PUBLIC_SENTRY_DSN,
  });

  if (!parsed.success) {
    const formatted = parsed.error.format();
    throw new Error(
      `[Env Validation Error] Invalid frontend environment configuration: ${JSON.stringify(
        formatted,
        null,
        2
      )}`
    );
  }

  return parsed.data;
}

export const env = validateEnv();
