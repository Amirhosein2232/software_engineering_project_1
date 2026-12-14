import type { HTMLAttributes, ReactNode } from "react";
import {
  Inbox,
  SearchX,
  WifiOff,
  RefreshCw,
  CircleCheck,
  CircleDashed,
  MessageCircle,
  Loader,
  Info,
  TriangleAlert,
} from "lucide-react";

const statuses = {
  registered: { label: "ثبت‌شده", icon: CircleDashed },
  in_progress: { label: "در حال بررسی", icon: Loader },
  waiting_for_student: { label: "منتظر پاسخ شما", icon: MessageCircle },
  resolved: { label: "حل‌شده", icon: CircleCheck },
};
export function StatusBadge({ status }: { status: keyof typeof statuses }) {
  const { label, icon: Icon } = statuses[status];
  return (
    <span className={`ds-badge ds-badge--${status}`}>
      <Icon size={16} aria-hidden="true" />
      {label}
    </span>
  );
}
export function Alert({
  children,
  tone = "error",
}: {
  children: ReactNode;
  tone?: "error" | "info" | "success" | "warning";
}) {
  const Icon =
    tone === "success" ? CircleCheck : tone === "info" ? Info : TriangleAlert;
  return (
    <div
      className={`ds-alert ds-alert--${tone}`}
      role={tone === "error" ? "alert" : "status"}
    >
      <Icon size={20} aria-hidden="true" />
      <div>{children}</div>
    </div>
  );
}
export function Skeleton({
  className = "",
  ...props
}: HTMLAttributes<HTMLDivElement>) {
  return (
    <div {...props} aria-hidden="true" className={`ds-skeleton ${className}`} />
  );
}
const feedbackIcons = {
  empty: Inbox,
  filtered: SearchX,
  error: WifiOff,
  conflict: RefreshCw,
};
export function EmptyState({
  variant = "empty",
  title,
  description,
  action,
}: {
  variant?: keyof typeof feedbackIcons;
  title: string;
  description: string;
  action?: ReactNode;
}) {
  const Icon = feedbackIcons[variant];
  return (
    <div className="ds-empty">
      <span
        className={
          variant === "error" || variant === "conflict"
            ? "ds-alert--warning"
            : ""
        }
      >
        <Icon size={27} />
      </span>
      <h2>{title}</h2>
      <p>{description}</p>
      {action}
    </div>
  );
}
