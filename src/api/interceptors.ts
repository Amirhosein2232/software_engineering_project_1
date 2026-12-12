import axios, {
  type AxiosError,
  type InternalAxiosRequestConfig,
} from "axios";

import api from "./axios";

import {
  getAccessToken,
  setAccessToken,
  clearAccessToken,
} from "./token";


interface RefreshResponse {
  access_token: string;
  token_type: string;
}

type RetryableRequestConfig = InternalAxiosRequestConfig & {
  _retry?: boolean;
};


// Shared promise: prevents simultaneous refresh requests
let refreshPromise: Promise<string> | null = null;

// Interceptor IDs
let requestInterceptorId: number | null = null;
let responseInterceptorId: number | null = null;


const excludedEndpoints = [
  "/api/auth/login",
  "/api/auth/sign_up/email",
  "/api/auth/sign_up/phone",
  "/api/auth/request_otp/signup/email",
  "/api/auth/request_otp/signup/phone",
  "/api/auth/refresh-token",
  "/api/auth/logout",
];

// Check whether endpoint should skip refresh
const shouldSkipRefresh = (url?: string): boolean => {
  if (!url) return false;

  const requestUrl = url.split("?")[0].replace(/\/+$/, "");

  return excludedEndpoints.some((endpoint) =>
    requestUrl.endsWith(endpoint)
  );
};


const handleSessionExpired = (): void => {
  clearAccessToken();

  if (typeof window !== "undefined") {
    window.dispatchEvent(
      new Event("auth:session-expired")
    );
  }
};


const refreshAccessToken = async (): Promise<string> => {
  try {
    const { data } = await axios.post<RefreshResponse>(
      "/api/auth/refresh-token",
      undefined,
      {
        baseURL: api.defaults.baseURL,
        withCredentials: true,
      }
    );

    if (!data?.access_token) {
      handleSessionExpired();

      throw new Error(
        "Refresh response does not contain an access token"
      );
    }

    // Save new access token in memory
    setAccessToken(data.access_token);

    return data.access_token;

  } catch (error: unknown) {
    // Invalid, expired or revoked refresh token
    if (
      axios.isAxiosError(error) &&
      error.response?.status === 401
    ) {
      handleSessionExpired();
    }

    throw error;
  }
};


export const setupInterceptors = (): void => {

  
  requestInterceptorId ??= api.interceptors.request.use(
    (config) => {
      const token = getAccessToken();

      if (token) {
        config.headers.set(
          "Authorization",
          `Bearer ${token}`
        );
      }

      return config;
    },

    (error: unknown) => Promise.reject(error)
  );

  
  responseInterceptorId ??= api.interceptors.response.use(

    // Successful response
    (response) => response,

    // Failed response
    async (error: AxiosError) => {

      const originalRequest =
        error.config as RetryableRequestConfig | undefined;

      if (
        error.response?.status !== 401 ||
        !originalRequest ||
        originalRequest._retry ||
        shouldSkipRefresh(originalRequest.url) ||
        !getAccessToken()
      ) {
        return Promise.reject(error);
      }

      // Prevent infinite retry loops
      originalRequest._retry = true;


      const currentRefreshPromise =
        refreshPromise ?? (refreshPromise = refreshAccessToken());

      try {

        // Wait for the shared refresh request
        const newAccessToken = await currentRefreshPromise;

        // Attach new token to original request
        originalRequest.headers.set(
          "Authorization",
          `Bearer ${newAccessToken}`
        );

        // Retry original request
        return api(originalRequest);

      } catch (refreshError) {

        // Refresh failed
        return Promise.reject(refreshError);

      } finally {

        // Reset refresh state
        if (refreshPromise === currentRefreshPromise) {
          refreshPromise = null;
        }
      }
    }
  );
};
