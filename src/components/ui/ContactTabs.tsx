export type ContactMethod = "email" | "phone";
export function ContactTabs({
  value,
  onChange,
  disabled,
}: {
  value: ContactMethod;
  onChange: (value: ContactMethod) => void;
  disabled?: boolean;
}) {
  return (
    <div
      className="ds-contact-tabs"
      role="group"
      aria-label="روش دریافت کد تأیید"
    >
      {(
        [
          ["email", "ایمیل"],
          ["phone", "شماره موبایل"],
        ] as const
      ).map(([method, label]) => (
        <button
          key={method}
          type="button"
          disabled={disabled}
          aria-pressed={value === method}
          onClick={() => onChange(method)}
        >
          {label}
        </button>
      ))}
    </div>
  );
}
