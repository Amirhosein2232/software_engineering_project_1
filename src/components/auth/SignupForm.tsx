import { useState } from "react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { useSnackbar } from "notistack";
import { useNavigate } from "react-router-dom";
import { z } from "zod";

import {
  Box,
  Button,
  CircularProgress,
  Paper,
  TextField,
  ToggleButton,
  ToggleButtonGroup,
  Typography,
} from "@mui/material";

import { useAuth } from "../../auth/AuthContext";

import {
  signupEmailSchema,
  signupPhoneSchema,
  emailOTPSchema,
  phoneOTPSchema,
} from "../../auth/auth.schemas";

import {
  requestSignupEmailOTP,
  requestSignupPhoneOTP,
} from "../../auth/auth.api";


type SignupMethod = "email" | "phone";
type SignupStep = "details" | "otp";

type EmailInput = z.input<typeof signupEmailSchema>;
type PhoneInput = z.input<typeof signupPhoneSchema>;

type EmailOutput = z.output<typeof signupEmailSchema>;
type PhoneOutput = z.output<typeof signupPhoneSchema>;


const SignupForm = () => {
  const [method, setMethod] = useState<SignupMethod>("email");

  const [step, setStep] = useState<SignupStep>("details");

  const [isRequestingOtp, setIsRequestingOtp] = useState(false);

  const { signUpWithEmail, signUpWithPhone } = useAuth();

  const { enqueueSnackbar } = useSnackbar();

  const navigate = useNavigate();


  const emailForm = useForm<EmailInput, unknown, EmailOutput>({
    resolver: zodResolver(signupEmailSchema),

    defaultValues: {
      username: "",
      password: "",
      email: "",
      otp_code: "",
      full_name: "",
      student_number: "",
    },
  });


  const phoneForm = useForm<PhoneInput, unknown, PhoneOutput>({
    resolver: zodResolver(signupPhoneSchema),

    defaultValues: {
      username: "",
      password: "",
      phone_number: "",
      otp_code: "",
      full_name: "",
      student_number: "",
    },
  });


  const handleEmailOtpRequest = async () => {
    const result = emailOTPSchema.safeParse({
      email: emailForm.getValues("email"),
    });

    if (!result.success) {
      emailForm.setError("email", {
        type: "manual",
        message: result.error.issues[0]?.message,
      });

      return;
    }

    setIsRequestingOtp(true);

    try {
      await requestSignupEmailOTP({
        email: result.data.email,
      });

      setStep("otp");

      enqueueSnackbar(
        "کد تأیید درخواست شد. در نسخه فعلی کد در ترمینال بک‌اند چاپ می‌شود.",
        { variant: "success" },
      );
    } catch {
      // API errors are handled by the Axios interceptor.
    } finally {
      setIsRequestingOtp(false);
    }
  };


  const handlePhoneOtpRequest = async () => {
    const result = phoneOTPSchema.safeParse({
      phone_number: phoneForm.getValues("phone_number"),
    });

    if (!result.success) {
      phoneForm.setError("phone_number", {
        type: "manual",
        message: result.error.issues[0]?.message,
      });

      return;
    }

    setIsRequestingOtp(true);

    try {
      await requestSignupPhoneOTP({
        phone_number: result.data.phone_number,
      });

      setStep("otp");

      enqueueSnackbar(
        "کد تأیید درخواست شد. در نسخه فعلی کد در ترمینال بک‌اند چاپ می‌شود.",
        { variant: "success" },
      );
    } catch {
      // API errors are handled by the Axios interceptor.
    } finally {
      setIsRequestingOtp(false);
    }
  };


  const handleEmailSignup = async (values: EmailOutput) => {
    try {
      await signUpWithEmail(values);

      enqueueSnackbar("ثبت‌نام با موفقیت انجام شد.", { variant: "success" });

      navigate("/dashboard", { replace: true });
    } catch {
      // API errors are handled by the Axios interceptor.
    }
  };


  const handlePhoneSignup = async (values: PhoneOutput) => {
    try {
      await signUpWithPhone(values);

      enqueueSnackbar("ثبت‌نام با موفقیت انجام شد.", { variant: "success" });

      navigate("/dashboard", { replace: true });
    } catch {
      // API errors are handled by the Axios interceptor.
    }
  };

  const handleEmailInvalid = (errors: typeof emailForm.formState.errors) => {
    console.error("Email signup validation errors:", errors);

    const firstError = Object.values(errors).find((error) => error?.message);

    enqueueSnackbar(
      firstError?.message ?? "لطفاً اطلاعات ثبت‌نام را بررسی کنید.",
      { variant: "error" },
    );
  };


  const handlePhoneInvalid = (errors: typeof phoneForm.formState.errors) => {
    console.error("Phone signup validation errors:", errors);

    const firstError = Object.values(errors).find((error) => error?.message);

    enqueueSnackbar(
      firstError?.message ?? "لطفاً اطلاعات ثبت‌نام را بررسی کنید.",
      { variant: "error" },
    );
  };


  const handleMethodChange = (
    _event: React.MouseEvent<HTMLElement>,
    newMethod: SignupMethod | null,
  ) => {
    if (!newMethod) return;

    setMethod(newMethod);
    setStep("details");

    emailForm.setValue("otp_code", "");
    phoneForm.setValue("otp_code", "");
  };


  const handleBack = () => {
    setStep("details");

    if (method === "email") {
      emailForm.setValue("otp_code", "");
    } else {
      phoneForm.setValue("otp_code", "");
    }
  };


  return (
    <Box
      dir="rtl"
      sx={{
        minHeight: "100vh",
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
        bgcolor: "#f5f6fa",
        p: 2,
      }}
    >
      <Paper
        elevation={3}
        sx={{
          width: "100%",
          maxWidth: 460,
          p: 4,
          borderRadius: 3,
        }}
      >
        {/* Header */}

        <Box sx={{ textAlign: "center", mb: 3 }}>
          <Typography variant="h5" sx={{ fontWeight: 700 }} gutterBottom>
            ایجاد حساب کاربری
          </Typography>

          <Typography variant="body2" color="text.secondary">
            برای ثبت‌نام اطلاعات خود را وارد کنید.
          </Typography>
        </Box>

        {/* Signup Method */}

        <ToggleButtonGroup
          value={method}
          exclusive
          fullWidth
          onChange={handleMethodChange}
          sx={{ mb: 3 }}
        >
          <ToggleButton value="email">ثبت‌نام با ایمیل</ToggleButton>

          <ToggleButton value="phone">ثبت‌نام با موبایل</ToggleButton>
        </ToggleButtonGroup>

        {/* Email Form */}

        {method === "email" && (
          <Box
            component="form"
            onSubmit={emailForm.handleSubmit(
              handleEmailSignup,
              handleEmailInvalid,
            )}
            noValidate
          >
            {step === "details" ? (
              <>
                <TextField
                  {...emailForm.register("email")}
                  label="ایمیل"
                  fullWidth
                  autoComplete="email"
                  error={!!emailForm.formState.errors.email}
                  helperText={emailForm.formState.errors.email?.message}
                  sx={{ mb: 2 }}
                  slotProps={{
                    htmlInput: { dir: "ltr" },
                  }}
                />

                <TextField
                  {...emailForm.register("username")}
                  label="نام کاربری"
                  fullWidth
                  error={!!emailForm.formState.errors.username}
                  helperText={emailForm.formState.errors.username?.message}
                  sx={{ mb: 2 }}
                  slotProps={{
                    htmlInput: { dir: "ltr" },
                  }}
                />

                <TextField
                  {...emailForm.register("password")}
                  label="رمز عبور"
                  type="password"
                  fullWidth
                  autoComplete="new-password"
                  error={!!emailForm.formState.errors.password}
                  helperText={emailForm.formState.errors.password?.message}
                  sx={{ mb: 2 }}
                  slotProps={{
                    htmlInput: { dir: "ltr" },
                  }}
                />

                <TextField
                  {...emailForm.register("full_name")}
                  label="نام و نام خانوادگی"
                  fullWidth
                  error={!!emailForm.formState.errors.full_name}
                  helperText={emailForm.formState.errors.full_name?.message}
                  sx={{ mb: 2 }}
                />

                <TextField
                  {...emailForm.register("student_number")}
                  label="شماره دانشجویی (اختیاری)"
                  fullWidth
                  error={!!emailForm.formState.errors.student_number}
                  helperText={
                    emailForm.formState.errors.student_number?.message
                  }
                  sx={{ mb: 3 }}
                  slotProps={{
                    htmlInput: {
                      dir: "ltr",
                      inputMode: "numeric",
                    },
                  }}
                />

                <Button
                  type="button"
                  variant="contained"
                  fullWidth
                  size="large"
                  disabled={isRequestingOtp}
                  onClick={handleEmailOtpRequest}
                >
                  {isRequestingOtp ? (
                    <CircularProgress size={24} color="inherit" />
                  ) : (
                    "درخواست کد تأیید"
                  )}
                </Button>
              </>
            ) : (
              <>
                <Typography
                  variant="body2"
                  color="text.secondary"
                  sx={{ mb: 2 }}
                >
                  کد ۶ رقمی ارسال‌شده به ایمیل خود را وارد کنید.
                </Typography>

                <TextField
                  {...emailForm.register("otp_code")}
                  label="کد تأیید"
                  fullWidth
                  autoFocus
                  error={!!emailForm.formState.errors.otp_code}
                  helperText={emailForm.formState.errors.otp_code?.message}
                  sx={{ mb: 3 }}
                  slotProps={{
                    htmlInput: {
                      dir: "ltr",
                      maxLength: 6,
                      inputMode: "numeric",
                    },
                  }}
                />

                <Button
                  type="submit"
                  variant="contained"
                  fullWidth
                  size="large"
                  disabled={emailForm.formState.isSubmitting}
                >
                  {emailForm.formState.isSubmitting ? (
                    <CircularProgress size={24} color="inherit" />
                  ) : (
                    "تکمیل ثبت‌نام"
                  )}
                </Button>

                <Button fullWidth sx={{ mt: 1 }} onClick={handleBack}>
                  بازگشت و ویرایش اطلاعات
                </Button>
              </>
            )}
          </Box>
        )}

        {/* Phone Form */}

        {method === "phone" && (
          <Box
            component="form"
            onSubmit={phoneForm.handleSubmit(
              handlePhoneSignup,
              handlePhoneInvalid,
            )}
            noValidate
          >
            {step === "details" ? (
              <>
                <TextField
                  {...phoneForm.register("phone_number")}
                  label="شماره موبایل"
                  fullWidth
                  autoComplete="tel"
                  error={!!phoneForm.formState.errors.phone_number}
                  helperText={phoneForm.formState.errors.phone_number?.message}
                  sx={{ mb: 2 }}
                  slotProps={{
                    htmlInput: {
                      dir: "ltr",
                      inputMode: "tel",
                    },
                  }}
                />

                <TextField
                  {...phoneForm.register("username")}
                  label="نام کاربری"
                  fullWidth
                  error={!!phoneForm.formState.errors.username}
                  helperText={phoneForm.formState.errors.username?.message}
                  sx={{ mb: 2 }}
                  slotProps={{
                    htmlInput: { dir: "ltr" },
                  }}
                />

                <TextField
                  {...phoneForm.register("password")}
                  label="رمز عبور"
                  type="password"
                  fullWidth
                  autoComplete="new-password"
                  error={!!phoneForm.formState.errors.password}
                  helperText={phoneForm.formState.errors.password?.message}
                  sx={{ mb: 2 }}
                  slotProps={{
                    htmlInput: { dir: "ltr" },
                  }}
                />

                <TextField
                  {...phoneForm.register("full_name")}
                  label="نام و نام خانوادگی"
                  fullWidth
                  error={!!phoneForm.formState.errors.full_name}
                  helperText={phoneForm.formState.errors.full_name?.message}
                  sx={{ mb: 2 }}
                />

                <TextField
                  {...phoneForm.register("student_number")}
                  label="شماره دانشجویی (اختیاری)"
                  fullWidth
                  error={!!phoneForm.formState.errors.student_number}
                  helperText={
                    phoneForm.formState.errors.student_number?.message
                  }
                  sx={{ mb: 3 }}
                  slotProps={{
                    htmlInput: {
                      dir: "ltr",
                      inputMode: "numeric",
                    },
                  }}
                />

                <Button
                  type="button"
                  variant="contained"
                  fullWidth
                  size="large"
                  disabled={isRequestingOtp}
                  onClick={handlePhoneOtpRequest}
                >
                  {isRequestingOtp ? (
                    <CircularProgress size={24} color="inherit" />
                  ) : (
                    "درخواست کد تأیید"
                  )}
                </Button>
              </>
            ) : (
              <>
                <Typography
                  variant="body2"
                  color="text.secondary"
                  sx={{ mb: 2 }}
                >
                  کد ۶ رقمی ارسال‌شده به شماره موبایل خود را وارد کنید.
                </Typography>

                <TextField
                  {...phoneForm.register("otp_code")}
                  label="کد تأیید"
                  fullWidth
                  autoFocus
                  error={!!phoneForm.formState.errors.otp_code}
                  helperText={phoneForm.formState.errors.otp_code?.message}
                  sx={{ mb: 3 }}
                  slotProps={{
                    htmlInput: {
                      dir: "ltr",
                      maxLength: 6,
                      inputMode: "numeric",
                    },
                  }}
                />

                <Button
                  type="submit"
                  variant="contained"
                  fullWidth
                  size="large"
                  disabled={phoneForm.formState.isSubmitting}
                >
                  {phoneForm.formState.isSubmitting ? (
                    <CircularProgress size={24} color="inherit" />
                  ) : (
                    "تکمیل ثبت‌نام"
                  )}
                </Button>

                <Button fullWidth sx={{ mt: 1 }} onClick={handleBack}>
                  بازگشت و ویرایش اطلاعات
                </Button>
              </>
            )}
          </Box>
        )}

        {/* Login Link */}

        <Box sx={{ textAlign: "center", mt: 3 }}>
          <Typography variant="body2" color="text.secondary">
            قبلاً حساب کاربری ساخته‌اید؟
          </Typography>

          <Button variant="text" onClick={() => navigate("/login")}>
            ورود به حساب کاربری
          </Button>
        </Box>
      </Paper>
    </Box>
  );
};

export default SignupForm;
