/**
 * Central Axios HTTP client for PhotoStudio ERP.
 *
 * Security invariants:
 * - Access tokens live strictly in memory (NEVER localStorage or sessionStorage).
 * - STUDIO_OWNER (`photostudio-studio`) and SUPER_ADMIN (`photostudio-admin`) tokens
 *   and single-flight refresh queues are strictly separated.
 * - Cookie-authenticated mutations attach X-Requested-With + double-submit X-CSRF-Token.
 * - Every response/error parses the unified FastAPI error envelope cleanly.
 */

import axios from 'axios';
import { CSRF_COOKIE_NAME, generateRequestId, getCookie } from '../utils/format.js';

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || '/api/v1';
const CSRF_HEADER_NAME = import.meta.env.VITE_CSRF_HEADER_NAME || 'X-Requested-With';
const CSRF_HEADER_VALUE = import.meta.env.VITE_CSRF_HEADER_VALUE || 'PhotoStudioERP';
const CSRF_TOKEN_HEADER = 'X-CSRF-Token';

// Separate in-memory token slots so audiences can never cross-contaminate.
let studioAccessToken = null;
let adminAccessToken = null;

// Separate single-flight refresh promises prevent duplicate rotations / reuse breaches.
let studioRefreshPromise = null;
let adminRefreshPromise = null;

/** @type {Set<(audience: 'studio' | 'admin', error: object) => void>} */
const authFailureListeners = new Set();

/** @type {Set<(error: object) => void>} */
const subscriptionErrorListeners = new Set();

export const ACCESS_ERROR_CODES = Object.freeze({
  ENTITLEMENT_NOT_IN_PLAN: 'ENTITLEMENT_NOT_IN_PLAN',
  QUOTA_EXCEEDED: 'QUOTA_EXCEEDED',
  SUBSCRIPTION_READ_ONLY: 'SUBSCRIPTION_READ_ONLY',
  SUBSCRIPTION_INACTIVE: 'SUBSCRIPTION_INACTIVE',
  TENANT_SUSPENDED: 'TENANT_SUSPENDED',
});

const SUBSCRIPTION_ERROR_SET = new Set(Object.values(ACCESS_ERROR_CODES));

const AUTH_SKIP_REFRESH_PATHS = [
  '/auth/login',
  '/auth/register',
  '/auth/refresh',
  '/auth/logout',
  '/admin/auth/login',
  '/admin/auth/refresh',
  '/admin/auth/logout',
];

export function setStudioAccessToken(token) {
  studioAccessToken = token || null;
}

export function getStudioAccessToken() {
  return studioAccessToken;
}

export function setAdminAccessToken(token) {
  adminAccessToken = token || null;
}

export function getAdminAccessToken() {
  return adminAccessToken;
}

export function clearAllAccessTokens() {
  studioAccessToken = null;
  adminAccessToken = null;
}

export function onAuthFailure(listener) {
  authFailureListeners.add(listener);
  return () => authFailureListeners.delete(listener);
}

export function onSubscriptionError(listener) {
  subscriptionErrorListeners.add(listener);
  return () => subscriptionErrorListeners.delete(listener);
}

function isAdminPath(url = '') {
  return url.startsWith('/admin') || url.includes('/api/v1/admin');
}

function shouldSkipRefresh(url = '') {
  return AUTH_SKIP_REFRESH_PATHS.some((path) => url.includes(path));
}

function requiresCsrfHeaders(method = '', url = '') {
  const upper = method.toUpperCase();
  const isMutation = !['GET', 'HEAD', 'OPTIONS'].includes(upper);
  return isMutation && (url.includes('/auth/refresh') || url.includes('/auth/logout'));
}

/**
 * Normalize Axios / FastAPI error responses into a predictable shape.
 * @param {any} error
 * @returns {{ status: number, code: string, message: string, details: any, requestId: string | null }}
 */
export function parseApiError(error) {
  const response = error?.response;
  const payload = response?.data?.error;
  const requestId =
    payload?.requestId ||
    response?.headers?.['x-request-id'] ||
    error?.config?.headers?.['X-Request-Id'] ||
    null;

  if (payload && typeof payload === 'object') {
    return {
      status: response.status,
      code: payload.code || 'HTTP_ERROR',
      message: payload.message || 'Request failed.',
      details: payload.details ?? null,
      requestId,
    };
  }

  return {
    status: response?.status || 0,
    code: response ? 'HTTP_ERROR' : 'NETWORK_ERROR',
    message:
      response?.data?.message ||
      error?.message ||
      'Unable to reach server. Please check your connection.',
    details: null,
    requestId,
  };
}

