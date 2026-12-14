import { useId, useRef } from "react";
import { normalizeDigits } from "../../normalizeDigits";
export function OtpInput({
  value,
  onChange,
  error,
  disabled,
}: {
  value: string;
  onChange: (value: string) => void;
  error?: string;
  disabled?: boolean;
}) {
  const id = useId();
  const input = useRef<HTMLInputElement>(null);
  return (
    <div className="ds-otp-field">
      <label className="sr-only" htmlFor={id}>
        کد تأیید ۶ رقمی
      </label>
      <div
        className={`ds-otp ${error ? "is-invalid" : ""}`}
        dir="ltr"
        onClick={() => input.current?.focus()}
      >
        <input
          ref={input}
          id={id}
          value={value}
          onChange={(event) =>
            onChange(
              normalizeDigits(event.target.value)
                .replace(/\D/g, "")
                .slice(0, 6),
            )
          }
          inputMode="numeric"
          autoComplete="one-time-code"
          onPaste={(event) => {
            event.preventDefault();
            onChange(
              normalizeDigits(event.clipboardData.getData("text"))
                .replace(/\D/g, "")
                .slice(0, 6),
            );
          }}
          onClick={(event) =>
            event.currentTarget.setSelectionRange(value.length, value.length)
          }
          autoFocus
          disabled={disabled}
          aria-invalid={!!error}
          aria-describedby={error ? `${id}-error` : undefined}
        />
        <div className="ds-otp-digits" aria-hidden="true">
          {Array.from({ length: 6 }, (_, index) => (
            <span
              key={index}
              className={
                index === Math.min(value.length, 5) ? "is-current" : ""
              }
            >
              {value[index] ? Number(value[index]).toLocaleString("fa-IR") : ""}
            </span>
          ))}
        </div>
      </div>
      {error && (
        <p id={`${id}-error`} className="ds-field-error">
          {error}
        </p>
      )}
    </div>
  );
}
