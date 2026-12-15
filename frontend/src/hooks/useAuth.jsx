import React, { createContext, useCallback, useContext, useEffect, useState } from "react";
import { api } from "../services/api";

const AuthContext = createContext(null);

export function sanitizeReturnUrl(raw) {
  if (!raw || typeof raw !== "string") return "/studio";
  const trimmed = raw.trim();
  if (!trimmed.startsWith("/") || trimmed.startsWith("//") || trimmed.startsWith("/\\")) {
    return "/studio";
  }
  if (trimmed.startsWith("/login")) {
    return "/studio";
  }
  return trimmed;
}

export function AuthProvider({ children }) {
  const [authState, setAuthState] = useState({
    loading: true,
    user: null,
    needsMfaSetup: false,
    needsMfaVerify: false,
    needsPasswordChange: false,
    fullyAuthenticated: false,
  });

  const applySessionPayload = useCallback((data) => {
    if (!data || !data.user) {
      setAuthState({
        loading: false,
        user: null,
        needsMfaSetup: false,
        needsMfaVerify: false,
        needsPasswordChange: false,
        fullyAuthenticated: false,
      });
      return;
    }
    setAuthState({
      loading: false,
      user: data.user,
      needsMfaSetup: Boolean(data.needs_mfa_setup),
      needsMfaVerify: Boolean(data.needs_mfa_verify),
      needsPasswordChange: Boolean(data.needs_password_change),
      fullyAuthenticated: Boolean(data.fully_authenticated),
    });
  }, []);

  const refresh = useCallback(async () => {
    try {
      await api.ensureCsrf();
      const data = await api.me();
      applySessionPayload(data);
      return data;
    } catch {
      applySessionPayload(null);
      return null;
    }
  }, [applySessionPayload]);

  useEffect(() => {
    refresh();
  }, [refresh]);

  const login = useCallback(
    async (adminId, password) => {
      await api.ensureCsrf();
      const data = await api.login(adminId, password);
      applySessionPayload(data);
      return data;
    },
    [applySessionPayload]
  );

  const logout = useCallback(async () => {
    try {
      await api.logout();
    } catch {
      // Clear local auth state even if session already expired
    }
    applySessionPayload(null);
  }, [applySessionPayload]);

  return (
    <AuthContext.Provider
      value={{
        ...authState,
        refresh,
        login,
        logout,
        applySessionPayload,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used within AuthProvider");
  }
  return ctx;
}
