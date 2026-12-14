import axios from "axios";

type ErrorNotifier = (message: string) => void;

let errorNotifier: ErrorNotifier | null = null;

// Register global error notifier
export const registerErrorNotifier = (
  notifier: ErrorNotifier | null
): void => {
  errorNotifier = notifier;
};

// Extract error message from backend response
const extractBackendMessage = (detail: unknown): string | null => {
  if (typeof detail === "string") {
    return detail;
  }

  if (Array.isArray(detail)) {
    const messages = detail
      .map((item) => {
        if (
          typeof item === "object" &&
          item !== null &&
          "msg" in item &&
          typeof item.msg === "string"
        ) {
          return item.msg;
        }

        return null;
      })
      .filter((message): message is string => message !== null);

    return messages.length > 0 ? messages.join("، ") : null;
  }

  return null;
};

// Get user-friendly error message
export const getApiErrorMessage = (error: unknown): string => {
  if (!axios.isAxiosError(error)) {
    return error instanceof Error
      ? error.message
      : "خطای غیرمنتظره‌ای رخ داده است.";
  }

  const status = error.response?.status;

  const responseData = error.response?.data as
    | {
        detail?: unknown;
        message?: unknown;
      }
    | undefined;

  const backendMessage =
    extractBackendMessage(responseData?.detail) ??
    extractBackendMessage(responseData?.message);

  if (backendMessage) {
    return translateBackendMessage(backendMessage);
  }

  if (!error.response) {
    return "ارتباط با سرور برقرار نشد. اتصال اینترنت خود را بررسی کنید.";
  }

  switch (status) {
    case 400:
      return "درخواست ارسال‌شده نامعتبر است.";

    case 401:
      return "احراز هویت انجام نشد. لطفاً مجدداً وارد شوید.";

    case 403:
      return "شما اجازه دسترسی به این بخش را ندارید.";

    case 404:
      return "اطلاعات موردنظر پیدا نشد.";

    case 409:
      return "این درخواست با اطلاعات موجود تداخل دارد.";

    case 422:
      return "اطلاعات واردشده معتبر نیستند.";

    case 429:
      return "تعداد درخواست‌ها بیش از حد مجاز است.";

    case 500:
      return "خطای داخلی سرور رخ داده است.";

    case 502:
    case 503:
    case 504:
      return "سرور موقتاً در دسترس نیست.";

    default:
      return "خطایی هنگام ارتباط با سرور رخ داده است.";
  }
};

// Display API error through Snackbar
export const notifyApiError = (error: unknown): void => {
  const message = getApiErrorMessage(error);

  errorNotifier?.(message);
};



const translateBackendMessage = (message: string): string => {
  const translations: Record<string, string> = {
    "Invalid credentials":
      "نام کاربری یا رمز عبور اشتباه است",

    "Account disabled":
      "حساب کاربری شما غیرفعال شده است",

    "Invalid refresh token":
      "اعتبار نشست شما به پایان رسیده است. لطفاً مجدداً وارد شوید",

    "Refresh token expired":
      "نشست شما منقضی شده است. لطفاً مجدداً وارد شوید",

    "User unavailable":
      "حساب کاربری شما در دسترس نیست",

    "Old password is incorrect":
      "رمز عبور فعلی اشتباه است",

    "New password must differ from old password":
      "رمز عبور جدید باید با رمز عبور فعلی متفاوت باشد",

    "Username already taken":
      "این نام کاربری قبلاً ثبت شده است",

    "Email already registered":
      "این ایمیل قبلاً ثبت شده است",

    "Phone already registered":
      "این شماره موبایل قبلاً ثبت شده است",

    "Student number already registered":
      "این شماره دانشجویی قبلاً ثبت شده است",

    "Too many invalid OTP attempts; request a new code":
      "تعداد تلاش‌ها بیش از حد مجاز است. کد تأیید جدید درخواست کنید.",

    "Please wait before requesting another OTP (cooldown 30s)":
      "برای ارسال دوبارهٔ کد، ۳۰ ثانیه صبر کنید.",

    "Invalid OTP":
      "کد تأیید واردشده اشتباه است",

    "OTP expired or not requested":
      "کد تأیید منقضی شده یا درخواستی برای آن ثبت نشده است",

    "Invalid channel":
      "روش ارسال کد تأیید معتبر نیست",

    "Email not found":
      "ایمیل موردنظر پیدا نشد",
  };

  return translations[message.trim()] ?? message;
};
