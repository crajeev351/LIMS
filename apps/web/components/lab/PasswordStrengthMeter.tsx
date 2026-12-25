"use client";

import { useMemo } from "react";
import { Check, X } from "lucide-react";

interface PasswordStrengthMeterProps {
  password?: string;
  confirmPassword?: string;
  showConfirmCheck?: boolean;
}

export function evaluatePasswordCriteria(password: string = "") {
  const hasMinLength = password.length >= 12 && password.length <= 128;
  const hasUppercase = /[A-Z]/.test(password);
  const hasLowercase = /[a-z]/.test(password);
  const hasDigit = /[0-9]/.test(password);
  const hasSpecial = /[^A-Za-z0-9]/.test(password);
  const hasNoWhitespace = password.length > 0 && password === password.trim();

  let passedCount = 0;
  if (hasMinLength) passedCount++;
  if (hasUppercase) passedCount++;
  if (hasLowercase) passedCount++;
  if (hasDigit) passedCount++;
  if (hasSpecial) passedCount++;

  let label = "Very Weak";
  let color = "bg-status-error";
  let textColor = "text-status-error";
  let width = "w-1/5";

  if (passedCount >= 5 && hasNoWhitespace) {
    label = "Very Strong";
    color = "bg-status-success";
    textColor = "text-status-success-ink";
    width = "w-full";
  } else if (passedCount === 4) {
    label = "Strong";
    color = "bg-status-success";
    textColor = "text-status-success-ink";
    width = "w-4/5";
  } else if (passedCount === 3) {
    label = "Fair";
    color = "bg-signal-yellow";
    textColor = "text-status-warning-ink";
    width = "w-3/5";
  } else if (passedCount === 2) {
    label = "Moderate";
    color = "bg-signal-yellow";
    textColor = "text-status-warning-ink";
    width = "w-2/5";
  }

  const isValid =
    hasMinLength && hasUppercase && hasLowercase && hasDigit && hasSpecial && hasNoWhitespace;

  return {
    hasMinLength,
    hasUppercase,
    hasLowercase,
    hasDigit,
    hasSpecial,
    hasNoWhitespace,
    isValid,
    score: passedCount,
    label,
    color,
    textColor,
    width,
  };
}

export function PasswordStrengthMeter({
  password = "",
  confirmPassword,
  showConfirmCheck = true,
}: PasswordStrengthMeterProps) {
  const criteria = useMemo(() => evaluatePasswordCriteria(password), [password]);
  const passwordsMatch =
    confirmPassword !== undefined && password.length > 0 && password === confirmPassword;

  return (
    <div className="space-y-3 pt-1">
      {/* Visual Strength Bar */}
      <div className="space-y-1.5">
        <div className="flex justify-between items-center text-2xs">
          <span className="font-medium text-ink-subtle">Security Strength</span>
          <span className={`font-bold ${criteria.textColor}`}>{criteria.label}</span>
        </div>
        <div className="h-1.5 w-full bg-surface-muted rounded-full overflow-hidden flex gap-1 p-0.5">
          <div
            className={`h-full rounded-full transition-all duration-300 ${criteria.color} ${criteria.width}`}
          />
        </div>
      </div>

      {/* Rules Checklist */}
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-1.5 text-2xs text-ink-subtle">
        <div className="flex items-center gap-1.5">
          {criteria.hasMinLength ? (
            <Check className="w-3.5 h-3.5 text-status-success shrink-0" />
          ) : (
            <X className="w-3.5 h-3.5 text-ink-subtle/40 shrink-0" />
          )}
          <span className={criteria.hasMinLength ? "text-ink font-medium" : "text-ink-subtle"}>
            At least 12 characters
          </span>
        </div>

        <div className="flex items-center gap-1.5">
          {criteria.hasUppercase ? (
            <Check className="w-3.5 h-3.5 text-status-success shrink-0" />
          ) : (
            <X className="w-3.5 h-3.5 text-ink-subtle/40 shrink-0" />
          )}
          <span className={criteria.hasUppercase ? "text-ink font-medium" : "text-ink-subtle"}>
            Uppercase letter (A-Z)
          </span>
        </div>

        <div className="flex items-center gap-1.5">
          {criteria.hasLowercase ? (
            <Check className="w-3.5 h-3.5 text-status-success shrink-0" />
          ) : (
            <X className="w-3.5 h-3.5 text-ink-subtle/40 shrink-0" />
          )}
          <span className={criteria.hasLowercase ? "text-ink font-medium" : "text-ink-subtle"}>
            Lowercase letter (a-z)
          </span>
        </div>

        <div className="flex items-center gap-1.5">
          {criteria.hasDigit ? (
            <Check className="w-3.5 h-3.5 text-status-success shrink-0" />
          ) : (
            <X className="w-3.5 h-3.5 text-ink-subtle/40 shrink-0" />
          )}
          <span className={criteria.hasDigit ? "text-ink font-medium" : "text-ink-subtle"}>
            Numeric digit (0-9)
          </span>
        </div>

        <div className="flex items-center gap-1.5">
          {criteria.hasSpecial ? (
            <Check className="w-3.5 h-3.5 text-status-success shrink-0" />
          ) : (
            <X className="w-3.5 h-3.5 text-ink-subtle/40 shrink-0" />
          )}
          <span className={criteria.hasSpecial ? "text-ink font-medium" : "text-ink-subtle"}>
            Special symbol (!@#$%^&*)
          </span>
        </div>

        {showConfirmCheck && confirmPassword !== undefined && (
          <div className="flex items-center gap-1.5">
            {passwordsMatch ? (
              <Check className="w-3.5 h-3.5 text-status-success shrink-0" />
            ) : (
              <X className="w-3.5 h-3.5 text-ink-subtle/40 shrink-0" />
            )}
            <span className={passwordsMatch ? "text-ink font-medium" : "text-ink-subtle"}>
              Passwords match
            </span>
          </div>
        )}
      </div>
    </div>
  );
}
