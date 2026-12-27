import { apiClient, parseApiError } from '../../api/client.js';

async function parseBlobError(error) {
  const blob = error?.response?.data;
  if (blob instanceof Blob && blob.type && blob.type.includes('json')) {
    try {
      const text = await blob.text();
      const parsedJson = JSON.parse(text);
      if (parsedJson?.error) {
        return {
          status: error.response.status,
          code: parsedJson.error.code || 'HTTP_ERROR',
          message: parsedJson.error.message || 'Download failed.',
          details: parsedJson.error.details ?? null,
          requestId:
            parsedJson.error.requestId || error.response?.headers?.['x-request-id'] || null,
        };
      }
    } catch {
      // Fall through to generic parser.
    }
  }
  return error?.apiError || parseApiError(error);
}

export async function listInvoicesApi(params = {}) {
  const { data } = await apiClient.get('/invoices', { params });
  return data.data;
}

export async function getInvoiceApi(id) {
  const { data } = await apiClient.get(`/invoices/${id}`);
  return data.data;
}

export async function createInvoiceApi(payload, idempotencyKey) {
  const { data } = await apiClient.post('/invoices', payload, {
    headers: idempotencyKey ? { 'Idempotency-Key': idempotencyKey } : undefined,
  });
  return data.data;
}

export async function updateDraftInvoiceApi(id, payload) {
  const { data } = await apiClient.patch(`/invoices/${id}`, payload);
  return data.data;
}

export async function deleteDraftInvoiceApi(id) {
  const { data } = await apiClient.delete(`/invoices/${id}`);
  return data.data;
}

export async function issueInvoiceApi(id, payload, idempotencyKey) {
  const { data } = await apiClient.post(`/invoices/${id}/issue`, payload, {
    headers: idempotencyKey ? { 'Idempotency-Key': idempotencyKey } : undefined,
  });
  return data.data;
}

export async function voidInvoiceApi(id, payload) {
  const { data } = await apiClient.post(`/invoices/${id}/void`, payload);
  return data.data;
}

export async function createCreditNoteApi(id, payload) {
  const { data } = await apiClient.post(`/invoices/${id}/credit-note`, payload);
  return data.data;
}

export async function fetchInvoicePrintHtmlApi(id, format = 'a4') {
  try {
    const res = await apiClient.get(`/invoices/${id}/print`, {
      params: { format },
      responseType: 'text',
    });
    return res.data;
  } catch (error) {
    // Error response might still be JSON string when responseType='text'.
    if (typeof error?.response?.data === 'string') {
      try {
        const json = JSON.parse(error.response.data);
        if (json?.error) {
          const wrapped = new Error(json.error.message || 'Failed to render print preview.');
          wrapped.apiError = {
            status: error.response.status,
            code: json.error.code || 'HTTP_ERROR',
            message: json.error.message || 'Failed to render print preview.',
            details: json.error.details ?? null,
            requestId: json.error.requestId || null,
          };
          throw wrapped;
        }
      } catch (e) {
        if (e.apiError) throw e;
      }
    }
    throw error;
  }
}

export async function downloadInvoicePdfApi(id, format = 'a4') {
  try {
    const res = await apiClient.get(`/invoices/${id}/pdf`, {
      params: { format },
      responseType: 'blob',
    });
    const cd = res.headers?.['content-disposition'] || '';
    const match = cd.match(/filename="?([^";]+)"?/i);
    const filename = match ? match[1] : `invoice-${format}.pdf`;
    return { blob: res.data, filename };
  } catch (error) {
    const parsed = await parseBlobError(error);
    const wrapped = new Error(parsed.message);
    wrapped.apiError = parsed;
    throw wrapped;
  }
}
