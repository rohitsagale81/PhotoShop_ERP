import { apiClient } from '../../api/client.js';

export async function fetchDashboardSummaryApi(salesPeriod = 'today') {
  const { data } = await apiClient.get('/reports/dashboard', {
    params: { salesPeriod },
  });
  return data.data;
}

export async function fetchNotificationsApi() {
  const { data } = await apiClient.get('/reports/notifications');
  return data.data;
}
