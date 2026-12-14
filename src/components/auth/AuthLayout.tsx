import { Link } from "react-router-dom";
import { ArrowRight, Menu } from "lucide-react";
import type { ReactNode } from "react";
import { CircleCheck, GraduationCap, MessagesSquare } from "lucide-react";
import { CategoryTile } from "../ui/CategoryTile";
import { StatusBadge } from "../ui/Feedback";
function SupportJourney() {
  return (
    <aside className="support-journey" aria-hidden="true">
      <div className="journey-orbit orbit-one" />
      <div className="journey-orbit orbit-two" />
      <div className="journey-orbit orbit-three" />
      <GraduationCap className="journey-cap" size={66} strokeWidth={1.6} />
      <div className="journey-heading">
        <h2>پشتیبانی دانشگاه</h2>
        <p>از ثبت درخواست تا دریافت پاسخ</p>
      </div>
      <span className="journey-dot dot-one" />
      <span className="journey-dot dot-two" />
      <div className="journey-request">
        <div className="journey-request-title">
          <CategoryTile category="education" showLabel={false} />
          <strong>خطای ورود به سامانهٔ بهستان</strong>
        </div>
        <div className="journey-request-meta">
          <code>T-20261212-A3F9K2</code>
          <StatusBadge status="registered" />
        </div>
      </div>
      <div className="journey-reply">
        <div>
          <MessagesSquare size={30} />
          <strong>پاسخ پشتیبانی</strong>
        </div>
        <p>دسترسی شما به سامانه برقرار شد.</p>
      </div>
      <div className="journey-resolved">
        <CircleCheck size={28} />
        <strong>درخواست حل شد</strong>
      </div>
    </aside>
  );
}
export function AuthLayout({
  children,
  title,
  description,
  onBack,
  variant = "login",
}: {
  onBack?: () => void;
  children: ReactNode;
  title: string;
  description: string;
  variant?: "login" | "signup" | "otp";
}) {
  return (
    <main className={`auth-layout auth-layout--${variant}`} dir="rtl">
      <SupportJourney />
      <section className="auth-content" aria-labelledby="auth-title">
        <div className="auth-brand">
          <span className="brand-mark">
            <MessagesSquare size={26} />
            <i />
          </span>
          <span>دانش‌یار</span>
          {variant !== "login" && (
            <details className="auth-menu">
              <summary aria-label="منو">
                <Menu size={26} />
              </summary>
              <nav>
                <Link to="/login">ورود به حساب</Link>
                <Link to="/signup" onClick={onBack}>
                  ساخت حساب دانشجویی
                </Link>
              </nav>
            </details>
          )}
        </div>
        <header className="auth-heading">
          {variant !== "login" && (
            <button
              type="button"
              className="auth-back"
              aria-label="بازگشت"
              onClick={onBack}
            >
              <ArrowRight />
            </button>
          )}
          <h1 id="auth-title">{title}</h1>
          <p>{description}</p>
          {variant === "otp" && (
            <p className="mobile-instruction">
              کد ۶ رقمی ارسال‌شده را وارد کنید
            </p>
          )}
        </header>
        {children}
      </section>
    </main>
  );
}
