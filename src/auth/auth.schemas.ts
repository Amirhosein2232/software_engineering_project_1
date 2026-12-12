import { z } from "zod";

// Iranian email
const emailSchema = z
  .string()
  .trim()
  .toLowerCase()
  .email("آدرس ایمیل معتبر نیست.")
  .max(254, "ایمیل بیش از حد طولانی است.");


const phoneSchema = z
  .string()
  .refine(
    (value) =>
      /^(?:\+98|0)?9[0-9]{9}$/.test(
        value.trim().replace(/ /g, "")
      ),
    "شماره موبایل معتبر نیست."
  );

const passwordSchema = z
  .string()
  .min(8, "رمز عبور باید حداقل ۸ کاراکتر باشد.")
  .refine(
    (value) => /\p{L}/u.test(value),
    "رمز عبور باید حداقل یک حرف داشته باشد."
  )
  .refine(
    (value) => /\p{Nd}/u.test(value),
    "رمز عبور باید حداقل یک عدد داشته باشد."
  );

// OTP: exactly 6 ASCII digits

const otpSchema = z
  .string()
  .regex(
    /^[0-9]{6}$/,
    "کد تأیید باید دقیقاً ۶ رقم انگلیسی باشد."
  );

// Student number: exactly 11 decimal digits
// Empty input is treated as an omitted optional field.

const studentNumberSchema = z.preprocess(
  (value) => (value === "" ? undefined : value),
  z
    .string()
    .regex(
      /^\p{Nd}{11}$/u,
      "شماره دانشجویی باید دقیقاً ۱۱ رقم باشد."
    )
    .optional()
    .nullable()
);


export const loginSchema = z.object({
  username: z.string().min(1, "نام کاربری الزامی است."),
  password: z.string().min(1, "رمز عبور الزامی است."),
});


const signupBaseSchema = z.object({
  username: z
    .string()
    .min(3, "نام کاربری باید حداقل ۳ کاراکتر باشد.")
    .max(50, "نام کاربری نباید بیشتر از ۵۰ کاراکتر باشد."),

  password: passwordSchema,

  otp_code: otpSchema,

  full_name: z
    .string()
    .max(100, "نام کامل نباید بیشتر از ۱۰۰ کاراکتر باشد.")
    .optional()
    .nullable(),

  student_number: studentNumberSchema,
});


export const signupEmailSchema = signupBaseSchema.extend({
  email: emailSchema,
});


export const signupPhoneSchema = signupBaseSchema.extend({
  phone_number: phoneSchema,
});

export const emailOTPSchema = z.object({
  email: emailSchema,
});

export const phoneOTPSchema = z.object({
  phone_number: phoneSchema,
});


export const profileUpdateSchema = z
  .object({
    full_name: z
      .string()
      .max(100, "نام کامل نباید بیشتر از ۱۰۰ کاراکتر باشد.")
      .optional(),

    student_number: studentNumberSchema,
  })
  .refine(
    (data) =>
      data.full_name !== undefined ||
      (data.student_number !== undefined &&
        data.student_number !== null),
    {
      message: "حداقل یک فیلد باید وارد شود.",
    }
  )
  .refine(
    (data) =>
      data.student_number !== null,
    {
      message: "شماره دانشجویی نمی‌تواند خالی باشد.",
    }
  );


export const changePasswordSchema = z
  .object({
    old_password: z.string().min(1, "رمز فعلی الزامی است."),
    new_password: passwordSchema,
  })
  .refine(
    (data) => data.old_password !== data.new_password,
    {
      message: "رمز جدید باید با رمز فعلی متفاوت باشد.",
      path: ["new_password"],
    }
  );


export const changeEmailSchema = z.object({
  new_email: emailSchema,
  otp_code: otpSchema,
});


export const changePhoneSchema = z.object({
  new_phone: phoneSchema,
  otp_code: otpSchema,
});


export type LoginFormData = z.infer<typeof loginSchema>;

export type SignupEmailFormData = z.infer<
  typeof signupEmailSchema
>;

export type SignupPhoneFormData = z.infer<
  typeof signupPhoneSchema
>;

export type EmailOTPFormData = z.infer<typeof emailOTPSchema>;

export type PhoneOTPFormData = z.infer<typeof phoneOTPSchema>;

export type ProfileUpdateFormData = z.infer<
  typeof profileUpdateSchema
>;

export type ChangePasswordFormData = z.infer<
  typeof changePasswordSchema
>;
