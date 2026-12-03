import React, { createContext, useContext, useEffect, useState } from "react";
import { api, getStoredToken, setStoredToken } from "../api/client";
import type { Organization, User } from "../types";

interface AuthContextValue {
  user: User | null;
  organization: Organization | null;
  loading: boolean;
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
      .catch(() => setStoredToken(null))
      .finally(() => setLoading(false));
  }, []);

  const login = async (usernameOrEmail: string, password: string, remember = true) => {
    const res = await api.login(usernameOrEmail, password);
    setStoredToken(res.access_token, remember);
    setUser(res.user);
    setOrganization(res.organization);
  };

  const register = async (payload: {
    full_name: string;
    email: string;
    organization_name: string;
    password: string;
  }) => {
    const res = await api.register(payload);
    setStoredToken(res.access_token, true);
    setUser(res.user);
    setOrganization(res.organization);
  };

  const logout = () => {
    setStoredToken(null);
    setUser(null);
    setOrganization(null);
  };

  return (
    <AuthContext.Provider value={{ user, organization, loading, login, register, logout }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside AuthProvider");
  return ctx;
}
