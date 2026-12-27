import { apiClient } from '../../api/client.js';

export async function listAuditLogsApi(params = {}) {
  const { data } = await apiClient.get('/audit-logs', { params });
  return data.data;
}
