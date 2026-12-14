import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useAuth } from "../../auth/AuthContext";
import { signupEmailSchema, signupPhoneSchema } from "../../auth/auth.schemas";
import {
  requestSignupEmailOTP,
  requestSignupPhoneOTP,
} from "../../auth/auth.api";
import { getApiErrorMessage } from "../../api/error-handler";
import { AuthLayout } from "./AuthLayout";
import { Button } from "../ui/Button";
import { TextField } from "../ui/TextField";
import { Alert } from "../ui/Feedback";
import { ContactTabs, type ContactMethod } from "../ui/ContactTabs";
import { normalizeDigits } from "../../normalizeDigits";
import { OtpInput } from "../ui/OtpInput";

const initialValues = {
  email: "",
  phone_number: "",
  username: "",
  password: "",
  full_name: "",
  student_number: "",
};
const OTP_VALIDITY_SECONDS = 120;
const OTP_RESEND_SECONDS = 30;
function formatTime(seconds: number) {
  return `${Math.floor(seconds / 60)
    .toString()
    .padStart(2, "0")}:${(seconds % 60).toString().padStart(2, "0")}`.replace(
    /\d/g,
    (digit) => Number(digit).toLocaleString("fa-IR"),
  );
}

async function sendCode(method: ContactMethod, contact: string) {
  const response =
    method === "email"
      ? await requestSignupEmailOTP({ email: contact })
      : await requestSignupPhoneOTP({ phone_number: contact });
  if (!response.sent) throw new Error("ارسال کد انجام نشد. دوباره تلاش کنید.");
  return Date.now();
}

