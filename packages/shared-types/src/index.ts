/**
 * Shared domain type declarations for Imperium LIMS.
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
