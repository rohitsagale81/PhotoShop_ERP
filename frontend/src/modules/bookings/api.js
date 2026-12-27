import { apiClient } from '../../api/client.js';

export async function listBookingsApi(params = {}) {
  const { data } = await apiClient.get('/bookings', { params });
  return data.data;
}

export async function getBookingApi(id) {
  const { data } = await apiClient.get(`/bookings/${id}`);
  return data.data;
}

export async function createBookingApi(payload, idempotencyKey) {
  const { data } = await apiClient.post('/bookings', payload, {
    headers: idempotencyKey ? { 'Idempotency-Key': idempotencyKey } : undefined,
  });
  return data.data;
}

export async function updateBookingApi(id, payload) {
  const { data } = await apiClient.patch(`/bookings/${id}`, payload);
  return data.data;
}

export async function rescheduleBookingApi(id, payload) {
  const { data } = await apiClient.post(`/bookings/${id}/reschedule`, payload);
  return data.data;
}

export async function cancelBookingApi(id, payload) {
  const { data } = await apiClient.post(`/bookings/${id}/cancel`, payload);
  return data.data;
}

export async function transitionBookingStatusApi(id, payload) {
  const { data } = await apiClient.post(`/bookings/${id}/status`, payload);
  return data.data;
}
