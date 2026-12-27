import { apiClient, parseApiError } from '../../api/client.js';

async function parseBlobError(error) {
  const blob = error?.response?.data;
  if (blob instanceof Blob && blob.type && blob.type.includes('json')) {
    try {
      const text = await blob.text();
      const parsed = JSON.parse(text);
      if (parsed?.error) {
        return {
          status: error.response.status,
          code: parsed.error.code || 'HTTP_ERROR',
          message: parsed.error.message || 'Export failed.',
          details: parsed.error.details ?? null,
          requestId: parsed.error.requestId || error.response?.headers?.['x-request-id'] || null,
        };
      }
    } catch {
      // Fall through.
    }
  }
  return error?.apiError || parseApiError(error);
}

export async function listExpensesApi(params = {}) {
  const { data } = await apiClient.get('/expenses', { params });
  return data.data;
}

export async function getExpenseApi(id) {
  const { data } = await apiClient.get(`/expenses/${id}`);
  return data.data;
}

export async function createExpenseApi(payload, idempotencyKey) {
  const { data } = await apiClient.post('/expenses', payload, {
    headers: idempotencyKey ? { 'Idempotency-Key': idempotencyKey } : undefined,
  });
  return data.data;
}

export async function updateExpenseApi(id, payload) {
  const { data } = await apiClient.patch(`/expenses/${id}`, payload);
  return data.data;
}

export async function attachExpenseReceiptApi(id, payload) {
  const { data } = await apiClient.post(`/expenses/${id}/receipt`, payload);
  return data.data;
}

export async function archiveExpenseApi(id) {
  const { data } = await apiClient.delete(`/expenses/${id}`);
  return data.data;
}

export async function restoreExpenseApi(id) {
  const { data } = await apiClient.post(`/expenses/${id}/restore`);
  return data.data;
}

export async function exportExpensesCsvApi(params = {}) {
  try {
    const res = await apiClient.get('/expenses/export', { params, responseType: 'blob' });
    const cd = res.headers?.['content-disposition'] || '';
    const match = cd.match(/filename="?([^";]+)"?/i);
    return { blob: res.data, filename: match ? match[1] : 'photostudio-expenses.csv' };
  } catch (error) {
    const parsed = await parseBlobError(error);
    const wrapped = new Error(parsed.message);
    wrapped.apiError = parsed;
    throw wrapped;
  }
}
