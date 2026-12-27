import React, { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react';
import { apiClient, onSubscriptionError, parseApiError } from '../api/client.js';
import { useAuth } from '../modules/auth/AuthContext.jsx';

const SubscriptionContext = createContext(null);

/**
 * Fetches & caches `/api/v1/subscriptions/current` for sidebar UX & banners.
 * IMPORTANT: UI checks are UX convenience ONLY — backend 403 responses are the source of truth.
 */
export function SubscriptionProvider({ children }) {
  const { isStudioAuthenticated } = useAuth();
  const [subscription, setSubscription] = useState(null);
  const [loading, setLoading] = useState(false);
  const [fetchError, setFetchError] = useState(null);
  const [accessAlert, setAccessAlert] = useState(null);

  const refreshSubscription = useCallback(async () => {
    if (!isStudioAuthenticated) {
      setSubscription(null);
      return null;
    }
    setLoading(true);
    setFetchError(null);
    try {
      const { data } = await apiClient.get('/subscriptions/current');
      setSubscription(data.data);
      return data.data;
    } catch (err) {
      const parsed = err.apiError || parseApiError(err);
      setFetchError(parsed);
      return null;
    } finally {
      setLoading(false);
    }
  }, [isStudioAuthenticated]);

  useEffect(() => {
    if (isStudioAuthenticated) {
      refreshSubscription();
    } else {
      setSubscription(null);
      setAccessAlert(null);
      setFetchError(null);
    }
  }, [isStudioAuthenticated, refreshSubscription]);

  // Surface backend 403 entitlement/quota/subscription errors immediately as source of truth.
  useEffect(() => {
    return onSubscriptionError((parsedError) => {
      setAccessAlert(parsedError);
      if (
        ['SUBSCRIPTION_READ_ONLY', 'SUBSCRIPTION_INACTIVE', 'TENANT_SUSPENDED'].includes(
          parsedError.code
        )
      ) {
        refreshSubscription();
      }
    });
  }, [refreshSubscription]);

  const hasFeature = useCallback(
    (featureKey) => {
      if (!featureKey) return true;
      return subscription?.entitlements?.[featureKey] === true;
    },
    [subscription]
  );

  const getQuota = useCallback(
    (metricKey) => subscription?.quotaUsage?.[metricKey] || { used: 0, limit: 0, periodKey: '' },
    [subscription]
  );

  const status = subscription?.status || null;

  const value = useMemo(
    () => ({
      subscription,
      status,
      loading,
      fetchError,
      accessAlert,
      clearAccessAlert: () => setAccessAlert(null),
      refreshSubscription,
      hasFeature,
      getQuota,
      isGraceReadOnly: status === 'grace_period',
      isPastDue: status === 'past_due',
      isInactive: status === 'expired' || status === 'cancelled',
      isSuspended: status === 'suspended',
    }),
    [
      subscription,
      status,
      loading,
      fetchError,
      accessAlert,
      refreshSubscription,
      hasFeature,
      getQuota,
    ]
  );

  return React.createElement(SubscriptionContext.Provider, { value }, children);
}

export function useSubscription() {
  const ctx = useContext(SubscriptionContext);
  if (!ctx) {
    throw new Error('useSubscription must be used inside <SubscriptionProvider>.');
  }
  return ctx;
}
