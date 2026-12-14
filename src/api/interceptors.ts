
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

import { notifyApiError } from "./error-handler";


interface RefreshResponse {
    access_token: string;
    token_type: string;
}

type RetryableRequestConfig = InternalAxiosRequestConfig & {
    _retry?: boolean;
};


let refreshPromise: Promise<string> | null = null;

// Interceptor IDs
let requestInterceptorId: number | null = null;
let responseInterceptorId: number | null = null;


const formEndpoints = [
    "/api/auth/login",
    "/api/auth/sign_up/email",
    "/api/auth/sign_up/phone",
    "/api/auth/request_otp/signup/email",
    "/api/auth/request_otp/signup/phone",
];

const excludedEndpoints = [
    ...formEndpoints,
    "/api/auth/refresh-token",
    "/api/auth/logout",
];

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

        setAccessToken(data.access_token);

        return data.access_token;

    } catch (error: unknown) {
        if (
            axios.isAxiosError(error) &&
            error.response?.status === 401
        ) {
            handleSessionExpired();
        }

        // Display refresh error only once
        notifyApiError(error);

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

        (response) => response,

        async (error: AxiosError) => {

            const originalRequest =
                error.config as RetryableRequestConfig | undefined;

            // Silent failure for initial session restoration
            const isRefreshEndpoint = originalRequest?.url
                ?.split("?")[0]
                .endsWith("/api/auth/refresh-token");

            if (
                error.response?.status === 401 &&
                isRefreshEndpoint
            ) {
                return Promise.reject(error);
            }


            const canRefresh =
                error.response?.status === 401 &&
                originalRequest !== undefined &&
                !originalRequest._retry &&
                !shouldSkipRefresh(originalRequest.url) &&
                getAccessToken() !== null;


            if (!canRefresh) {
                if (!formEndpoints.includes(originalRequest?.url ?? "") && !isRefreshEndpoint) {
                    notifyApiError(error);
                }

                return Promise.reject(error);
            }

            // Prevent infinite retry
            originalRequest._retry = true;


            if (!refreshPromise) {
                refreshPromise = refreshAccessToken().finally(() => {
                    refreshPromise = null;
                });
            }

            try {
                // Wait for shared refresh request
                const newAccessToken = await refreshPromise;

                // Update Authorization Header
                originalRequest.headers.set(
                    "Authorization",
                    `Bearer ${newAccessToken}`
                );

                // Retry original request
                return api(originalRequest);

            } catch (refreshError) {
                return Promise.reject(refreshError);
            }
        }
    );
};
