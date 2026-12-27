import { apiClient } from '../../api/client.js';

export async function listCustomersApi(params = {}) {
  const { data } = await apiClient.get('/customers', { params });
  return data.data;
}

export async function createCustomerApi(payload) {
  const { data } = await apiClient.post('/customers', payload);
  return data.data;
}

export async function updateCustomerApi(id, payload) {
  const { data } = await apiClient.patch(`/customers/${id}`, payload);
  return data.data;
}

export async function archiveCustomerApi(id) {
  const { data } = await apiClient.delete(`/customers/${id}`);
  return data.data;
}

export async function restoreCustomerApi(id) {
  const { data } = await apiClient.post(`/customers/${id}/restore`);
  return data.data;
}

export async function getCustomerSummaryApi(id) {
  const { data } = await apiClient.get(`/customers/${id}/summary`);
  return data.data;
}
