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
          message: parsedJson.error.message || 'Export failed.',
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

export async function fetchRevenueReportApi(params = {}) {
  const { data } = await apiClient.get('/reports/revenue', { params });
  return data.data;
}

export async function fetchPaymentsReportApi(params = {}) {
  const { data } = await apiClient.get('/reports/payments', { params });
  return data.data;
}

export async function fetchBookingsOrdersReportApi(params = {}) {
  const { data } = await apiClient.get('/reports/bookings-orders', { params });
  return data.data;
}

export async function fetchCustomerReportApi(params = {}) {
  const { data } = await apiClient.get('/reports/customers', { params });
  return data.data;
}

export async function fetchServiceReportApi(params = {}) {
  const { data } = await apiClient.get('/reports/services', { params });
  return data.data;
}

export async function fetchCashbookApi(params = {}) {
  const { data } = await apiClient.get('/reports/cashbook', { params });
  return data.data;
}

export async function exportReportCsvApi(params = {}) {
  try {
    const res = await apiClient.get('/reports/export', {
      params,
      responseType: 'blob',
    });
    const cd = res.headers?.['content-disposition'] || '';
    const match = cd.match(/filename="?([^";]+)"?/i);
    const filename = match ? match[1] : `photostudio-${params.report || 'report'}.csv`;
    return { blob: res.data, filename };
  } catch (error) {
    const parsed = await parseBlobError(error);
    const wrapped = new Error(parsed.message);
    wrapped.apiError = parsed;
    throw wrapped;
  }
}
