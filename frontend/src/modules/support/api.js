import { apiClient } from '../../api/client.js';

// Studio Owner Support Desk
export async function listOwnerTicketsApi(params = {}) {
  const { data } = await apiClient.get('/support/tickets', { params });
  return data.data;
}

export async function createOwnerTicketApi(payload) {
  const { data } = await apiClient.post('/support/tickets', payload);
  return data.data;
}

export async function getOwnerTicketApi(ticketId) {
  const { data } = await apiClient.get(`/support/tickets/${ticketId}`);
  return data.data;
}

export async function replyOwnerTicketApi(ticketId, payload) {
  const { data } = await apiClient.post(`/support/tickets/${ticketId}/messages`, payload);
  return data.data;
}

export async function updateOwnerTicketStatusApi(ticketId, status) {
  const { data } = await apiClient.post(`/support/tickets/${ticketId}/status`, { status });
  return data.data;
}

// Super Admin Support Queue
export async function listAdminTicketsApi(params = {}) {
  const { data } = await apiClient.get('/admin/tickets', { params });
  return data.data;
}

export async function getAdminTicketApi(ticketId) {
  const { data } = await apiClient.get(`/admin/tickets/${ticketId}`);
  return data.data;
}

export async function updateAdminTicketApi(ticketId, payload) {
  const { data } = await apiClient.patch(`/admin/tickets/${ticketId}`, payload);
  return data.data;
}

export async function replyAdminTicketApi(ticketId, payload) {
  const { data } = await apiClient.post(`/admin/tickets/${ticketId}/messages`, payload);
  return data.data;
}
