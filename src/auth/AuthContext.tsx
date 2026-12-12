import {
  createContext,
  useContext,
  useEffect,
  useState,
  type ReactNode,
} from "react";

import type {
  User,
  LoginRequest,
  SignupEmailRequest,
  SignupPhoneRequest,
} from "./auth.types";

import {
  login as loginApi,
  logout as logoutApi,
  refreshSession,
  getCurrentUser,
  signupWithEmail as signupWithEmailApi,
  signupWithPhone as signupWithPhoneApi,
} from "./auth.api";

import { getAccessToken, setAccessToken, clearAccessToken } from "../api/token";

interface AuthContextValue {
  user: User | null;
  isAuthenticated: boolean;
  isLoading: boolean;

  signIn: (payload: LoginRequest) => Promise<void>;
  signOut: () => Promise<void>;
  refreshUser: () => Promise<void>;

  signUpWithEmail: (payload: SignupEmailRequest) => Promise<void>;

  signUpWithPhone: (payload: SignupPhoneRequest) => Promise<void>;
}

interface AuthProviderProps {
  children: ReactNode;
}


const AuthContext = createContext<AuthContextValue | undefined>(undefined);


let sessionInitializationPromise: Promise<User | null> | null = null;

const initializeSession = (): Promise<User | null> => {
  if (!sessionInitializationPromise) {
    sessionInitializationPromise = (async () => {
      try {
        if (!getAccessToken()) {
          const response = await refreshSession();

          setAccessToken(response.access_token);
        }

        return await getCurrentUser();
      } catch {
        clearAccessToken();
        return null;
      }
    })();
  }

  return sessionInitializationPromise;
};


export const AuthProvider = ({ children }: AuthProviderProps) => {
  const [user, setUser] = useState<User | null>(null);

  const [isLoading, setIsLoading] = useState(true);

  
  useEffect(() => {
    let isMounted = true;

    initializeSession().then((currentUser) => {
      if (!isMounted) return;

      setUser(currentUser);
      setIsLoading(false);
    });

    return () => {
      isMounted = false;
    };
  }, []);

  
  useEffect(() => {
    const handleSessionExpired = () => {
      clearAccessToken();
      setUser(null);
      setIsLoading(false);
    };

    window.addEventListener("auth:session-expired", handleSessionExpired);

    return () => {
      window.removeEventListener("auth:session-expired", handleSessionExpired);
    };
  }, []);

  
  const completeAuthentication = async (accessToken: string): Promise<void> => {
    setAccessToken(accessToken);

    try {
      const currentUser = await getCurrentUser();

      setUser(currentUser);
    } catch (error) {
      clearAccessToken();
      setUser(null);

      throw error;
    }
  };

  
  const signIn = async (payload: LoginRequest): Promise<void> => {
    const response = await loginApi(payload);

    await completeAuthentication(response.access_token);
  };

  const signUpWithEmail = async (
    payload: SignupEmailRequest,
  ): Promise<void> => {
    const response = await signupWithEmailApi(payload);

    await completeAuthentication(response.access_token);
  };

  
  const signUpWithPhone = async (
    payload: SignupPhoneRequest,
  ): Promise<void> => {
    const response = await signupWithPhoneApi(payload);

    await completeAuthentication(response.access_token);
  };

  
  const signOut = async (): Promise<void> => {
    try {
      await logoutApi();
    } finally {
      clearAccessToken();
      setUser(null);
    }
  };

   

  const refreshUser = async (): Promise<void> => {
    const currentUser = await getCurrentUser();

    setUser(currentUser);
  };

  
  const value: AuthContextValue = {
    user,
    isAuthenticated: user !== null,
    isLoading,
    signIn,
    signOut,
    refreshUser,
    signUpWithEmail,
    signUpWithPhone,
  };

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
};


export const useAuth = (): AuthContextValue => {
  const context = useContext(AuthContext);

  if (!context) {
    throw new Error("useAuth must be used within an AuthProvider");
  }

  return context;
};
