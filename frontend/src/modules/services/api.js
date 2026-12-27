import { apiClient } from '../../api/client.js';

export async function listServicesApi(params = {}) {
  const { data } = await apiClient.get('/services', { params });
  return data.data;
}

export async function createServiceApi(payload) {
  const { data } = await apiClient.post('/services', payload);
  return data.data;
}

export async function updateServiceApi(id, payload) {
  const { data } = await apiClient.patch(`/services/${id}`, payload);
  return data.data;
}

export async function toggleServiceActiveApi(id, expectedVersion, isActive) {
  const { data } = await apiClient.post(`/services/${id}/toggle-active`, {
    expectedVersion,
    isActive,
  });
  return data.data;
}

export async function archiveServiceApi(id) {
  const { data } = await apiClient.delete(`/services/${id}`);
  return data.data;
}

export async function restoreServiceApi(id) {
  const { data } = await apiClient.post(`/services/${id}/restore`);
  return data.data;
}
