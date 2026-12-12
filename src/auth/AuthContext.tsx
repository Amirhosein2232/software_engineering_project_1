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
} from "./auth.types";

import {
  login as loginApi,
  logout as logoutApi,
  refreshSession,
  getCurrentUser,
} from "./auth.api";

import {
  getAccessToken,
  setAccessToken,
  clearAccessToken,
} from "../api/token";


interface AuthContextValue {
  user: User | null;
  isAuthenticated: boolean;
  isLoading: boolean;

  signIn: (payload: LoginRequest) => Promise<void>;
  signOut: () => Promise<void>;
  refreshUser: () => Promise<void>;
}

interface AuthProviderProps {
  children: ReactNode;
}


const AuthContext = createContext<AuthContextValue | undefined>(
  undefined
);


// Prevent duplicate refresh requests in React StrictMode
let sessionInitializationPromise: Promise<User | null> | null =
  null;

const initializeSession = (): Promise<User | null> => {
  if (!sessionInitializationPromise) {
    sessionInitializationPromise = (async () => {
      try {
        // If access token exists, get current user directly
        if (!getAccessToken()) {
          // Restore session using HttpOnly refresh cookie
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


export const AuthProvider = ({
  children,
}: AuthProviderProps) => {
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

    window.addEventListener(
      "auth:session-expired",
      handleSessionExpired
    );

    return () => {
      window.removeEventListener(
        "auth:session-expired",
        handleSessionExpired
      );
    };
  }, []);

  
  const signIn = async (
    payload: LoginRequest
  ): Promise<void> => {
    const response = await loginApi(payload);

    // Save access token in memory
    setAccessToken(response.access_token);

    try {
      // Fetch authenticated user
      const currentUser = await getCurrentUser();

      setUser(currentUser);
    } catch (error) {
      clearAccessToken();
      setUser(null);

      throw error;
    }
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
  };

  return (
    <AuthContext.Provider value={value}>
      {children}
    </AuthContext.Provider>
  );
};


// Custom Hook
export const useAuth = (): AuthContextValue => {
  const context = useContext(AuthContext);

  if (!context) {
    throw new Error(
      "useAuth must be used within an AuthProvider"
    );
  }

  return context;
};