export default function SignupForm() {
  const [method, setMethod] = useState<ContactMethod>("email");
  const [step, setStep] = useState<"details" | "otp">("details");
  const [values, setValues] = useState(initialValues);
  const [code, setCode] = useState("");
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const requestInFlight = useRef(false);
  const [sentTimes, setSentTimes] = useState<Record<string, number>>({});
  const [now, setNow] = useState(Date.now);
  const { signUpWithEmail, signUpWithPhone } = useAuth();
  const navigate = useNavigate();
  const contact =
    method === "email"
      ? values.email.trim().toLowerCase()
      : values.phone_number.replace(/\s/g, "");
  const sentAt = Object.hasOwn(sentTimes, contact) ? sentTimes[contact] : 0;
  const elapsed = Math.max(0, Math.floor((now - sentAt) / 1000));
  const expiresIn = Math.max(0, OTP_VALIDITY_SECONDS - elapsed);
  const resendIn = Math.max(0, OTP_RESEND_SECONDS - elapsed);

  const ticking = expiresIn > 0;
  useEffect(() => {
    if (!sentAt || !ticking) return;
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, [sentAt, ticking]);

  function update(name: keyof typeof values, value: string) {
    setNow(Date.now());
    setValues((current) => ({ ...current, [name]: value }));
    setErrors((current) => ({ ...current, [name]: "" }));
    setError("");
  }

  async function requestCode() {
    if (requestInFlight.current) return;
    const schema =
      method === "email"
        ? signupEmailSchema.omit({ otp_code: true })
        : signupPhoneSchema.omit({ otp_code: true });
    const result = schema.safeParse({
      ...values,
      phone_number: values.phone_number.replace(/\s/g, ""),
    });
    if (!result.success) {
      setErrors(
        Object.fromEntries(
          result.error.issues.map((issue) => [
            String(issue.path[0]),
            issue.message,
          ]),
        ),
      );
      return;
    }
    if (resendIn > 0) {
      setErrors({});
      setError("");
      setStep("otp");
      return;
    }
    requestInFlight.current = true;
    setBusy(true);
    setError("");
    setErrors({});
    try {
      const time = await sendCode(method, contact);
      setSentTimes((previous) => ({ ...previous, [contact]: time }));
      setNow(time);
      setCode("");
      setStep("otp");
    } catch (cause) {
      setError(getApiErrorMessage(cause));
    } finally {
      setBusy(false);
      requestInFlight.current = false;
    }
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (step === "details") {
      await requestCode();
      return;
    }
    if (requestInFlight.current) return;
    if (!expiresIn) {
      setError("اعتبار کد به پایان رسیده است. کد جدید درخواست کنید.");
      return;
    }
    const payload = {
      ...values,
      [method === "email" ? "email" : "phone_number"]: contact,
      otp_code: code,
    };
    const result = (
      method === "email" ? signupEmailSchema : signupPhoneSchema
    ).safeParse(payload);
    if (!result.success) {
      setErrors(
        Object.fromEntries(
          result.error.issues.map((issue) => [
            String(issue.path[0]),
            issue.message,
          ]),
        ),
      );
      return;
    }
    requestInFlight.current = true;
    setBusy(true);
    setError("");
    setErrors({});
    try {
      if ("email" in result.data) await signUpWithEmail(result.data);
      else await signUpWithPhone(result.data);
      navigate("/dashboard", { replace: true });
    } catch (cause) {
      setError(getApiErrorMessage(cause));
    } finally {
      setBusy(false);
      requestInFlight.current = false;
    }
  }

  function editDetails() {
    setStep("details");
    setCode("");
    setErrors({});
    setError("");
  }
  const isOtp = step === "otp";
  return (
    <AuthLayout
      onBack={() => {
        if (!busy) {
          if (isOtp) editDetails();
          else navigate("/login");
        }
      }}
      variant={isOtp ? "otp" : "signup"}
      title={
        isOtp
          ? method === "email"
            ? "تأیید آدرس ایمیل"
            : "تأیید شماره موبایل"
          : "ساخت حساب دانشجویی"
      }
      description={
        isOtp
          ? `کد ۶ رقمی ارسال‌شده به این ${method === "email" ? "آدرس" : "شماره"} را وارد کنید.`
          : "برای دریافت کد تأیید، یک راه تماس انتخاب کنید."
      }
    >
      <form
        className={isOtp ? "otp-form" : "signup-form"}
        onSubmit={submit}
        noValidate
      >
        {isOtp ? (
          <>
            <div className="otp-contact">
              <bdi dir="ltr">
                {method === "phone"
                  ? contact.replace(/^(09\d{2})(\d{3})(\d{4})$/, "$1 $2 $3")
                  : contact}
              </bdi>
              <Button variant="text" onClick={editDetails} disabled={busy}>
                {method === "email" ? "ویرایش ایمیل" : "ویرایش شماره"}
              </Button>
            </div>
            <OtpInput
              value={code}
              onChange={(value) => {
                setCode(value);
                setErrors({});
                setError("");
              }}
              error={errors.otp_code}
              disabled={busy}
            />
            <div className="otp-timers">
              <span>
                {expiresIn
                  ? `اعتبار کد  ${formatTime(expiresIn)}`
                  : "اعتبار کد به پایان رسید"}
              </span>
              <Button
                variant="text"
                onClick={requestCode}
                disabled={busy || resendIn > 0}
              >
                {resendIn
                  ? `ارسال مجدد تا ${formatTime(resendIn)}`
                  : "ارسال مجدد کد"}
              </Button>
            </div>
            {error && <Alert>{error}</Alert>}
            <div className="auth-actions">
              <Button type="submit" loading={busy} disabled={!expiresIn}>
                تأیید و ثبت‌نام
              </Button>
            </div>
          </>
        ) : (
          <>
            <ContactTabs
              value={method}
              disabled={busy}
              onChange={(value) => {
                setNow(Date.now());
                setMethod(value);
                setErrors({});
                setError("");
              }}
            />
            {method === "email" ? (
              <TextField
                label="ایمیل"
                name="email"
                type="email"
                placeholder="niloufar@example.com"
                autoComplete="email"
                dir="ltr"
                value={values.email}
                onChange={(event) => update("email", event.target.value)}
                error={errors.email}
                disabled={busy}
              />
            ) : (
              <TextField
                label="شماره موبایل"
                name="phone_number"
                type="tel"
                placeholder="0912 000 0000"
                autoComplete="tel"
                dir="ltr"
                value={values.phone_number}
                onChange={(event) =>
                  update("phone_number", normalizeDigits(event.target.value))
                }
                error={errors.phone_number}
                disabled={busy}
              />
            )}
            <TextField
              label="نام کاربری"
              name="username"
              placeholder="niloufar_ahmadi"
              autoComplete="username"
              dir="ltr"
              value={values.username}
              onChange={(event) => update("username", event.target.value)}
              error={errors.username}
              disabled={busy}
            />
            <TextField
              label="رمز عبور"
              name="password"
              type="password"
              placeholder="حداقل ۸ نویسه شامل حرف و رقم"
              autoComplete="new-password"
              dir="ltr"
              value={values.password}
              onChange={(event) => update("password", event.target.value)}
              error={errors.password}
              disabled={busy}
            />
            <div className="auth-field-row">
              <TextField
                label="نام کامل (اختیاری)"
                name="full_name"
                autoComplete="name"
                placeholder="نیلوفر احمدی"
                value={values.full_name}
                onChange={(event) => update("full_name", event.target.value)}
                error={errors.full_name}
                disabled={busy}
              />
              <TextField
                label="شماره دانشجویی (اختیاری)"
                name="student_number"
                inputMode="numeric"
                dir="ltr"
                placeholder="۱۱ رقم"
                value={values.student_number}
                onChange={(event) =>
                  update("student_number", normalizeDigits(event.target.value))
                }
                error={errors.student_number}
                disabled={busy}
              />
            </div>
            {error && <Alert>{error}</Alert>}
            <div className="auth-actions">
              <Button type="submit" loading={busy}>
                {resendIn ? "وارد کردن کد" : "دریافت کد تأیید"}
              </Button>
              <Link to="/login">ورود به حساب</Link>
            </div>
          </>
        )}
      </form>
    </AuthLayout>
  );
}
