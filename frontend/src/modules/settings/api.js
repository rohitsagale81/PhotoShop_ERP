import { apiClient } from '../../api/client.js';

export async function getStudioSettingsApi() {
  const { data } = await apiClient.get('/settings');
  return data.data;
}

export async function updateStudioSettingsApi(payload) {
  const { data } = await apiClient.patch('/settings', payload);
  return data.data;
}

export async function uploadLogoMetadataApi(payload) {
  const { data } = await apiClient.post('/settings/logo', payload);
  return data.data;
}

export async function uploadUpiQrMetadataApi(payload) {
  const { data } = await apiClient.post('/settings/upi-qr', payload);
  return data.data;
}
