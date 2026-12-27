import React, { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react';
import {
  clearAllAccessTokens,
  onAuthFailure,
  performSingleFlightRefresh,
  setAdminAccessToken,
  setStudioAccessToken,
} from '../../api/client.js';
import { getCookie, CSRF_COOKIE_NAME } from '../../utils/format.js';
import { getStudioSettingsApi } from '../settings/api.js';
import {
  fetchAdminKpisProbeApi,
  fetchStudioMeApi,
  loginAdminApi,
  loginStudioApi,
  logoutAdminApi,
  logoutStudioApi,
  registerStudioApi,
} from './api.js';

const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  const [studioUser, setStudioUser] = useState(null);
  const [studioTenant, setStudioTenant] = useState(null);
  const [studioSubscriptionMeta, setStudioSubscriptionMeta] = useState(null);
  const [adminUser, setAdminUser] = useState(null);
  const [hydrating, setHydrating] = useState(true);

  const hydrateStudioSession = useCallback(async () => {
    try {
      await performSingleFlightRefresh('studio');
      const me = await fetchStudioMeApi();
      let tenantName =
        me.studioName || me.studioDisplayName || me.tenantName || me.tenant?.name || null;

      if (!tenantName) {
        try {
          const settings = await getStudioSettingsApi();
          tenantName =
            settings?.studioDisplayName || settings?.studioLegalName || null;
        } catch {
          // Inactive/expired/suspended studios cannot call /settings; keep session hydrated.
          tenantName = null;
        }
      }

      setStudioUser({
        id: me.userId,
        fullName: me.fullName,
        email: me.email,
        role: me.role,
      });
      setStudioTenant({
        id: me.tenantId,
        name: tenantName,
      });
      setStudioSubscriptionMeta({
        status: me.subscriptionStatus,
        planCode: me.planCode,
        planName: me.planName,
        trialEndsAt: me.trialEndsAt,
        currentPeriodEnd: me.currentPeriodEnd,
        graceEndsAt: me.graceEndsAt,
        entitlements: me.entitlements,
      });
      return true;
    } catch {
      setStudioAccessToken(null);
      setStudioUser(null);
      setStudioTenant(null);
      setStudioSubscriptionMeta(null);
      return false;
    }
  }, []);

  const hydrateAdminSession = useCallback(async () => {
    try {
      await performSingleFlightRefresh('admin');
      await fetchAdminKpisProbeApi();
      setAdminUser({ role: 'SUPER_ADMIN', fullName: 'Platform Admin' });
      return true;
    } catch {
      setAdminAccessToken(null);
      setAdminUser(null);
      return false;
    }
  }, []);

  // Hydrate matching audience session on initial boot without cross-contaminating audiences.
  useEffect(() => {
    let active = true;
    async function boot() {
      const hasCsrfHint = Boolean(getCookie(CSRF_COOKIE_NAME));
      const onAdminPath = window.location.pathname.startsWith('/admin');
      if (hasCsrfHint) {
        if (onAdminPath) {
          await hydrateAdminSession();
        } else {
          await hydrateStudioSession();
        }
      }
      if (active) setHydrating(false);
    }
    boot();
    return () => {
      active = false;
    };
  }, [hydrateAdminSession, hydrateStudioSession]);

  // Clear matching session when Axios single-flight refresh fails.
  useEffect(() => {
    return onAuthFailure((audience) => {
      if (audience === 'admin') {
        setAdminUser(null);
      } else {
        setStudioUser(null);
        setStudioTenant(null);
        setStudioSubscriptionMeta(null);
      }
    });
  }, []);

  const registerStudio = useCallback(async (payload) => {
    // Approval-gated signup: returns HTTP 202 pending confirmation (no tokens issued).
    return registerStudioApi(payload);
  }, []);

  const loginStudio = useCallback(async (payload) => {
    setAdminAccessToken(null);
    setAdminUser(null);
    const data = await loginStudioApi(payload);
    setStudioAccessToken(data.accessToken);
    let tenant = data.tenant || null;
    if (tenant && !tenant.name) {
      try {
        const settings = await getStudioSettingsApi();
        const fallbackName =
          settings?.studioDisplayName || settings?.studioLegalName || null;
        if (fallbackName) {
          tenant = { ...tenant, name: fallbackName };
        }
      } catch {
        // Keep login result intact if settings cannot be fetched.
      }
    }
    setStudioUser(data.user);
    setStudioTenant(tenant);
    setStudioSubscriptionMeta(data.subscription || null);
    return data;
  }, []);

  const logoutStudio = useCallback(async () => {
    try {
      await logoutStudioApi();
    } catch {
      // Ignore network errors while clearing local session state.
    } finally {
      setStudioAccessToken(null);
      setStudioUser(null);
      setStudioTenant(null);
      setStudioSubscriptionMeta(null);
    }
  }, []);

  const loginAdmin = useCallback(async (payload) => {
    setStudioAccessToken(null);
    setStudioUser(null);
    setStudioTenant(null);
    setStudioSubscriptionMeta(null);
    const data = await loginAdminApi(payload);
    setAdminAccessToken(data.accessToken);
    setAdminUser(data.user);
    return data;
  }, []);

  const logoutAdmin = useCallback(async () => {
    try {
      await logoutAdminApi();
    } catch {
      // Ignore network errors while clearing local admin session state.
    } finally {
      clearAllAccessTokens();
      setAdminUser(null);
    }
  }, []);

  const value = useMemo(
    () => ({
      hydrating,
      studioUser,
      studioTenant,
      studioSubscriptionMeta,
      adminUser,
      isStudioAuthenticated: Boolean(studioUser),
      isAdminAuthenticated: Boolean(adminUser),
      registerStudio,
      loginStudio,
      logoutStudio,
      hydrateStudioSession,
      loginAdmin,
      logoutAdmin,
    }),
    [
      hydrating,
      studioUser,
      studioTenant,
      studioSubscriptionMeta,
      adminUser,
      registerStudio,
      loginStudio,
      logoutStudio,
      hydrateStudioSession,
      loginAdmin,
      logoutAdmin,
    ]
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error('useAuth must be used inside <AuthProvider>.');
  }
  return ctx;
}
