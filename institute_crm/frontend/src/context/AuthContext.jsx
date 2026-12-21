import React, { createContext, useContext, useState, useEffect } from 'react';
import api from '../services/api';

const AuthContext = createContext(null);

export const ROLES = {
  SUPER_ADMIN: 'SUPER_ADMIN',
  BRANCH_ADMIN: 'BRANCH_ADMIN',
  ADMISSION_COUNSELOR: 'ADMISSION_COUNSELOR',
  TEACHER: 'TEACHER',
  STUDENT: 'STUDENT',
  PARENT: 'PARENT',
  ACCOUNTANT: 'ACCOUNTANT',
  RECEPTIONIST: 'RECEPTIONIST',
  HR: 'HR',
};

export const AuthProvider = ({ children }) => {
  const [user, setUser] = useState(() => {
    try {
      const saved = localStorage.getItem('user');
      if (!saved) return null;
      const parsed = JSON.parse(saved);
      if (parsed && typeof parsed === 'object' && !Array.isArray(parsed)) {
        return parsed;
      }
      localStorage.removeItem('user');
      return null;
    } catch (err) {
      try { localStorage.removeItem('user'); } catch { }
      return null;
    }
  });
  const [activeRole, setActiveRole] = useState(() => {
    const savedRole = localStorage.getItem('active_role');
    return savedRole || (user?.role_code || ROLES.SUPER_ADMIN);
  });
  const [themeMode, setThemeMode] = useState(() => {
    try {
      const saved = localStorage.getItem('theme_mode');
      return saved === 'light' || saved === 'dark' ? saved : 'dark';
    } catch {
      return 'dark';
    }
  });

  // Keep index.css custom properties in sync with the MUI theme: CSS keys off
  // the `data-theme` attribute (not the OS colour scheme), so Light/Dark here
  // always matches what AuthContext selected.
  useEffect(() => {
    try {
      document.documentElement.setAttribute('data-theme', themeMode);
      document.documentElement.style.colorScheme = themeMode;
      localStorage.setItem('theme_mode', themeMode);
    } catch { /* non-DOM environment (tests) */ }
  }, [themeMode]);

  // The server-assigned role is authoritative. Keep activeRole mirrored to it
  // so no stale/testing role can linger after login or page reload.
  useEffect(() => {
    const serverRole = user?.role_code;
    if (serverRole && serverRole !== activeRole) {
      setActiveRole(serverRole);
      localStorage.setItem('active_role', serverRole);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [user?.role_code]);

  useEffect(() => {
    let cancelled = false;
    const token = localStorage.getItem('access_token');
    if (!token) return undefined;

    api.get('/accounts/auth/me/')
      .then((res) => {
        if (cancelled) return;
        const userData = res?.data ?? res;
        if (!userData || typeof userData !== 'object') return;
        setUser(userData);
        localStorage.setItem('user', JSON.stringify(userData));
        if (userData.role_code) {
          setActiveRole(userData.role_code);
          localStorage.setItem('active_role', userData.role_code);
        }
      })
      .catch(() => {});

    return () => { cancelled = true; };
  }, []);

  const toggleTheme = () => {
    setThemeMode((prev) => (prev === 'dark' ? 'light' : 'dark'));
  };

  // Re-fetch session (e.g. clear `must_change_password` after a password change).
  const refreshUser = async () => {
    try {
      const res = await api.get('/accounts/auth/me/');
      const userData = res?.data ?? res;
      if (!userData || typeof userData !== 'object') return;
      setUser(userData);
      localStorage.setItem('user', JSON.stringify(userData));
    } catch { /* keep current session */ }
  };

  const login = async (username, password) => {
    try {
      // 60s timeout (not the global 15s): on a cold Render instance the first
      // request boots the container (~30-50s). Failing fast here would turn
      // every cold start into a false "login failed".
      const res = await api.post('/accounts/auth/login/', { username, password }, { timeout: 60000 });
      const userData = res.data.user;
      const accessToken = res.data.access;

      localStorage.setItem('access_token', accessToken);
      localStorage.setItem('user', JSON.stringify(userData));
      localStorage.setItem('active_role', userData.role_code || ROLES.SUPER_ADMIN);

      setUser(userData);
      setActiveRole(userData.role_code || ROLES.SUPER_ADMIN);
      return { success: true };
    } catch (err) {
      // No silent demo fallback: signing in with a mock token masks real outages
      // (and diverges from the mobile app, which correctly surfaces the error),
      // so an unreachable API is reported as a failure with the backend URL.
      // Auth failures propagate with the server message.
      const message =
        err?.detail ||
        err?.message ||
        err?.errors?.detail?.[0] ||
        'Invalid credentials. Please check username and password.';
      return { success: false, error: message, detail: err };
    }
  };

  const logout = () => {
    localStorage.removeItem('access_token');
    localStorage.removeItem('user');
    localStorage.removeItem('active_role');
    setUser(null);
  };

  const switchRole = (newRole) => {
    // Deprecated testing hook: retained only so older imports don't crash.
    // Production UI no longer exposes role switching; the server role wins.
    if (process.env.NODE_ENV !== 'production') {
      console.warn('[AuthContext] switchRole() is deprecated and has no effect in production.');
    }
  };

  return (
    <AuthContext.Provider
      value={{
        user,
        activeRole,
        login,
        logout,
        refreshUser,
        switchRole,
        themeMode,
        toggleTheme,
        isAuthenticated: !!user,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
};

export const useAuth = () => useContext(AuthContext);
