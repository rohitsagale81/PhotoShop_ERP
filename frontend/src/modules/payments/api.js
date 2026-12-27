import { apiClient } from '../../api/client.js';

export async function listPaymentsApi(params = {}) {
  const { data } = await apiClient.get('/payments', { params });
  return data.data;
}

export async function getPaymentReceiptApi(id) {
  const { data } = await apiClient.get(`/payments/${id}`);
  return data.data;
}

export async function recordPaymentApi(payload, idempotencyKey) {
  const { data } = await apiClient.post('/payments', payload, {
    headers: idempotencyKey ? { 'Idempotency-Key': idempotencyKey } : undefined,
  });
  return data.data;
}

export async function refundPaymentApi(paymentId, payload, idempotencyKey) {
  const { data } = await apiClient.post(`/payments/${paymentId}/refund`, payload, {
    headers: idempotencyKey ? { 'Idempotency-Key': idempotencyKey } : undefined,
  });
  return data.data;
}
