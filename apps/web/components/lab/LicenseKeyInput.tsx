"use client";

import { useId, type ChangeEvent } from "react";
import { KeyRound } from "lucide-react";

interface LicenseKeyInputProps {
  value: string;
  onChange: (raw16DigitValue: string) => void;
  disabled?: boolean;
  error?: string;
  id?: string;
  label?: string;
  placeholder?: string;
}

export function formatLicenseKeyWithSpaces(raw: string): string {
  // Extract strictly digits up to 16
  const digits = raw.replace(/\D/g, "").slice(0, 16);
  // Split into chunks of 4
  const chunks = digits.match(/.{1,4}/g);
  return chunks ? chunks.join(" ") : digits;
}

export function LicenseKeyInput({
  value,
  onChange,
  disabled = false,
  error,
  id,
  label = "16-Digit License Key",
  placeholder = "4829 1736 2058 4197",
}: LicenseKeyInputProps) {
  const generatedId = useId();
  const inputId = id || generatedId;

  const handleChange = (e: ChangeEvent<HTMLInputElement>) => {
    const rawDigits = e.target.value.replace(/\D/g, "").slice(0, 16);
    onChange(rawDigits);
  };

  const formattedDisplay = formatLicenseKeyWithSpaces(value);

  return (
    <div className="space-y-1.5 w-full">
      {label && (
        <label
          htmlFor={inputId}
          className="block text-xs font-semibold text-[#0E0E0F] tracking-wide"
        >
          {label}
        </label>
      )}

      <div className="relative rounded-xl shadow-2xs">
        <div className="absolute inset-y-0 left-0 pl-3.5 flex items-center pointer-events-none text-[#8794A2]">
          <KeyRound className="w-4 h-4" />
        </div>

        <input
          id={inputId}
          type="text"
          inputMode="numeric"
          autoComplete="off"
          autoCorrect="off"
          spellCheck={false}
          data-lpignore="true"
          data-form-type="other"
          name="license_activation_key_no_autocomplete"
          value={formattedDisplay}
          onChange={handleChange}
          disabled={disabled}
          placeholder={placeholder}
          className={`w-full pl-10 pr-4 py-2.5 bg-white border rounded-xl text-sm font-mono tracking-widest text-[#0E0E0F] placeholder:text-[#8794A2] placeholder:font-mono focus:outline-hidden focus:ring-2 transition disabled:bg-[#EDF0F3] disabled:text-[#8794A2] ${
            error
              ? "border-[#EF4444] focus:border-[#EF4444] focus:ring-[#EF4444]/10"
              : "border-[#EDF0F3] focus:border-[#003EED] focus:ring-[#003EED]/10"
          }`}
        />
      </div>

      {error ? (
        <p className="text-2xs text-[#EF4444] font-medium">{error}</p>
      ) : (
        <p className="text-2xs text-[#8794A2]">
          Format: 16 digits provided in your Imperium Official onboarding notification
        </p>
      )}
    </div>
  );
}
