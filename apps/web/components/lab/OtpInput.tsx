"use client";

import { useEffect, useState, type ChangeEvent } from "react";
import { Clock, RefreshCw, ShieldCheck } from "lucide-react";

interface OtpInputProps {
  value: string;
  onChange: (otp: string) => void;
  onResendOtp?: () => Promise<void>;
  disabled?: boolean;
  error?: string;
  cooldownSeconds?: number;
}

export function OtpInput({
  value,
  onChange,
  onResendOtp,
  disabled = false,
  error,
  cooldownSeconds = 60,
}: OtpInputProps) {
  const [secondsRemaining, setSecondsRemaining] = useState(cooldownSeconds);
  const [isResending, setIsResending] = useState(false);

  useEffect(() => {
    if (secondsRemaining <= 0) return;
    const interval = setInterval(() => {
      setSecondsRemaining((prev) => (prev > 0 ? prev - 1 : 0));
    }, 1000);
    return () => clearInterval(interval);
  }, [secondsRemaining]);

  const handleInputChange = (e: ChangeEvent<HTMLInputElement>) => {
    const digits = e.target.value.replace(/\D/g, "").slice(0, 6);
    onChange(digits);
  };

  const handleResend = async () => {
    if (secondsRemaining > 0 || !onResendOtp || isResending) return;
    setIsResending(true);
    try {
      await onResendOtp();
      setSecondsRemaining(cooldownSeconds);
    } finally {
      setIsResending(false);
    }
  };

  return (
    <div className="space-y-3 w-full">
      <div className="flex justify-between items-center">
        <label
          htmlFor="activation_otp_code"
          className="block text-xs font-semibold text-ink tracking-wide"
        >
          6-Digit Security Code (OTP)
        </label>
        {onResendOtp && (
          <button
            type="button"
            onClick={handleResend}
            disabled={secondsRemaining > 0 || isResending || disabled}
            className="text-2xs font-semibold text-primary hover:text-primary-700 disabled:text-ink-subtle disabled:cursor-not-allowed inline-flex items-center gap-1 transition"
          >
            {isResending ? (
              <RefreshCw className="w-3 h-3 animate-spin" />
            ) : secondsRemaining > 0 ? (
              <>
                <Clock className="w-3 h-3" />
                <span>Resend in {secondsRemaining}s</span>
              </>
            ) : (
              <>
                <RefreshCw className="w-3 h-3" />
                <span>Resend Code</span>
              </>
            )}
          </button>
        )}
      </div>

      <div className="relative rounded-xl ">
        <div className="absolute inset-y-0 left-0 pl-3.5 flex items-center pointer-events-none text-ink-subtle">
          <ShieldCheck className="w-4 h-4" />
        </div>

        <input
          id="activation_otp_code"
          type="text"
          inputMode="numeric"
          pattern="\d{6}"
          maxLength={6}
          autoComplete="one-time-code"
          autoCorrect="off"
          spellCheck={false}
          value={value}
          onChange={handleInputChange}
          disabled={disabled}
          placeholder="••••••"
          className={`w-full pl-10 pr-4 py-2.5 bg-white border rounded-xl text-center text-lg font-mono tracking-widest text-ink placeholder:text-ink-subtle focus:outline-hidden focus:ring-2 transition disabled:bg-surface-muted disabled:text-ink-subtle ${
            error
              ? "border-status-error focus:border-status-error focus:ring-status-error/10"
              : "border-line focus:border-primary focus:ring-primary/10"
          }`}
        />
      </div>

      {error ? (
        <p className="text-2xs text-status-error font-medium">{error}</p>
      ) : (
        <p className="text-2xs text-ink-subtle text-center">
          Enter the single-use 6-digit verification code dispatched to your registered email
        </p>
      )}
    </div>
  );
}
