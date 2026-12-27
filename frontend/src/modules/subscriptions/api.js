import { apiClient } from '../../api/client.js';

export async function listPublicPlansApi() {
  const { data } = await apiClient.get('/subscriptions/plans');
  return data.data;
}

export async function createSubscriptionRequestApi(payload, idempotencyKey) {
  const { data } = await apiClient.post('/subscriptions/requests', payload, {
    headers: idempotencyKey ? { 'Idempotency-Key': idempotencyKey } : undefined,
  });
  return data.data;
}

export async function getBillingHistoryApi(params = {}) {
  const { data } = await apiClient.get('/subscriptions/billing-history', { params });
  return data.data;
}
