import { apiClient } from '../../api/client.js';

export async function listOrdersApi(params = {}) {
  const { data } = await apiClient.get('/orders', { params });
  return data.data;
}

export async function getOrderApi(id) {
  const { data } = await apiClient.get(`/orders/${id}`);
  return data.data;
}

export async function createOrderApi(payload, idempotencyKey) {
  const { data } = await apiClient.post('/orders', payload, {
    headers: idempotencyKey ? { 'Idempotency-Key': idempotencyKey } : undefined,
  });
  return data.data;
}

export async function updateOrderApi(id, payload) {
  const { data } = await apiClient.patch(`/orders/${id}`, payload);
  return data.data;
}

export async function transitionOrderStatusApi(id, payload) {
  const { data } = await apiClient.post(`/orders/${id}/status`, payload);
  return data.data;
}
