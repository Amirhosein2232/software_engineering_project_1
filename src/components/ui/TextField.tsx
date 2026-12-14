import {
  useId,
  useState,
  type InputHTMLAttributes,
  type ReactNode,
} from "react";
import { Eye, EyeOff } from "lucide-react";

type Props = InputHTMLAttributes<HTMLInputElement> & {
  label: string;
  error?: string;
  hint?: string;
  icon?: ReactNode;
};

export function TextField({
  label,
  error,
  hint,
  icon,
  type = "text",
  id,
  className = "",
  ...props
}: Props) {
  const generatedId = useId();
  const inputId = id ?? generatedId;
  const [visible, setVisible] = useState(false);
  const password = type === "password";
  return (
    <div className={`ds-field ${className}`}>
      <label htmlFor={inputId}>{label}</label>
      <div className={`ds-input-wrap ${error ? "is-invalid" : ""}`}>
        <input
          {...props}
          id={inputId}
          type={password && visible ? "text" : type}
          aria-invalid={!!error}
          aria-describedby={error || hint ? `${inputId}-help` : undefined}
          className={password || icon ? "has-icon" : ""}
        />
        {password ? (
          <button
            type="button"
            className="ds-input-icon"
            aria-label={visible ? "پنهان کردن رمز عبور" : "نمایش رمز عبور"}
            aria-pressed={visible}
            onClick={() => setVisible(!visible)}
          >
            {visible ? <EyeOff size={18} /> : <Eye size={18} />}
          </button>
        ) : (
          icon && <span className="ds-input-icon">{icon}</span>
        )}
      </div>
      {(error || hint) && (
        <p
          id={`${inputId}-help`}
          className={error ? "ds-field-error" : "ds-field-hint"}
        >
          {error || hint}
        </p>
      )}
    </div>
  );
}
