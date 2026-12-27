import { apiClient } from '../../api/client.js';

export async function fetchAdminKpisApi() {
  const { data } = await apiClient.get('/admin/kpis');
  return data.data;
}

export async function listAdminTenantsApi(params = {}) {
  const { data } = await apiClient.get('/admin/tenants', { params });
  return data.data;
}

export async function inspectAdminTenantApi(tenantId) {
  const { data } = await apiClient.get(`/admin/tenants/${tenantId}`);
  return data.data;
}

export async function suspendTenantApi(tenantId, payload) {
  const { data } = await apiClient.post(`/admin/tenants/${tenantId}/suspend`, payload);
  return data.data;
}

export async function reactivateTenantApi(tenantId, payload) {
  const { data } = await apiClient.post(`/admin/tenants/${tenantId}/reactivate`, payload);
  return data.data;
}

export async function listAdminPlansApi() {
  const { data } = await apiClient.get('/admin/plans');
  return data.data;
}

export async function createAdminPlanApi(payload) {
  const { data } = await apiClient.post('/admin/plans', payload);
  return data.data;
}

export async function updateAdminPlanApi(planId, payload) {
  const { data } = await apiClient.patch(`/admin/plans/${planId}`, payload);
  return data.data;
}

export async function manualActivateSubscriptionApi(payload, idempotencyKey) {
  const { data } = await apiClient.post('/admin/subscriptions/activate', payload, {
    headers: idempotencyKey ? { 'Idempotency-Key': idempotencyKey } : undefined,
  });
  return data.data;
}

export async function extendSubscriptionApi(tenantId, payload) {
  const { data } = await apiClient.post(`/admin/subscriptions/${tenantId}/extend`, payload);
  return data.data;
}

export async function listSignupRequestsApi(params = {}) {
  const { data } = await apiClient.get('/admin/requests', { params });
  return data.data;
}

export async function approveSignupRequestApi(requestId, payload = {}) {
  const { data } = await apiClient.post(`/admin/requests/${requestId}/approve`, payload);
  return data.data;
}

export async function rejectSignupRequestApi(requestId, payload) {
  const { data } = await apiClient.post(`/admin/requests/${requestId}/reject`, payload);
  return data.data;
}
