import api from "../api/axios";

import type {
  AuthResponse,
  LoginRequest,
  EmailOTPRequest,
  PhoneOTPRequest,
  OTPResponse,
  SignupEmailRequest,
  SignupPhoneRequest,
  User,
  ProfileUpdateRequest,
} from "./auth.types";


export const login = async (
  payload: LoginRequest
): Promise<AuthResponse> => {
  const { data } = await api.post<AuthResponse>(
    "/api/auth/login",
    payload
  );

  return data;
};


export const requestSignupEmailOTP = async (
  payload: EmailOTPRequest
): Promise<OTPResponse> => {
  const { data } = await api.post<OTPResponse>(
    "/api/auth/request_otp/signup/email",
    payload
  );

  return data;
};

export const requestSignupPhoneOTP = async (
  payload: PhoneOTPRequest
): Promise<OTPResponse> => {
  const { data } = await api.post<OTPResponse>(
    "/api/auth/request_otp/signup/phone",
    payload
  );

  return data;
};


export const signupWithEmail = async (
  payload: SignupEmailRequest
): Promise<AuthResponse> => {
  const { data } = await api.post<AuthResponse>(
    "/api/auth/sign_up/email",
    payload
  );

  return data;
};

export const signupWithPhone = async (
  payload: SignupPhoneRequest
): Promise<AuthResponse> => {
  const { data } = await api.post<AuthResponse>(
    "/api/auth/sign_up/phone",
    payload
  );

  return data;
};


export const refreshSession = async (): Promise<AuthResponse> => {
  const { data } = await api.post<AuthResponse>(
    "/api/auth/refresh-token"
  );

  return data;
};

export const logout = async (): Promise<void> => {
  await api.post("/api/auth/logout");
};


export const getCurrentUser = async (): Promise<User> => {
  const { data } = await api.get<User>(
    "/api/auth/me"
  );

  return data;
};

export const updateCurrentUser = async (
  payload: ProfileUpdateRequest
): Promise<User> => {
  const { data } = await api.patch<User>(
    "/api/auth/me",
    payload
  );

  return data;
};
