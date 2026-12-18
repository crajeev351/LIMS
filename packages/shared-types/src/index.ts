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
  full_name?: string;
  role: string;
  roleName?: string;
  role_name?: string;
  permissions?: string[];
  designation?: string | null;
  mobile_number?: string | null;
  is_initial_admin?: boolean;
  laboratoryId: string;
  laboratory_id?: string;
  tenantId: string;
  tenant_id?: string;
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
  code?: string;
  duration_months?: number;
  months?: number;
  discount_percent?: string;
  discount_percentage?: string | number;
  sort_order?: number;
  is_active?: boolean;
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
  is_system?: boolean;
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

// ---------------------------------------------------------------------------
// Demo Booking Leads & Inquiries
// ---------------------------------------------------------------------------

export interface DemoBookingCreateInput {
  full_name: string;
  email: string;
  phone: string;
  lab_name: string;
  role_designation: string;
  daily_test_volume: string;
  preferred_date?: string | null;
  preferred_time_slot?: string | null;
  specific_needs?: string | null;
  screen_resolution?: string | null;
  device_type?: string | null;
}

export interface DemoBookingLeadItem {
  id: string;
  full_name: string;
  email: string;
  phone: string;
  lab_name: string;
  role_designation: string;
  daily_test_volume: string;
  preferred_date?: string | null;
  preferred_time_slot?: string | null;
  specific_needs?: string | null;
  status: "NEW" | "CONTACTED" | "SCHEDULED" | "CONVERTED" | "ARCHIVED" | string;
  ip_address?: string | null;
  screen_resolution?: string | null;
  device_type?: string | null;
  user_agent?: string | null;
  created_at: string;
  updated_at: string;
}