export const apiClient = axios.create({
  baseURL: API_BASE_URL,
  withCredentials: true,
  timeout: 20000,
  headers: {
    'Content-Type': 'application/json',
  },
});

// Separate bare client used solely for refresh calls so interceptors never recurse.
const refreshClient = axios.create({
  baseURL: API_BASE_URL,
  withCredentials: true,
  timeout: 15000,
  headers: {
    'Content-Type': 'application/json',
  },
});

function buildCsrfHeaders() {
  const headers = {
    [CSRF_HEADER_NAME]: CSRF_HEADER_VALUE,
    'X-Request-Id': generateRequestId(),
  };
  const csrfCookie = getCookie(CSRF_COOKIE_NAME);
  if (csrfCookie) {
    headers[CSRF_TOKEN_HEADER] = csrfCookie;
  }
  return headers;
}

async function performSingleFlightRefresh(audience) {
  const isAdmin = audience === 'admin';
  const currentPromise = isAdmin ? adminRefreshPromise : studioRefreshPromise;
  if (currentPromise) {
    return currentPromise;
  }

  const refreshUrl = isAdmin ? '/admin/auth/refresh' : '/auth/refresh';
  const promise = refreshClient
    .post(refreshUrl, null, { headers: buildCsrfHeaders() })
    .then((res) => {
      const token = res?.data?.data?.accessToken || null;
      if (!token) {
        throw new Error('Refresh response missing accessToken.');
      }
      if (isAdmin) {
        setAdminAccessToken(token);
      } else {
        setStudioAccessToken(token);
      }
      return token;
    })
    .finally(() => {
      if (isAdmin) {
        adminRefreshPromise = null;
      } else {
        studioRefreshPromise = null;
      }
    });

  if (isAdmin) {
    adminRefreshPromise = promise;
  } else {
    studioRefreshPromise = promise;
  }
  return promise;
}

apiClient.interceptors.request.use((config) => {
  const url = config.url || '';
  const audience = isAdminPath(url) ? 'admin' : 'studio';
  config.headers = config.headers || {};

  if (!config.headers['X-Request-Id']) {
    config.headers['X-Request-Id'] = generateRequestId();
  }

  // Always attach custom CSRF header on state-changing auth cookie endpoints.
  if (requiresCsrfHeaders(config.method, url)) {
    Object.assign(config.headers, buildCsrfHeaders());
  }

  // Attach strictly the matching audience token (skip when caller passed explicit header).
  if (!config.headers.Authorization) {
    const token = audience === 'admin' ? adminAccessToken : studioAccessToken;
    if (token) {
      config.headers.Authorization = `Bearer ${token}`;
    }
  }
  return config;
});

apiClient.interceptors.response.use(
  (response) => response,
  async (error) => {
    const originalConfig = error?.config;
    const url = originalConfig?.url || '';
    const audience = isAdminPath(url) ? 'admin' : 'studio';
    const parsed = parseApiError(error);

    // Broadcast backend 403 entitlement / quota / subscription state errors cleanly.
    if (parsed.status === 403 && SUBSCRIPTION_ERROR_SET.has(parsed.code)) {
      subscriptionErrorListeners.forEach((fn) => fn(parsed));
    }

    const canAttemptRefresh =
      originalConfig &&
      !originalConfig._retry &&
      parsed.status === 401 &&
      !shouldSkipRefresh(url) &&
      (parsed.code === 'TOKEN_EXPIRED' || parsed.code === 'UNAUTHENTICATED');

    if (canAttemptRefresh) {
      originalConfig._retry = true;
      try {
        const newToken = await performSingleFlightRefresh(audience);
        originalConfig.headers = originalConfig.headers || {};
        originalConfig.headers.Authorization = `Bearer ${newToken}`;
        return apiClient(originalConfig);
      } catch (refreshError) {
        const parsedRefreshErr = parseApiError(refreshError);
        if (audience === 'admin') {
          setAdminAccessToken(null);
        } else {
          setStudioAccessToken(null);
        }
        authFailureListeners.forEach((fn) => fn(audience, parsedRefreshErr));
        const enhanced = refreshError;
        enhanced.apiError = parsedRefreshErr;
        return Promise.reject(enhanced);
      }
    }

    error.apiError = parsed;
    return Promise.reject(error);
  }
);

export { performSingleFlightRefresh, buildCsrfHeaders };
