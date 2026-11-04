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
export type PaymentStatus = "PENDING" | "PAID" | "PARTIALLY_PAID" | "FAILED" | "REFUNDED";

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

// ---------------------------------------------------------------------------
// Dashboard Types (Level L1.11)
// ---------------------------------------------------------------------------

export interface RecentActivityItem {
  id: string;
  action: string;
  description: string;
  created_at: string;
  actor_type: string;
  laboratory_name?: string | null;
  metadata?: Record<string, unknown> | null;
}

export interface SuperAdminDashboardStats {
  total_laboratories: number;
  active_licenses: number;
  expiring_soon: number;
  payments_pending_count: number;
  outstanding_amount: string;
  recent_activity: RecentActivityItem[];
  cached_at: string;
}

// ---------------------------------------------------------------------------
// Authentication & User Session Types (Level L1.11)
// ---------------------------------------------------------------------------

export interface PlatformAdminUser {
  id: string;
  email: string;
  fullName: string;
  role: string;
  permissions?: string[];
  isActive: boolean;
  isMfaEnabled?: boolean;
}

export interface LabUserIdentity {
  id: string;
  email: string;
  fullName: string;
  role: string;
  laboratoryId: string;
  tenantId: string;
  laboratoryName?: string;
}

export interface SuperAdminLoginResponse {
  mfa_required: boolean;
  mfa_token?: string;
  access_token?: string;
  refresh_token?: string;
  token_type?: string;
  expires_in?: number;
  user?: PlatformAdminUser;
}

export interface LabLoginResponse {
  access_token: string;
  refresh_token: string;
  token_type: string;
  is_active: boolean;
  laboratory_status: LaboratoryStatus;
  subscription_status: SubscriptionStatus;
  user: LabUserIdentity;
}

export interface LabMeResponse {
  user: LabUserIdentity;
  laboratory: {
    id: string;
    name: string;
    status: LaboratoryStatus;
    official_email: string;
  };
  tenant: {
    id: string;
    slug: string;
    is_active: boolean;
  };
  subscription: {
    id: string;
    status: SubscriptionStatus;
    is_active: boolean;
    end_date?: string | null;
    plan_name?: string;
  };
}
