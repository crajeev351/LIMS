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

// ---------------------------------------------------------------------------
// Super Admin Domain Models & List Envelopes (Level L1.12)
// ---------------------------------------------------------------------------

export interface PaginatedResult<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export interface LaboratoryTypeLookup {
  id: string;
  name: string;
  code: string;
  description?: string;
}

export interface SubscriptionDurationLookup {
  id: string;
  name: string;
  duration_months: number;
  discount_percent: string;
}

export interface SubscriptionPlanLookup {
  id: string;
  name: string;
  code: string;
  base_price_monthly: string;
  description?: string;
  features?: string[];
}

export interface LabContactSummary {
  id: string;
  full_name: string;
  email: string;
  phone: string;
  designation?: string | null;
  is_primary: boolean;
}

export interface SubscriptionSummary {
  id: string;
  plan_id: string;
  plan_name?: string | null;
  plan_code?: string | null;
  duration_option_id: string;
  duration_name?: string | null;
  status: string;
  start_date?: string | null;
  end_date?: string | null;
  activation_deadline: string;
  is_trial: boolean;
  internal_notes?: string | null;
}

export interface TransactionSummary {
  id: string;
  transaction_type: string;
  amount: string;
  tax_amount: string;
  discount_amount: string;
  total_amount: string;
  currency: string;
  payment_status: string;
  payment_method?: string | null;
  payment_reference?: string | null;
  payment_date?: string | null;
  created_at: string;
}

export interface LaboratoryListItem {
  id: string;
  name: string;
  legal_name: string;
  lab_type_id: string;
  lab_type?: LaboratoryTypeLookup | null;
  gst_number?: string | null;
  pan_number?: string | null;
  contact_number: string;
  official_email: string;
  website?: string | null;
  address_line1: string;
  address_line2?: string | null;
  city: string;
  state: string;
  pincode: string;
  country: string;
  status: LaboratoryStatus;
  suspended_at?: string | null;
  suspended_reason?: string | null;
  internal_notes?: string | null;
  tenant?: { id: string; slug: string; is_active: boolean } | null;
  primary_contact?: LabContactSummary | null;
  subscription?: SubscriptionSummary | null;
  latest_transaction?: TransactionSummary | null;
  created_at: string;
  updated_at: string;
}

export interface LaboratoryDetail extends LaboratoryListItem {
  licenses?: LicenseListItem[];
  transactions?: TransactionSummary[];
  events?: {
    id: string;
    event_type: string;
    description: string;
    actor_id?: string;
    actor_email?: string;
    created_at: string;
  }[];
}

export interface CreateLaboratoryInput {
  name: string;
  legal_name: string;
  lab_type_id: string;
  gst_number?: string | null;
  pan_number?: string | null;
  contact_number: string;
  official_email: string;
  website?: string | null;
  address_line1: string;
  address_line2?: string | null;
  city: string;
  state: string;
  pincode: string;
  country?: string;
  admin_name: string;
  admin_designation?: string | null;
  admin_email: string;
  admin_phone: string;
  plan_id: string;
  duration_option_id: string;
  custom_duration_days?: number | null;
  base_amount?: string | null;
  discount_amount?: string | null;
  discount_percent?: string | null;
  gst_rate_percent?: string;
  payment_status?: string;
  payment_method?: string | null;
  payment_reference?: string | null;
  payment_date?: string | null;
  activation_deadline?: string | null;
  internal_notes?: string | null;
}

export interface UpdateLaboratoryInput {
  name?: string;
  legal_name?: string;
  contact_number?: string;
  official_email?: string;
  website?: string | null;
  address_line1?: string;
  address_line2?: string | null;
  city?: string;
  state?: string;
  pincode?: string;
  internal_notes?: string | null;
}

export interface LicenseListItem {
  id: string;
  laboratory_id: string;
  laboratory_name?: string;
  tenant_id: string;
  subscription_id: string;
  registered_email: string;
  status: LicenseStatus;
  issued_at: string;
  expires_at: string;
  redeemed_at?: string | null;
  created_at: string;
}

export interface IssueLicenseResponse {
  license_id: string;
  laboratory_id: string;
  tenant_id: string;
  subscription_id: string;
  registered_email: string;
  status: string;
  issued_at: string;
  expires_at: string;
  raw_key?: string | null;
  formatted_key?: string | null;
  email_queued: boolean;
  message: string;
}

export interface SubscriptionListItem {
  id: string;
  laboratory_id: string;
  laboratory_name?: string;
  plan_id: string;
  plan_name?: string | null;
  duration_name?: string | null;
  status: string;
  start_date?: string | null;
  end_date?: string | null;
  activation_deadline: string;
  is_trial: boolean;
  internal_notes?: string | null;
  created_at: string;
}

export interface SubscriptionDetail extends SubscriptionListItem {
  transactions?: TransactionSummary[];
  events?: {
    id: string;
    event_type: string;
    event_name?: string;
    description: string;
    actor_id?: string;
    created_at: string;
  }[];
}

export interface PaymentListItem {
  id: string;
  subscription_id: string;
  laboratory_id?: string;
  laboratory_name?: string;
  transaction_type: string;
  amount: string;
  tax_amount: string;
  discount_amount: string;
  total_amount: string;
  currency: string;
  payment_status: string;
  payment_method?: string | null;
  payment_reference?: string | null;
  payment_date?: string | null;
  receipt_s3_key?: string | null;
  created_at: string;
}

export interface PlatformUserItem {
  id: string;
  email: string;
  full_name: string;
  role: string;
  role_id?: string;
  is_active: boolean;
  is_mfa_enabled: boolean;
  last_login_at?: string | null;
  created_at: string;
}

export interface PlatformRoleItem {
  id: string;
  name: string;
  code: string;
  description?: string;
  permissions: string[];
}

export interface AuditLogItem {
  id: string;
  actor_type: string;
  actor_id?: string | null;
  actor_email?: string | null;
  action: string;
  entity_type: string;
  entity_id: string;
  laboratory_id?: string | null;
  laboratory_name?: string | null;
  details?: Record<string, unknown> | null;
  ip_address?: string | null;
  created_at: string;
}

// ---------------------------------------------------------------------------
// Laboratory Single-Use License Activation Types (Level L1.13)
// ---------------------------------------------------------------------------

export interface ValidateLicenseInput {
  email: string;
  license_key: string;
}

export interface ValidateLicenseResponse {
  activation_token: string;
  laboratory_name: string;
  registered_email: string;
  expires_in_seconds: number;
  message: string;
}

export interface SendOtpInput {
  activation_token: string;
}

export interface SendOtpResponse {
  challenge_id: string;
  expires_in_seconds: number;
  message: string;
}

export interface VerifyOtpInput {
  activation_token: string;
  otp_code: string;
}

export interface VerifyOtpResponse {
  verified: boolean;
  message: string;
}

export interface CompleteActivationInput {
  activation_token: string;
  password: string;
  confirm_password: string;
  full_name?: string | null;
  mobile_number?: string | null;
}

export interface CompleteActivationResponse {
  message: string;
  laboratory_id: string;
  lab_user_id: string;
  redirect_url: string;
}

// ---------------------------------------------------------------------------
// Laboratory Password Management (Level L1.13)
// ---------------------------------------------------------------------------

export interface LabForgotPasswordInput {
  email: string;
}

export interface LabForgotPasswordResponse {
  message: string;
}

export interface LabResetPasswordInput {
  email: string;
  otp_code: string;
  new_password: string;
}

export interface LabResetPasswordResponse {
  message: string;
}
