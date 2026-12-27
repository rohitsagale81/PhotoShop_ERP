import { apiClient } from '../../api/client.js';

/**
 * Auth API helpers strictly separating STUDIO_OWNER (`/auth/*`) and SUPER_ADMIN (`/admin/auth/*`).
 */

export async function registerStudioApi(payload) {
  const { data } = await apiClient.post('/auth/register', payload);
  return data.data;
}

export async function loginStudioApi(payload) {
  const { data } = await apiClient.post('/auth/login', payload);
  return data.data;
}

export async function fetchStudioMeApi() {
  const { data } = await apiClient.get('/auth/me');
  return data.data;
}

export async function logoutStudioApi() {
  await apiClient.post('/auth/logout');
}

export async function logoutAllStudioApi() {
  await apiClient.post('/auth/logout-all');
}

export async function loginAdminApi(payload) {
  const { data } = await apiClient.post('/admin/auth/login', payload);
  return data.data;
}

export async function logoutAdminApi() {
  await apiClient.post('/admin/auth/logout');
}

export async function fetchAdminKpisProbeApi() {
  const { data } = await apiClient.get('/admin/kpis');
  return data.data;
}
