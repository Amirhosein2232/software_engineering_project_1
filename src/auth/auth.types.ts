
// User roles defined in backend
export type UserRole = "student" | "operator" | "admin";


export interface User {
  id: number;
  username: string;
  email: string | null;
  phone_number: string | null;
  full_name: string | null;
  student_number: string | null;
  role_name: UserRole;
  is_active: boolean;
  created_at: string;
}

export interface AuthResponse {
  access_token: string;
  token_type: "bearer";
}


export interface LoginRequest {
  username: string;
  password: string;
}


export interface EmailOTPRequest {
  email: string;
}

export interface PhoneOTPRequest {
  phone_number: string;
}

// OTP response
export interface OTPResponse {
  sent: boolean;
  message: string;
}


export interface SignupBaseRequest {
  username: string;
  password: string;
  otp_code: string;
  full_name?: string | null;
  student_number?: string | null;
}

// Signup with email
export interface SignupEmailRequest extends SignupBaseRequest {
  email: string;
}

// Signup with phone
export interface SignupPhoneRequest extends SignupBaseRequest {
  phone_number: string;
}


export interface ProfileUpdateRequest {
  full_name?: string;
  student_number?: string;
}