export interface DemoBookingListResponse {
  items: DemoBookingLeadItem[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

// ---------------------------------------------------------------------------
// Unified Portal Authentication
// ---------------------------------------------------------------------------

export interface UnifiedLoginInput {
  email: string;
  password: string;
}

export interface UnifiedMembershipChoice {
  membership_id: string;
  tenant_id: string;
  laboratory_id: string;
  laboratory_name: string;
  facility_slug: string;
  role_name: string;
  role_code: string;
  designation?: string | null;
  department?: string | null;
  employee_id: string;
  full_name: string;
  status: string;
  is_initial_admin: boolean;
}

export interface UnifiedLoginResponse {
  portal: "super-admin" | "lab" | "customer";
  mfa_required: boolean;
  mfa_enrolled?: boolean;
  mfa_token?: string | null;
  requires_membership_selection?: boolean;
  selection_token?: string | null;
  memberships?: UnifiedMembershipChoice[];
  access_token?: string | null;
  refresh_token?: string | null;
  token_type?: string;
  expires_in?: number;
  user?: any;
  laboratory_status?: string | null;
  subscription_status?: string | null;
  is_active?: boolean | null;
  message?: string | null;
}

// ---------------------------------------------------------------------------
// Master Settings & Super Admin Credential Governance
// ---------------------------------------------------------------------------

export interface MasterSettingsProfile {
  id: string;
  full_name: string;
  email: string;
  role: string;
  is_mfa_enabled: boolean;
  last_login_at?: string | null;
  created_at: string;
  updated_at: string;
}

// ---------------------------------------------------------------------------
// Module 8 L8.4 Datasheet Version Comparison Types
// ---------------------------------------------------------------------------

export interface FieldDiff {
  field_path: string;
  field_name: string;
  version_a_value: any;
  version_b_value: any;
  diff_type: "ADDED" | "REMOVED" | "MODIFIED" | string;
  severity: "INFO" | "WARNING" | "CRITICAL" | string;
}

export interface VersionSectionDiff {
  added: FieldDiff[];
  removed: FieldDiff[];
  modified: FieldDiff[];
}

export type VersionFieldValuesDiff = VersionSectionDiff;
export type VersionObservationsDiff = VersionSectionDiff;
export type VersionCalculationsDiff = VersionSectionDiff;
export type VersionValidationDiff = VersionSectionDiff;

export interface DatasheetRecordVersionResponse {
  id: string;
  datasheet_record_id: string;
  version_number: number;
  field_values_snapshot: Record<string, any>[];
  observations_snapshot: Record<string, any>[];
  calculations_snapshot: Record<string, any> | null;
  validation_snapshot: Record<string, any> | null;
  submitted_by_user_id: string;
  submitted_at: string;
  submission_remarks: string | null;
}

export interface VersionDiffResponse {
  datasheet_id: string;
  version_a: number;
  version_b: number;
  version_a_timestamp: string;
  version_b_timestamp: string;
  version_a_submitted_by: string;
  version_b_submitted_by: string;
  field_values_diff: VersionFieldValuesDiff;
  observations_diff: VersionObservationsDiff;
  calculations_diff: VersionCalculationsDiff;
  validation_diff: VersionValidationDiff;
  summary: Record<string, number>;
}

export interface MasterSettingsCredentialsInput {
  full_name?: string;
  email?: string;
  current_password?: string;
  new_password?: string;
  reset_mfa?: boolean;
}

// ---------------------------------------------------------------------------
// Master Dropdowns & Platform Configurations
// ---------------------------------------------------------------------------

export interface MasterSubscriptionPlanItem {
  id: string;
  code: string;
  name: string;
  description?: string | null;
  base_price_monthly: string | number;
  features: string[];
  is_active: boolean;
}

export interface MasterSubscriptionPlanInput {
  code?: string;
  name?: string;
  description?: string | null;
  base_price_monthly?: number | string;
  features?: string[];
  is_active?: boolean;
}

export interface MasterDurationOptionItem {
  id: string;
  code: string;
  name: string;
  months?: number | null;
  discount_percentage: string | number;
  sort_order: number;
  is_active: boolean;
}

export interface MasterDurationOptionInput {
  code?: string;
  name?: string;
  months?: number | null;
  discount_percentage?: number | string;
  sort_order?: number;
  is_active?: boolean;
}

export interface MasterCategoryItem {
  id: string;
  code: string;
  name: string;
  description?: string | null;
  is_active: boolean;
}

export interface MasterCategoryInput {
  code?: string;
  name?: string;
  description?: string | null;
  is_active?: boolean;
}

export interface MasterDemoOptions {
  roles: string[];
  volumes: string[];
}

export interface MasterDisciplineItem {
  code: string;
  name: string;
  description?: string | null;
  is_active: boolean;
}

export interface MasterDisciplineInput {
  code?: string;
  name?: string;
  description?: string | null;
  is_active?: boolean;
}

export interface MasterDepartmentItem {
  code: string;
  name: string;
  description?: string | null;
  is_active: boolean;
}

export interface MasterDepartmentInput {
  code?: string;
  name?: string;
  description?: string | null;
  is_active?: boolean;
}

// ---------------------------------------------------------------------------
// Module 2: Laboratory User Management, Roles, Permissions & Access Control
// ---------------------------------------------------------------------------

export interface RoleAssignment {
  role_id?: string;
  role_name?: string;
  role_code?: string;
  id?: string;
  name?: string;
  code?: string;
}

export interface SectionAssignment {
  section_id?: string;
  section_name?: string;
  section_code?: string;
  id?: string;
  name?: string;
  code?: string;
  is_primary?: boolean;
}

export interface LabUserListItem {
  id?: string;
  membership_id: string;
  user_id: string;
  employee_id: string;
  full_name: string;
  email: string;
  mobile_number?: string;
  designation?: string | null;
  department?: string | null;
  status: string;
  is_initial_admin?: boolean;
  roles: RoleAssignment[];
  section_assignments?: SectionAssignment[];
  sections?: { id: string; name: string; code: string; is_primary?: boolean }[];
  manager_membership_id?: string | null;
  manager_name?: string | null;
  reporting_manager?: {
    id: string;
    employee_id: string;
    full_name: string;
    designation?: string | null;
  } | null;
  created_at: string;
  last_login_at?: string | null;
}

export interface LabUserDetail extends LabUserListItem {
  bio?: string | null;
  qualifications?: string | null;
  signature_url?: string | null;
  avatar_url?: string | null;
  joining_date?: string | null;
  permission_version: number;
}

export interface LabUserUpdateInput {
  full_name?: string;
  designation?: string | null;
  department?: string | null;
  mobile_number?: string;
  manager_membership_id?: string | null;
  reporting_manager_id?: string | null;
  clear_reporting_manager?: boolean;
  role_ids?: string[];
  section_ids?: string[];
  section_assignments?: { section_id: string; is_primary: boolean }[];
  qualifications?: string | null;
  bio?: string | null;
}

export interface PermissionCatalogItem {
  id: string;
  module: string;
  action: string;
  scope: string;
  code: string;
  name: string;
  description?: string | null;
}

export interface RolePermissionGrant {
  permission_id: string;
  code: string;
  module: string;
  action: string;
  scope: string;
}

export interface LabRoleItem {
  id: string;
  name: string;
  code: string;
  description?: string | null;
  is_system_template: boolean;
  is_active: boolean;
  user_count?: number;
  permissions?: RolePermissionGrant[];
  created_at: string;
}

export interface LabRoleInput {
  name: string;
  code?: string;
  description?: string | null;
  permission_ids: string[];
}

export interface LabSectionItem {
  id: string;
  name: string;
  code: string;
  description?: string | null;
  is_active: boolean;
  manager_membership_id?: string | null;
  manager_name?: string | null;
  section_manager_id?: string | null;
  section_manager_name?: string | null;
  member_count?: number;
  assigned_user_count?: number;
  created_at: string;
}

export interface LabSectionInput {
  name: string;
  code: string;
  description?: string | null;
  manager_membership_id?: string | null;
  is_active?: boolean;
}

export interface LabInvitationItem {
  id: string;
  email: string;
  full_name?: string | null;
  designation?: string | null;
  role_name?: string | null;
  role_id?: string | null;
  status: string;
  expires_at: string;
  created_at: string;
  personal_message?: string | null;
  designated_section_ids?: string[];
}

export interface InvitationResponse {
  id: string;
  tenant_id?: string;
  laboratory_id?: string;
  membership_id?: string;
  email: string;
  status: string;
  role_id?: string | null;
  role_name?: string | null;
  expires_at: string;
  accepted_at?: string | null;
  invited_by_name?: string | null;
  personal_message?: string | null;
  invitation_metadata?: Record<string, any>;
  raw_invitation_url?: string | null;
  created_at?: string;
  updated_at?: string;
}

export interface LabInvitationCreateInput {
  email: string;
  role_id?: string;
  role_ids?: string[];
  full_name?: string;
  designation?: string;
  personal_message?: string;
  section_ids?: string[];
  reporting_manager_id?: string | null;
  expires_in_hours?: number;
}

export interface InspectInvitationResponse {
  invitation_id: string;
  email: string;
  full_name?: string | null;
  laboratory_name: string;
  designation?: string | null;
  role_names: string[];
  section_names: string[];
  personal_message?: string | null;
  expires_at: string;
  is_existing_user: boolean;
  mfa_required: boolean;
}

export interface AcceptInvitationInput {
  token: string;
  full_name?: string;
  password?: string;
  totp_code?: string;
}

export interface AcceptInvitationResponse {
  membership_id: string;
  user_id: string;
  tenant_id: string;
  laboratory_id: string;
  email: string;
  full_name: string;
  status: string;
  is_new_user: boolean;
  access_token?: string | null;
}

export interface LabSecurityPolicyItem {
  id: string;
  tenant_id: string;
  laboratory_id: string;
  session_idle_timeout_minutes: number;
  max_active_sessions_per_user: number;
  invitation_ttl_hours: number;
  mfa_enforced: boolean;
  mfa_enforced_roles: string[];
  approval_required_for_new_users: boolean;
  created_at: string;
  updated_at: string;
}

export interface LabSecurityPolicyInput {
  session_idle_timeout_minutes?: number;
  max_active_sessions_per_user?: number;
  invitation_ttl_hours?: number;
  mfa_enforced?: boolean;
  mfa_enforced_roles?: string[];
  approval_required_for_new_users?: boolean;
}

export interface LabUserSessionItem {
  id: string;
  membership_id: string;
  device_info?: string | null;
  ip_address?: string | null;
  created_at: string;
  last_activity_at: string;
  expires_at: string;
  is_active: boolean;
}

export interface LabAuditLogItem {
  id: string;
  event_type: string;
  actor_name: string;
  actor_user_id?: string | null;
  target_membership_id?: string | null;
  target_user_name?: string | null;
  details?: Record<string, unknown> | null;
  ip_address?: string | null;
  created_at: string;
}

export interface LabActivityLogItem {
  id: string;
  membership_id: string;
  user_name: string;
  event_type: string;
  description: string;
  details?: Record<string, unknown> | null;
  ip_address?: string | null;
  created_at: string;
}

// -----------------------------------------------------------------------------
// Module 3: Catalogues & Master Data Types
// -----------------------------------------------------------------------------

export interface MasterTestItem {
  id: string;
  code: string;
  name: string;
  discipline: string;
  sub_discipline?: string | null;
  department?: string | null;
  description?: string | null;
  default_standard_code?: string | null;
  default_turnaround_days: number;
  nabl_accredited: boolean;
  is_system: boolean;
  is_active: boolean;
  formula_id?: string | null;
  formula_code?: string | null;
  formula_name?: string | null;
  parameter_count?: number;
  created_at: string;
  updated_at: string;
}

export interface MasterTestListResponse {
  items: MasterTestItem[];
  tests?: MasterTestItem[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export interface SyncMasterTestsToLabsResponse {
  master_tests_synced: number;
  laboratories_updated: number;
  enabled_tests_created: number;
}

export interface CreateMasterTestInput {
  code: string;
  name: string;
  discipline: string;
  sub_discipline?: string;
  department?: string;
  description?: string;
  default_standard_code?: string;
  default_turnaround_days?: number;
  nabl_accredited?: boolean;
  formula_id?: string | null;
  assign_to_all_labs?: boolean;
}

export interface UpdateMasterTestInput {
  code?: string;
  name?: string;
  discipline?: string;
  sub_discipline?: string | null;
  department?: string | null;
  description?: string | null;
  default_standard_code?: string | null;
  default_turnaround_days?: number;
  turnaround_time_hours?: number;
  nabl_accredited?: boolean;
  sample_retention_days?: number;
  minimum_sample_quantity?: string | null;
  formula_id?: string | null;
  standard_id?: string | null;
  method_id?: string | null;
  default_unit_id?: string | null;
  is_active?: boolean;
  assign_to_all_labs?: boolean;
}

export interface TestMethodItem {
  id: string;
  tenant_id?: string | null;
  standard_id: string;
  standard_code?: string;
  code: string;
  name: string;
  description?: string | null;
  apparatus_required?: string | null;
  sample_preparation?: string | null;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface TestStandardItem {
  id: string;
  tenant_id?: string | null;
  code: string;
  name: string;
  organization: string;
  year?: string | null;
  status: string;
  effective_date?: string | null;
  description?: string | null;
  is_active: boolean;
  methods_count?: number;
  methods?: TestMethodItem[];
  created_at: string;
  updated_at: string;
}

export interface CreateStandardInput {
  code: string;
  name: string;
  organization: string;
  year?: string;
  status?: string;
  effective_date?: string;
  description?: string;
}

export interface UpdateStandardInput {
  code?: string;
  name?: string;
  organization?: string;
  year?: string | null;
  status?: string;
  effective_date?: string | null;
  description?: string | null;
  is_active?: boolean;
}

export interface CreateMethodInput {
  code: string;
  name: string;
  standard_id: string;
  description?: string;
  apparatus_required?: string;
  sample_preparation?: string;
}

export interface UpdateMethodInput {
  code?: string;
  name?: string;
  description?: string | null;
  apparatus_required?: string | null;
  sample_preparation?: string | null;
  is_active?: boolean;
}

export interface MeasurementUnitItem {
  id: string;
  name: string;
  symbol: string;
  dimension: string;
  base_unit_symbol: string;
  conversion_factor_to_base: number;
  conversion_offset: number;
  is_system: boolean;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface CreateMeasurementUnitInput {
  name: string;
  symbol: string;
  dimension: string;
  base_unit_symbol: string;
  conversion_factor_to_base: number;
  conversion_offset?: number;
}

export interface ConvertUnitInput {
  value: number;
  source_unit: string;
  target_unit: string;
}

export interface ConvertUnitResult {
  converted_value: number;
  source_unit: string;
  target_unit: string;
  dimension: string;
  formula_used: string;
}

export interface FormulaParameterDef {
  name: string;
  type?: string;
  unit?: string;
  description?: string;
  required?: boolean;
}

export interface FormulaVersionItem {
  id: string;
  formula_id: string;
  version_number: number;
  status: string;
  expression: string;
  parameter_definitions: FormulaParameterDef[];
  created_at: string;
  published_at?: string | null;
}

export interface FormulaItem {
  id: string;
  tenant_id?: string | null;
  code: string;
  name: string;
  description?: string | null;
  return_unit?: string | null;
  is_active: boolean;
  current_version_id?: string | null;
  current_version_number?: number | null;
  current_expression?: string | null;
  created_at: string;
  updated_at: string;
}

export interface FormulaListResponse {
  items: FormulaItem[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export interface CreateFormulaInput {
  code: string;
  name: string;
  description?: string;
  return_unit?: string;
  expression: string;
  parameter_definitions?: FormulaParameterDef[];
}

export interface SandboxExecutionInput {
  expression: string;
  inputs?: Record<string, number | string | boolean>;
  parameters?: Record<string, number | string | boolean>;
  rounding_places?: number;
  context_variables?: Record<string, unknown>;
}

export interface SandboxExecutionResult {
  success?: boolean;
  result: number | string | boolean | null;
  error?: string | null;
  variables_required?: string[];
  execution_time_ms: number;
  ast_validated?: boolean;
  warnings?: string[];
}

export interface DatasheetTemplateItem {
  id: string;
  code: string;
  name: string;
  discipline?: string | null;
  version: number;
  schema_definition: Record<string, unknown>;
  anti_tamper_hash?: string | null;
  is_published: boolean;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface ReportTemplateItem {
  id: string;
  tenant_id?: string | null;
  code: string;
  name: string;
  category?: string;
  parent_template_id?: string | null;
  discipline?: string;
  layout_type?: string;
  paper_size?: string;
  orientation?: string;
  header_config?: Record<string, unknown> | null;
  footer_config?: Record<string, unknown> | null;
  watermark_config?: Record<string, unknown> | null;
  mandatory_statements?: Array<{ code: string; text: string; is_required: boolean }> | null;
  body_template_html?: string | null;
  styles_css?: string | null;
  placeholder_schema?: Record<string, unknown> | null;
  mandatory_quality_fields?: string[];
  status?: string;
  is_default?: boolean;
  version: number;
  anti_tamper_hash?: string | null;
  is_published?: boolean;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface ReportTemplateCategoryItem {
  id: string;
  tenant_id?: string | null;
  code: string;
  display_name: string;
  description?: string | null;
  required_placeholders: Array<Record<string, unknown>>;
  optional_placeholders: Array<Record<string, unknown>>;
  default_mandatory_statements: Array<{ code: string; text: string; is_required: boolean }>;
  sample_preview_data: Record<string, unknown>;
  display_order: number;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface TemplateMetadataOptionItem {
  code: string;
  label: string;
  width_mm?: number;
  height_mm?: number;
  is_editable?: boolean;
}

export interface TemplateMetadataOptionsResponse {
  categories: ReportTemplateCategoryItem[];
  paper_sizes: TemplateMetadataOptionItem[];
  orientations: TemplateMetadataOptionItem[];
  layout_types: TemplateMetadataOptionItem[];
  template_statuses: TemplateMetadataOptionItem[];
  section_types: TemplateMetadataOptionItem[];
}

export interface PlaceholderValidationResult {
  is_valid: boolean;
  category: string;
  required_placeholders: string[];
  detected_placeholders: string[];
  missing_placeholders: string[];
  syntax_errors: string[];
  warnings: string[];
}

export interface ResolvedReportTemplateResponse {
  template: ReportTemplateItem;
  inheritance_chain: string[];
  effective_category: string;
  effective_layout_type: string;
  effective_paper_size: string;
  effective_orientation: string;
  effective_header_config: Record<string, unknown>;
  effective_footer_config: Record<string, unknown>;
  effective_watermark_config: Record<string, unknown>;
  effective_mandatory_statements: Array<{ code: string; text: string; is_required: boolean }>;
  effective_mandatory_quality_fields: string[];
  effective_body_template_html?: string | null;
  effective_styles_css?: string | null;
  effective_placeholder_schema: Record<string, unknown>;
}

export interface ReportTemplatePreviewResponse {
  template_id: string;
  template_code: string;
  template_version: number;
  category: string;
  inheritance_chain: string[];
  rendered_html: string;
  sample_data_used: Record<string, unknown>;
  validation: PlaceholderValidationResult;
}

export interface CreateReportTemplateInput {
  code: string;
  name: string;
  category: string;
  parent_template_id?: string | null;
  layout_type: string;
  paper_size: string;
  orientation: string;
  header_config?: Record<string, unknown> | null;
  footer_config?: Record<string, unknown> | null;
  watermark_config?: Record<string, unknown> | null;
  mandatory_statements?: Array<{ code: string; text: string; is_required: boolean }> | null;
  body_template_html?: string | null;
  styles_css?: string | null;
  status?: string;
  mandatory_quality_fields?: string[];
  is_active?: boolean;
}

export interface UpdateReportTemplateInput {
  name?: string;
  category?: string;
  parent_template_id?: string | null;
  layout_type?: string;
  paper_size?: string;
  orientation?: string;
  header_config?: Record<string, unknown> | null;
  footer_config?: Record<string, unknown> | null;
  watermark_config?: Record<string, unknown> | null;
  mandatory_statements?: Array<{ code: string; text: string; is_required: boolean }> | null;
  body_template_html?: string | null;
  styles_css?: string | null;
  status?: string;
  mandatory_quality_fields?: string[];
  is_active?: boolean;
}

// -----------------------------------------------------------------------------
// Module 3: Lab Configuration, Equipment & Pricing Types (Level L3.15)
// -----------------------------------------------------------------------------

export interface LaboratoryProfileItem {
  id: string;
  tenant_id?: string | null;
  name: string;
  legal_name: string;
  lab_type_code?: string | null;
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
  status: string;
  logo_url?: string | null;
}

export interface LaboratoryOperationalSettingsItem {
  id: string;
  tenant_id: string;
  laboratory_id: string;
  timezone: string;
  date_format: string;
  time_format: string;
  currency_code: string;
  financial_year_start_month: number;
  equipment_restriction_mode?: string | null;
  nabl_accreditation_number?: string | null;
  nabl_valid_until?: string | null;
  report_header_html?: string | null;
  report_footer_html?: string | null;
  digital_signature_enabled: boolean;
  qr_code_verification_enabled: boolean;
  custom_settings: Record<string, unknown>;
  created_at: string;
  updated_at: string;
}

export interface FullLaboratorySettingsResponse {
  profile: LaboratoryProfileItem;
  operational_settings: LaboratoryOperationalSettingsItem;
}

export interface UpdateLaboratoryProfileInput {
  name?: string;
  legal_name?: string;
  gst_number?: string;
  pan_number?: string;
  contact_number?: string;
  official_email?: string;
  website?: string;
  address_line1?: string;
  address_line2?: string;
  city?: string;
  state?: string;
  pincode?: string;
  country?: string;
}

export interface UpdateLaboratoryOperationalSettingsInput {
  timezone?: string;
  date_format?: string;
  time_format?: string;
  currency_code?: string;
  financial_year_start_month?: number;
  equipment_restriction_mode?: string;
  nabl_accreditation_number?: string;
  nabl_valid_until?: string;
  report_header_html?: string;
  report_footer_html?: string;
  digital_signature_enabled?: boolean;
  qr_code_verification_enabled?: boolean;
  custom_settings?: Record<string, unknown>;
}

export interface NumberingSequenceItem {
  id: string;
  tenant_id: string;
  entity_type: string;
  prefix: string;
  suffix?: string | null;
  current_number: number;
  padding_length: number;
  reset_frequency: string;
  last_reset_year?: number | null;
  last_reset_month?: number | null;
  is_active: boolean;
  next_preview?: string | null;
  created_at: string;
  updated_at: string;
}

export interface NumberingSequenceListResponse {
  items: NumberingSequenceItem[];
  total: number;
}

export interface ConfigureNumberingSequenceInput {
  prefix: string;
  suffix?: string;
  padding_length: number;
  reset_frequency: string;
  is_active?: boolean;
}

export interface NumberPreviewResponse {
  entity_type: string;
  next_number: number;
  formatted_preview: string;
  reset_frequency: string;
  current_financial_year: string;
}

export interface LabInstrumentItem {
  id: string;
  tenant_id: string;
  laboratory_id: string;
  section_id?: string | null;
  section_name?: string | null;
  instrument_id: string;
  name: string;
  manufacturer?: string | null;
  model_number?: string | null;
  serial_number?: string | null;
  range_minimum?: number | null;
  range_maximum?: number | null;
  unit_id?: string | null;
  unit_symbol?: string | null;
  least_count?: number | null;
  purchase_date?: string | null;
  installation_date?: string | null;
  calibration_frequency_days: number;
  current_calibration_due?: string | null;
  status: string;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface LabInstrumentListResponse {
  items: LabInstrumentItem[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export interface CreateInstrumentInput {
  instrument_id: string;
  name: string;
  section_id?: string;
  manufacturer?: string;
  model_number?: string;
  serial_number?: string;
  range_minimum?: number;
  range_maximum?: number;
  unit_id?: string;
  least_count?: number;
  purchase_date?: string;
  installation_date?: string;
  calibration_frequency_days?: number;
  status?: string;
  is_active?: boolean;
}

export interface UpdateInstrumentInput {
  name?: string;
  section_id?: string;
  manufacturer?: string;
  model_number?: string;
  serial_number?: string;
  range_minimum?: number;
  range_maximum?: number;
  unit_id?: string;
  least_count?: number;
  purchase_date?: string;
  installation_date?: string;
  calibration_frequency_days?: number;
  is_active?: boolean;
}

export interface InstrumentReadinessItem {
  instrument_id: string;
  asset_code: string;
  name: string;
  is_operational: boolean;
  is_calibration_valid: boolean;
  is_ready_for_testing: boolean;
  blocking_reasons: string[];
  calibration_status: string;
  due_date?: string | null;
  days_until_expiry?: number | null;
}

export interface CalibrationItem {
  id: string;
  tenant_id: string;
  instrument_id: string;
  calibration_date: string;
  due_date: string;
  calibrated_by_agency: string;
  certificate_number: string;
  certificate_file_url?: string | null;
  traceability_details?: string | null;
  uncertainty_measurement?: string | null;
  status: string;
  override_reason?: string | null;
  overridden_by_name?: string | null;
  overridden_at?: string | null;
  days_until_expiry: number;
  created_at: string;
  updated_at: string;
}

export interface CalibrationListResponse {
  items: CalibrationItem[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export interface CreateCalibrationInput {
  calibration_date: string;
  due_date?: string;
  calibrated_by_agency: string;
  certificate_number: string;
  certificate_file_url?: string;
  traceability_details?: string;
  uncertainty_measurement?: string;
}

export interface OverrideCalibrationInput {
  override_reason: string;
}

export interface ExpiringInstrumentItem {
  instrument_id: string;
  asset_code: string;
  name: string;
  due_date: string;
  days_until_expiry: number;
  is_overdue: boolean;
  section_name?: string | null;
}

export interface ExpiringInstrumentsListResponse {
  items: ExpiringInstrumentItem[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export interface LaboratoryEnabledTestItem {
  id: string;
  tenant_id: string;
  laboratory_id: string;
  master_test_id: string;
  master_test_code?: string | null;
  master_test_name?: string | null;
  discipline?: string | null;
  section_id?: string | null;
  section_name?: string | null;
  standard_price: number;
  minimum_price: number;
  sac_code: string;
  gst_rate_percent: number;
  is_accredited: boolean;
  turnaround_days: number;
  is_enabled: boolean;
  created_at: string;
  updated_at: string;
}

export interface LaboratoryEnabledTestListResponse {
  items: LaboratoryEnabledTestItem[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export interface EnableMasterTestInput {
  master_test_id: string;
  section_id?: string;
  standard_price?: number;
  minimum_price?: number;
  sac_code?: string;
  gst_rate_percent?: number;
  is_accredited?: boolean;
  turnaround_days?: number;
  is_enabled?: boolean;
}

export interface UpdateEnabledTestInput {
  section_id?: string;
  standard_price?: number;
  minimum_price?: number;
  sac_code?: string;
  gst_rate_percent?: number;
  is_accredited?: boolean;
  turnaround_days?: number;
  is_enabled?: boolean;
}

export interface PriceQuoteCalculationInput {
  master_test_id: string;
  customer_id?: string;
  execution_date?: string;
  quantity?: number;
}

export interface PriceQuoteCalculationResult {
  master_test_id: string;
  master_test_code: string;
  master_test_name: string;
  customer_id?: string | null;
  pricing_source: string;
  unit_rate: number;
  quantity: number;
  subtotal: number;
  sac_code: string;
  gst_rate_percent: number;
  gst_amount: number;
  total_price: number;
  is_accredited: boolean;
  turnaround_days: number;
}

// ============================================================================
// Module 8 Part L8.7: Authorized Signatory Management
// ============================================================================

export interface SignatoryOptionItem {
  code: string;
  label: string;
  description: string;
}

export interface SignatureMethodOption {
  code: string;
  label: string;
  description: string;
  supports_file_upload: boolean;
  supports_base64: boolean;
}

export interface SignatoryEmployeeOption {
  user_id: string;
  full_name: string;
  email: string;
  designation?: string | null;
  employee_code?: string | null;
}

export interface SignatoryTemplateSummary {
  template_id: string;
  code: string;
  name: string;
  category: string;
  is_active: boolean;
}

export interface SignatoryMetadataOptionsResponse {
  scope_categories: SignatoryOptionItem[];
  signature_methods: SignatureMethodOption[];
  signatory_statuses: SignatoryOptionItem[];
  allowed_image_mimes: string[];
  max_signature_file_size_mb: number;
  default_signatories_per_report: number;
  presigned_url_expiry_seconds: number;
  employees: SignatoryEmployeeOption[];
  templates: SignatoryTemplateSummary[];
}

export interface AuthorizedSignatoryItem {
  id: string;
  tenant_id: string;
  employee_id: string;
  employee_name?: string | null;
  employee_email?: string | null;
  designation: string;
  qualification?: string | null;
  scope_category?: string | null;
  scope_test_ids?: string[] | null;
  signature_method: string;
  digital_signature_url?: string | null;
  digital_signature_hash?: string | null;
  has_signature_image: boolean;
  stamp_image_url?: string | null;
  stamp_image_hash?: string | null;
  has_stamp_image: boolean;
  valid_from: string;
  valid_until?: string | null;
  is_active: boolean;
  status: string;
  is_currently_valid: boolean;
  approved_by_user_id?: string | null;
  approved_at?: string | null;
  approval_remarks?: string | null;
  revoked_by_user_id?: string | null;
  revoked_at?: string | null;
  revoked_reason?: string | null;
  assigned_template_ids: string[];
  created_at?: string | null;
  updated_at?: string | null;
}

export interface AuthorizedSignatoryListResponse {
  items: AuthorizedSignatoryItem[];
  total: number;
}

export interface CreateAuthorizedSignatoryInput {
  employee_id: string;
  designation: string;
  qualification?: string | null;
  scope_category?: string | null;
  scope_test_ids?: string[] | null;
  signature_method?: string;
  digital_signature_base64?: string | null;
  valid_from: string;
  valid_until?: string | null;
  is_active?: boolean;
  approval_remarks?: string | null;
}

export interface UpdateAuthorizedSignatoryInput {
  designation?: string | null;
  qualification?: string | null;
  scope_category?: string | null;
  scope_test_ids?: string[] | null;
  signature_method?: string | null;
  valid_from?: string | null;
  valid_until?: string | null;
  is_active?: boolean | null;
  status?: string | null;
  approval_remarks?: string | null;
  change_reason?: string | null;
}

export interface SignatureAssetUploadResponse {
  signatory_id: string;
  asset_type: string;
  signature_method: string;
  storage_key?: string | null;
  sha256_hash: string;
  content_type: string;
  has_signature_image: boolean;
  has_stamp_image: boolean;
}

export interface SignatureAssetAccessResponse {
  signatory_id: string;
  asset_type: string;
  content_type: string;
  sha256_hash?: string | null;
  presigned_url?: string | null;
  data_uri?: string | null;
  expires_in_seconds?: number | null;
}

export interface TemplateSignatoryAssignmentItem {
  signatory_id: string;
  sort_order?: number;
  is_default?: boolean;
  is_required?: boolean;
}

export interface TemplateSignatoryBindingItem {
  id: string;
  template_id: string;
  signatory_id: string;
  sort_order: number;
  is_default: boolean;
  is_required: boolean;
  signatory: AuthorizedSignatoryItem;
}

export interface ValidateSignatoryResult {
  signatory_id: string;
  is_valid: boolean;
  effective_status: string;
  reasons: string[];
}

// ============================================================================
// Module 8 Part L8.8: Report Preview & Digital Signature Capture
// ============================================================================

export interface SignatureConfigOptionItem {
  code: string;
  label: string;
  description: string;
}

export interface WatermarkConfigOption {
  code: string;
  label: string;
  text: string;
  description: string;
}

export interface SegregationPolicyConfig {
  require_signatory_identity_match: boolean;
  allow_admin_proxy_sign: boolean;
  enforce_author_signatory_segregation: boolean;
  require_fresh_auth_on_amendment: boolean;
}

export interface SignatureConfigOptionsResponse {
  preview_watermarks: WatermarkConfigOption[];
  capture_modes: SignatureConfigOptionItem[];
  verification_statuses: SignatureConfigOptionItem[];
  segregation_policy: SegregationPolicyConfig;
  max_captured_signature_kb: number;
  allowed_image_mimes: string[];
  eligible_signatories: AuthorizedSignatoryItem[];
}

export interface ReportSignatureRecordItem {
  id: string;
  report_version_id: string;
  signatory_id: string;
  signatory_name?: string | null;
  signatory_designation?: string | null;
  signature_method: string;
  signature_image_url: string;
  signature_image_hash: string;
  has_captured_signature: boolean;
  document_hash_sha256?: string | null;
  signature_digest?: string | null;
  signing_remarks?: string | null;
  verification_status: string;
  verified_at?: string | null;
  signed_by_user_id: string;
  signed_at: string;
  ip_address?: string | null;
  user_agent?: string | null;
  is_valid: boolean;
}

export interface ReportPreviewResponse {
  mode: string;
  report_id?: string | null;
  version_id?: string | null;
  version_number?: number | null;
  job_card_id: string;
  template_id: string;
  ulr_number: string;
  report_number: string;
  status: string;
  is_locked: boolean;
  can_sign: boolean;
  watermark_text?: string | null;
  html_content: string;
  quality_invariants: Record<string, unknown>;
  validation_errors: string[];
  signatory?: Record<string, unknown> | null;
  signatures: ReportSignatureRecordItem[];
  verification_status: string;
}

export interface SignReportVersionInput {
  signatory_id?: string | null;
  capture_mode?: string;
  captured_signature_base64?: string | null;
  signing_remarks?: string | null;
}

export interface SignReportVersionResponse {
  report_id: string;
  version_id: string;
  version_number: number;
  status: string;
  pdf_file_key?: string | null;
  pdf_hash_sha256?: string | null;
  signature: ReportSignatureRecordItem;
}

export interface SignatureVerificationCheckItem {
  name: string;
  passed: boolean;
  detail: string;
}

export interface VerifyReportSignatureResponse {
  version_id: string;
  report_id: string;
  version_number: number;
  is_valid: boolean;
  verification_status: string;
  computed_document_hash: string;
  stored_document_hash?: string | null;
  computed_signature_digest?: string | null;
  stored_signature_digest?: string | null;
  verified_at: string;
  checks: SignatureVerificationCheckItem[];
  signatures: ReportSignatureRecordItem[];
}

export interface TestReportSummaryItem {
  id: string;
  job_card_id: string;
  template_id: string;
  ulr_number: string;
  report_number: string;
  status: string;
  current_version_id?: string | null;
  current_version_number?: number | null;
  generated_at?: string | null;
  released_at?: string | null;
}

export interface TestReportListResponse {
  items: TestReportSummaryItem[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

// ============================================================================
// Module 8 Part L8.9: Report Final Approval & Release Workflow
// ============================================================================

export interface WorkflowStateOption {
  state_code: string;
  display_name: string;
  display_order: number;
  color_code: string;
  is_terminal: boolean;
  locks_editing: boolean;
}

export interface RejectionReasonOption {
  id?: string | null;
  code: string;
  title: string;
  description?: string | null;
  requires_explanation: boolean;
}

export interface ReleaseChecklistItem {
  code: string;
  label: string;
  is_required: boolean;
}

export interface ReportReleaseSegregationPolicy {
  require_releaser_distinct_from_generator: boolean;
  require_releaser_distinct_from_signatory: boolean;
  require_cryptographic_verification_before_release: boolean;
  require_quality_invariants_before_release: boolean;
  allow_direct_release_from_signed: boolean;
}

export interface ReleaseWorkflowMetadataResponse {
  workflow_states: WorkflowStateOption[];
  rejection_reasons: RejectionReasonOption[];
  release_checklist_items: ReleaseChecklistItem[];
  segregation_policy: ReportReleaseSegregationPolicy;
}

export interface ReleaseQueueItem {
  report_id: string;
  current_version_id?: string | null;
  current_version_number?: number | null;
  ulr_number: string;
  report_number: string;
  job_card_id: string;
  job_card_number?: string | null;
  customer_id?: string | null;
  customer_name?: string | null;
  status: string;
  quality_invariants_validated: boolean;
  verification_status: string;
  signatory_name?: string | null;
  generated_at?: string | null;
  submitted_for_signatory_at?: string | null;
  signed_at?: string | null;
  submitted_for_release_at?: string | null;
  released_at?: string | null;
  rejected_at?: string | null;
  rejection_reason?: string | null;
  withdrawn_at?: string | null;
  withdrawal_reason?: string | null;
}

export interface ReleaseQueueListResponse {
  items: ReleaseQueueItem[];
  total: number;
  status_counts: Record<string, number>;
}

export interface ReportWorkflowTransitionResponse {
  report_id: string;
  version_id: string;
  version_number: number;
  ulr_number: string;
  report_number: string;
  status: string;
  is_locked: boolean;
  verification_status?: string | null;
  action_by_user_id: string;
  action_at: string;
  remarks?: string | null;
}

export interface WorkflowAuditEventItem {
  id: string;
  entity_type: string;
  action: string;
  changed_by_user_id?: string | null;
  actor_email?: string | null;
  change_reason?: string | null;
  before_state?: Record<string, unknown> | null;
  after_state?: Record<string, unknown> | null;
  created_at: string;
}

export interface ReportWorkflowHistoryResponse {
  report_id: string;
  ulr_number: string;
  report_number: string;
  status: string;
  versions_count: number;
  audit_events: WorkflowAuditEventItem[];
}

// ============================================================================
// Module 8 Part L8.10: Report Archival, Retention & Controlled Versioning
// ============================================================================

export interface RetentionPolicyOption {
  code: string;
  label: string;
  retention_days: number;
  auto_archive_after_days: number;
  respect_sample_retention: boolean;
  description: string;
}

export interface ArchiveStatusOption {
  code: string;
  label: string;
  description: string;
}

export interface ArchivalMetadataOptionsResponse {
  revision_suffix_pattern: string;
  retention_policies: RetentionPolicyOption[];
  archive_statuses: ArchiveStatusOption[];
  default_retention_policy_code: string;
  retain_superseded_versions_for_auditors: boolean;
}

export interface ReportRegisterEntry {
  report_id: string;
  ulr_number: string;
  report_number: string;
  status: string;
  archive_status: string;
  retention_policy_code: string;
  retention_until_date?: string | null;
  sample_retention_expiry_date?: string | null;
  current_version_id?: string | null;
  current_version_number?: number | null;
  current_revision_label?: string | null;
  versions_count: number;
  job_card_id: string;
  job_card_number?: string | null;
  customer_id?: string | null;
  customer_name?: string | null;
  signatory_name?: string | null;
  pdf_hash_sha256?: string | null;
  generated_at?: string | null;
  released_at?: string | null;
  archived_at?: string | null;
  withdrawn_at?: string | null;
}

export interface ReportRegisterListResponse {
  items: ReportRegisterEntry[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export interface ReportVersionHistoryEntry {
  version_id: string;
  report_id: string;
  version_number: number;
  revision_number_label?: string | null;
  status: string;
  template_id: string;
  template_version: number;
  pdf_file_key?: string | null;
  pdf_hash_sha256?: string | null;
  pdf_size_bytes?: number | null;
  quality_invariants_validated: boolean;
  generated_by_user_id?: string | null;
  generated_at: string;
  signed_by_user_id?: string | null;
  signed_at?: string | null;
  released_by_user_id?: string | null;
  released_at?: string | null;
  is_locked: boolean;
  is_superseded: boolean;
  superseded_by_version_id?: string | null;
  superseded_at?: string | null;
  is_archived: boolean;
  archived_at?: string | null;
  previous_version_id?: string | null;
  amendment_reason?: string | null;
}

export interface ReportVersionHistoryResponse {
  report_id: string;
  ulr_number: string;
  report_number: string;
  status: string;
  archive_status: string;
  retention_policy_code: string;
  retention_until_date?: string | null;
  sample_retention_expiry_date?: string | null;
  versions: ReportVersionHistoryEntry[];
}

export interface ReportArchivalStatusResponse {
  report_id: string;
  ulr_number: string;
  archive_status: string;
  retention_policy_code: string;
  retention_until_date?: string | null;
  sample_retention_expiry_date?: string | null;
  archived_at?: string | null;
  archived_by_user_id?: string | null;
  archive_reason?: string | null;
}

export interface VersionComparisonFieldDiff {
  field: string;
  version_a_value?: unknown;
  version_b_value?: unknown;
  changed: boolean;
}

export interface ReportVersionCompareResponse {
  report_id: string;
  ulr_number: string;
  version_a: ReportVersionHistoryEntry;
  version_b: ReportVersionHistoryEntry;
  metadata_diffs: VersionComparisonFieldDiff[];
  test_result_diffs: VersionComparisonFieldDiff[];
  html_changed: boolean;
  snapshot_changed: boolean;
}

// ==========================================
// Module 8 - L8.11 Customer Portal Report Access & Certificate Verification
// ==========================================

export interface PortalDeliveryOptionItem {
  code: string;
  label: string;
  description: string;
}

export interface PortalDeliveryMetadataOptionsResponse {
  delivery_channels: PortalDeliveryOptionItem[];
  delivery_statuses: PortalDeliveryOptionItem[];
  presigned_url_ttl_seconds: number;
  portal_visible_statuses: string[];
  portal_downloadable_statuses: string[];
  email_notification_enabled_on_release: boolean;
}

export interface CustomerReportSignatorySummary {
  full_name: string;
  designation?: string | null;
  signed_at?: string | null;
}

export interface CustomerReportListItem {
  report_id: string;
  report_number: string;
  ulr_number: string;
  status: string;
  current_version_id?: string | null;
  version_number?: number | null;
  revision_number_label?: string | null;
  sample_code?: string | null;
  test_names: string[];
  released_at?: string | null;
  withdrawn_at?: string | null;
  withdrawal_reason?: string | null;
  pdf_hash_sha256?: string | null;
  pdf_size_bytes?: number | null;
  is_acknowledged: boolean;
  acknowledged_at?: string | null;
  latest_delivery_status?: string | null;
  can_download: boolean;
}

export interface CustomerReportListResponse {
  items: CustomerReportListItem[];
  total: number;
  page: number;
  page_size: number;
  visible_statuses: string[];
}

export interface CustomerReportDetailResponse {
  report_id: string;
  report_number: string;
  ulr_number: string;
  status: string;
  version_id: string;
  version_number: number;
  revision_number_label?: string | null;
  laboratory_name: string;
  nabl_accreditation_number?: string | null;
  sample_code?: string | null;
  test_names: string[];
  html_content: string;
  released_at?: string | null;
  withdrawn_at?: string | null;
  withdrawal_reason?: string | null;
  pdf_hash_sha256?: string | null;
  pdf_size_bytes?: number | null;
  signatories: CustomerReportSignatorySummary[];
  is_acknowledged: boolean;
  acknowledged_at?: string | null;
  acknowledgement_remarks?: string | null;
  can_download: boolean;
  verify_url: string;
}

export interface CustomerReportDownloadResponse {
  report_id: string;
  report_number: string;
  ulr_number: string;
  version_id: string;
  version_number: number;
  filename: string;
  download_url?: string | null;
  inline_pdf_path: string;
  storage_mode: string;
  expires_in_seconds: number;
  sha256?: string | null;
  size_bytes?: number | null;
}

export interface CustomerAcknowledgeResponse {
  report_id: string;
  report_number: string;
  ulr_number: string;
  delivery_log_id: string;
  delivery_status: string;
  acknowledged_at: string;
  remarks?: string | null;
}

export interface PublicCertificateVerifyResponse {
  verification_enabled: boolean;
  is_authentic: boolean;
  status: string;
  message: string;
  ulr_number: string;
  report_number?: string | null;
  laboratory_name?: string | null;
  nabl_accreditation_number?: string | null;
  issued_at?: string | null;
  withdrawn_at?: string | null;
  withdrawal_reason?: string | null;
  version_number?: number | null;
  revision_number_label?: string | null;
  is_superseded: boolean;
  superseded_by_version_number?: number | null;
  pdf_hash_sha256?: string | null;
  signatories: CustomerReportSignatorySummary[];
}

export interface ReportDeliveryLogItem {
  id: string;
  report_id: string;
  report_version_id?: string | null;
  customer_id?: string | null;
  delivery_channel: string;
  delivery_status: string;
  recipient_address?: string | null;
  email_log_id?: string | null;
  sent_by_user_id?: string | null;
  acknowledged_by_portal_account_id?: string | null;
  client_ip?: string | null;
  remarks?: string | null;
  error_message?: string | null;
  sent_at?: string | null;
  acknowledged_at?: string | null;
  created_at: string;
  metadata_json?: Record<string, unknown> | null;
}

export interface ReportDeliveryHistoryResponse {
  report_id: string;
  report_number: string;
  ulr_number: string;
  total: number;
  items: ReportDeliveryLogItem[];
}

export interface SendReportResponse {
  report_id: string;
  report_number: string;
  ulr_number: string;
  deliveries: ReportDeliveryLogItem[];
}

// ==========================================
// Module 8 - L8.12 Notification & Escalation Pipeline
// ==========================================

export interface NotificationOptionItem {
  code: string;
  label: string;
  description: string;
}

export interface NotificationEventOptionItem {
  code: string;
  label: string;
  default_severity: string;
  target_role: string;
}

export interface EscalationLevelOptionItem {
  code: string;
  label: string;
  default_target_role: string;
  description: string;
}

export interface NotificationEscalationRulesResponse {
  technical_review_overdue_hours: number;
  quality_verification_overdue_hours: number;
  report_release_overdue_hours: number;
  escalation_cooldown_hours: number;
  auto_in_app_enabled: boolean;
  auto_email_on_escalation: boolean;
  auto_whatsapp_on_escalation: boolean;
}

export interface NotificationEscalationMetadataResponse {
  notification_channels: NotificationOptionItem[];
  severity_levels: NotificationOptionItem[];
  escalation_levels: EscalationLevelOptionItem[];
  notification_events: NotificationEventOptionItem[];
  default_sla_rules: NotificationEscalationRulesResponse;
}

export interface InAppNotificationItem {
  id: string;
  recipient_user_id: string;
  target_role_code?: string | null;
  event_code: string;
  severity: string;
  title: string;
  message: string;
  entity_type?: string | null;
  entity_id?: string | null;
  action_url?: string | null;
  channels_dispatched: string[];
  metadata_json?: Record<string, unknown> | null;
  is_read: boolean;
  read_at?: string | null;
  created_at: string;
}

export interface NotificationListResponse {
  items: InAppNotificationItem[];
  total: number;
  unread_count: number;
  page: number;
  page_size: number;
}

export interface MarkNotificationsReadResponse {
  updated_count: number;
  unread_count: number;
}

export interface EscalationLogItem {
  id: string;
  rule_code: string;
  escalation_level: string;
  entity_type: string;
  entity_id: string;
  entity_reference?: string | null;
  current_status: string;
  threshold_hours: number;
  elapsed_hours: number;
  escalated_to_role: string;
  escalated_to_user_id?: string | null;
  triggered_by_user_id?: string | null;
  notification_id?: string | null;
  email_log_id?: string | null;
  channels_dispatched: string[];
  is_resolved: boolean;
  resolved_at?: string | null;
  remarks?: string | null;
  created_at: string;
}

export interface EscalationLogListResponse {
  items: EscalationLogItem[];
  total: number;
  open_count: number;
  page: number;
  page_size: number;
}

export interface RunEscalationSweepResponse {
  evaluated_at: string;
  technical_review_escalations: number;
  quality_verification_escalations: number;
  report_release_escalations: number;
  auto_resolved_count: number;
  total_escalations_triggered: number;
  created_logs: EscalationLogItem[];
}

// ==========================================
// Module 8 - L8.13 Audit Trail & Compliance Export
// ==========================================

export interface AuditOptionItem {
  code: string;
  label: string;
  description: string;
  content_type?: string | null;
}

export interface AuditExportMetadataOptionsResponse {
  export_formats: AuditOptionItem[];
  audit_source_categories: AuditOptionItem[];
  hash_chain_algorithm: string;
  include_data_snapshots_in_json: boolean;
  include_equipment_and_deviations: boolean;
}

export interface AuditTimelineEvent {
  sequence: number;
  timestamp: string;
  category: string;
  source_table: string;
  action: string;
  entity_type: string;
  entity_id?: string | null;
  actor_user_id?: string | null;
  actor_name?: string | null;
  actor_email?: string | null;
  summary: string;
  details: Record<string, unknown>;
  prev_event_hash: string;
  event_hash: string;
}

export interface AuditVersionRecord {
  version_id: string;
  version_number: number;
  revision_number_label?: string | null;
  status: string;
  template_id: string;
  template_version: number;
  pdf_file_key?: string | null;
  pdf_hash_sha256?: string | null;
  pdf_size_bytes?: number | null;
  is_locked: boolean;
  is_superseded: boolean;
  superseded_by_version_id?: string | null;
  amendment_reason?: string | null;
  generated_at: string;
  signed_at?: string | null;
  released_at?: string | null;
}

export interface AuditSignatureRecord {
  signature_id: string;
  report_version_id: string;
  signatory_id: string;
  signatory_name: string;
  designation: string;
  signed_at: string;
  signature_method: string;
  signature_image_hash: string;
  signature_digest?: string | null;
  verification_status: string;
  is_valid: boolean;
}

export interface AuditEquipmentTraceRecord {
  usage_id: string;
  execution_id: string;
  instrument_id: string;
  instrument_name: string;
  serial_number?: string | null;
  calibration_status_at_test: string;
  calibration_valid_until?: string | null;
  is_calibration_valid: boolean;
  override_applied: boolean;
  override_reason?: string | null;
}

export interface AuditDeviationTraceRecord {
  deviation_id: string;
  execution_id: string;
  deviation_type: string;
  severity: string;
  description: string;
  affected_parameter_id?: string | null;
  observed_value?: string | null;
  expected_range?: string | null;
  is_approved: boolean;
}

export interface ReportAuditTrailResponse {
  report_id: string;
  tenant_id: string;
  laboratory_name: string;
  nabl_accreditation_number?: string | null;
  report_number: string;
  ulr_number: string;
  current_status: string;
  archive_status: string;
  retention_policy_code: string;
  retention_until_date?: string | null;
  customer_id?: string | null;
  customer_name?: string | null;
  job_card_id: string;
  job_card_number?: string | null;
  inward_numbers: string[];
  sample_numbers: string[];
  generated_at?: string | null;
  released_at?: string | null;
  exported_at: string;
  hash_chain_algorithm: string;
  tail_event_hash: string;
  bundle_sha256: string;
  total_events: number;
  category_counts: Record<string, number>;
  versions: AuditVersionRecord[];
  signatures: AuditSignatureRecord[];
  equipment_usages: AuditEquipmentTraceRecord[];
  deviations: AuditDeviationTraceRecord[];
  timeline: AuditTimelineEvent[];
}

export interface ReadyJobCardReportItem {
  job_card_id: string;
  job_card_number: string;
  scheduled_date?: string | null;
  customer_name?: string | null;
  sample_numbers: string[];
  test_names: string[];
  verified_datasheet_count: number;
  approved_pending_verify_count: number;
  has_existing_report: boolean;
  existing_report_id?: string | null;
  existing_report_number?: string | null;
  existing_report_status?: string | null;
}

export interface ReadyJobCardReportListResponse {
  items: ReadyJobCardReportItem[];
  total: number;
}

export interface ReportGenerationResult {
  version_id: string;
  report_id: string;
  version_number: number;
  ulr_number: string;
  report_number: string;
  status: string;
  pdf_file_key?: string | null;
  pdf_hash_sha256?: string | null;
  pdf_size_bytes?: number | null;
  quality_invariants_validated: boolean;
  validation_errors?: string[] | null;
  generated_at: string;
}
