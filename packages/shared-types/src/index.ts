/**
 * Shared domain type declarations and API contract envelopes for Imperium LIMS.
 */

export type EntityId = string;

export interface BaseEntity {
  id: EntityId;
  createdAt: string;
  updatedAt: string;
}

export type LaboratoryStatus = "ACTIVE" | "SUSPENDED" | "PENDING_ACTIVATION";
export type SubscriptionStatus = "ACTIVE" | "EXPIRED" | "PENDING_ACTIVATION";
export type LicenseStatus = "GENERATED" | "SENT" | "REDEEMED" | "EXPIRED" | "REVOKED";

// Standard API Error Envelope (aligned with apps/api/app/core/exceptions.py)
export interface ApiErrorDetail {
  loc?: (string | number)[];
  msg: string;
  type?: string;
  [key: string]: unknown;
}

export interface ApiErrorEnvelope {
  error: {
    code: string;
    message: string;
    details?: ApiErrorDetail[] | Record<string, unknown> | null;
    request_id?: string;
  };
}

export interface ApiHealthResponse {
  status: string;
  version?: string;
  environment?: string;
  services?: Record<string, string>;
}
