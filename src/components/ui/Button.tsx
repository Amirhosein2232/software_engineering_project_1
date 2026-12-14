import type { ButtonHTMLAttributes } from "react";
import { Loader, Plus, Trash2, ArrowUpLeft } from "lucide-react";

type Props = ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: "primary" | "create" | "secondary" | "quiet" | "danger" | "text";
  loading?: boolean;
};

export function Button({
  variant = "primary",
  loading,
  disabled,
  className = "",
  children,
  type = "button",
  ...props
}: Props) {
  const Icon = loading
    ? Loader
    : {
        create: Plus,
        secondary: ArrowUpLeft,
        danger: Trash2,
        primary: null,
        quiet: null,
        text: null,
      }[variant];
  return (
    <button
      {...props}
      type={type}
      disabled={disabled || loading}
      aria-busy={loading || undefined}
      className={`ds-button ds-button--${variant === "create" ? "primary" : variant} ${className}`}
    >
      {Icon && (
        <Icon
          size={20}
          className={loading ? "ds-spinner" : undefined}
          aria-hidden="true"
        />
      )}
      {children}
    </button>
  );
}
