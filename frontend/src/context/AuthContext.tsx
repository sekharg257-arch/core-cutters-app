import React, { createContext, useContext, useEffect, useState } from "react";
import {
  api,
  getStoredToken,
  setStoredToken,
  subscribeUnauthorized,
  UnauthorizedError,
} from "../api/client";
import type { Organization, User } from "../types";

interface AuthContextValue {
  user: User | null;
  organization: Organization | null;
  loading: boolean;
  sessionMessage: string | null;
  clearSessionMessage: () => void;
  login: (usernameOrEmail: string, password: string, remember?: boolean) => Promise<void>;
  register: (payload: {
    full_name: string;
    email: string;
    organization_name: string;
    password: string;
  }) => Promise<void>;
  logout: () => void;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [organization, setOrganization] = useState<Organization | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [sessionMessage, setSessionMessage] = useState<string | null>(null);

  useEffect(() => {
    const unsubscribe = subscribeUnauthorized((msg) => {
      setUser(null);
      setOrganization(null);
      setSessionMessage(msg);
      if (window.location.pathname !== "/login") {
        window.history.replaceState({}, "", "/login");
      }
    });
    return unsubscribe;
  }, []);

  useEffect(() => {
    const token = getStoredToken();
    if (!token) {
      setLoading(false);
      return;
    }
    Promise.all([api.me(), api.getOrganization().catch(() => null)])
      .then(([u, org]) => {
        setUser(u);
        setOrganization(org);
      })
      .catch((err) => {
        setStoredToken(null);
        setUser(null);
        setOrganization(null);
        if (err instanceof UnauthorizedError) {
          setSessionMessage("Session expired, please sign in again.");
          if (window.location.pathname !== "/login") {
            window.history.replaceState({}, "", "/login");
          }
        }
      })
      .finally(() => setLoading(false));
  }, []);

  const clearSessionMessage = () => setSessionMessage(null);

  const login = async (usernameOrEmail: string, password: string, remember = true) => {
    const res = await api.login(usernameOrEmail, password);
    setStoredToken(res.access_token, remember);
    setSessionMessage(null);
    setUser(res.user);
    setOrganization(res.organization);
    if (window.location.pathname === "/login") {
      window.history.replaceState({}, "", "/");
    }
  };

  const register = async (payload: {
    full_name: string;
    email: string;
    organization_name: string;
    password: string;
  }) => {
    const res = await api.register(payload);
    setStoredToken(res.access_token, true);
    setSessionMessage(null);
    setUser(res.user);
    setOrganization(res.organization);
    if (window.location.pathname === "/login") {
      window.history.replaceState({}, "", "/");
    }
  };

  const logout = () => {
    setStoredToken(null);
    setSessionMessage(null);
    setUser(null);
    setOrganization(null);
  };

  return (
    <AuthContext.Provider
      value={{
        user,
        organization,
        loading,
        sessionMessage,
        clearSessionMessage,
        login,
        register,
        logout,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside AuthProvider");
  return ctx;
}
