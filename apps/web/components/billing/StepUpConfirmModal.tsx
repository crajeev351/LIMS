"use client";

import { Lock } from "lucide-react";
import { ConfirmationDialog } from "@/components/ui/ConfirmationDialog";

interface StepUpConfirmModalProps {
  isOpen: boolean;
  onClose: () => void;
  onConfirm: (data: { reason?: string; confirmationPassword?: string }) => void | Promise<void>;
  title: string;
  description: string;
  confirmText?: string;
  variant?: "primary" | "danger";
  requireReason?: boolean;
  requirePassword?: boolean;
  reasonPlaceholder?: string;
  isLoading?: boolean;
}

export function StepUpConfirmModal({
  isOpen,
  onClose,
  onConfirm,
  title,
  description,
  confirmText = "Authorize & Execute",
  variant = "primary",
  requireReason = true,
  requirePassword = false,
  reasonPlaceholder = "Provide audit reason for this financial action...",
  isLoading = false,
}: StepUpConfirmModalProps) {
  return (
    <ConfirmationDialog
      isOpen={isOpen}
      onClose={onClose}
      onConfirm={onConfirm}
      title={title}
      description={description}
      confirmText={confirmText}
      variant={variant}
      requireReason={requireReason}
      requirePassword={requirePassword}
      reasonPlaceholder={reasonPlaceholder}
      isLoading={isLoading}
      icon={<Lock className="h-5 w-5" />}
    />
  );
}
