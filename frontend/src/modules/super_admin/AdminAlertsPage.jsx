import React, { useCallback, useEffect, useState } from 'react';
import { CheckCircle2, RefreshCw, ShieldAlert, Unlock } from 'lucide-react';
import { apiClient, parseApiError } from '../../api/client.js';
import { ApiErrorBanner, PageHeader, StatusBadge } from '../../components/Feedback.jsx';
import { formatDateTime } from '../../utils/format.js';

const ALERT_TYPES = [
  { key: 'all', label: 'All Types' },
  { key: 'login_lockout', label: 'Login Lockout' },
  { key: 'token_reuse', label: 'Token Reuse' },
  { key: 'spoofing_attempt', label: 'Spoofing Attempt' },
  { key: 'rate_limit_spike', label: 'Rate Limit Spike' },
];

const SEVERITY_STYLES = {
  critical: 'bg-rose-100 text-rose-900 border-rose-300',
  high: 'bg-amber-100 text-amber-900 border-amber-300',
  medium: 'bg-slate-100 text-slate-800 border-slate-300',
};

export function AdminAlertsPage() {
  const [statusFilter, setStatusFilter] = useState('open');
  const [typeFilter, setTypeFilter] = useState('all');
  const [items, setItems] = useState([]);
  const [counts, setCounts] = useState({ open: 0, acknowledged: 0, resolved: 0, criticalOpen: 0 });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [notice, setNotice] = useState(null);

  const [unlockEmail, setUnlockEmail] = useState('');
  const [unlockAudience, setUnlockAudience] = useState('STUDIO_OWNER');
  const [unlocking, setUnlocking] = useState(false);

  const loadAlerts = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const { data } = await apiClient.get('/admin/alerts', {
        params: { status: statusFilter, alertType: typeFilter, limit: 100 },
      });
      setItems(data.data.items || []);
      setCounts(data.data.counts || { open: 0, acknowledged: 0, resolved: 0, criticalOpen: 0 });
    } catch (err) {
      setError(err.apiError || parseApiError(err));
    } finally {
      setLoading(false);
    }
  }, [statusFilter, typeFilter]);

  useEffect(() => {
    loadAlerts();
  }, [loadAlerts]);

  async function handleAction(alertId, action) {
    setError(null);
    setNotice(null);
    try {
      await apiClient.post(`/admin/alerts/${alertId}/${action}`);
      setNotice(`Alert marked as ${action}d.`);
      loadAlerts();
    } catch (err) {
      setError(err.apiError || parseApiError(err));
    }
  }

  async function handleUnlock(e) {
    e.preventDefault();
    if (!unlockEmail.trim()) return;
    setUnlocking(true);
    setError(null);
    setNotice(null);
    try {
      const { data } = await apiClient.post('/admin/alerts/unlock-login', {
        audience: unlockAudience,
        email: unlockEmail.trim(),
      });
      setNotice(
        `Unlocked ${unlockAudience} login (${data.data.clearedLockouts} lockout record(s) cleared).`
      );
      setUnlockEmail('');
    } catch (err) {
      setError(err.apiError || parseApiError(err));
    } finally {
      setUnlocking(false);
    }
  }

  return (
    <div className="space-y-6">
      <PageHeader
        title="Security Alerts"
        subtitle="Real-time lockouts, refresh-token reuse, tenant spoofing, and rate-limit spikes"
        action={
          <button type="button" onClick={loadAlerts} className="btn-secondary text-xs">
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
            Refresh
          </button>
        }
      />

      {notice && (
        <div className="flex items-center justify-between rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-2.5 text-xs font-medium text-emerald-900">
          <span>{notice}</span>
          <button type="button" onClick={() => setNotice(null)} className="underline">
            Dismiss
          </button>
        </div>
      )}

      <ApiErrorBanner error={error} onDismiss={() => setError(null)} />

      {/* Summary KPIs */}
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <div className="card-surface p-4">
          <p className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">Open</p>
          <p className="mt-1 text-2xl font-bold tabular-nums text-slate-900">{counts.open}</p>
        </div>
        <div className="card-surface p-4">
          <p className="text-[11px] font-semibold uppercase tracking-wide text-rose-600">
            Critical Open
          </p>
          <p className="mt-1 text-2xl font-bold tabular-nums text-rose-700">
            {counts.criticalOpen}
          </p>
        </div>
        <div className="card-surface p-4">
          <p className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">
            Acknowledged
          </p>
          <p className="mt-1 text-2xl font-bold tabular-nums text-amber-700">
            {counts.acknowledged}
          </p>
        </div>
        <div className="card-surface p-4">
          <p className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">
            Resolved
          </p>
          <p className="mt-1 text-2xl font-bold tabular-nums text-emerald-700">
            {counts.resolved}
          </p>
        </div>
      </div>

      {/* Filters */}
      <div className="card-surface flex flex-wrap items-center justify-between gap-3 p-4">
        <div className="flex flex-wrap gap-1.5">
          {['open', 'acknowledged', 'resolved', 'all'].map((s) => (
            <button
              key={s}
              type="button"
              onClick={() => setStatusFilter(s)}
              className={`min-h-[38px] rounded-lg px-3 py-1.5 text-xs font-semibold capitalize transition ${
                statusFilter === s
                  ? 'bg-slate-900 text-white'
                  : 'bg-slate-100 text-slate-700 hover:bg-slate-200'
              }`}
            >
              {s}
            </button>
          ))}
        </div>
        <select
          value={typeFilter}
          onChange={(e) => setTypeFilter(e.target.value)}
          className="input-field w-full sm:w-52"
          aria-label="Filter alert type"
        >
          {ALERT_TYPES.map((t) => (
            <option key={t.key} value={t.key}>
              {t.label}
            </option>
          ))}
        </select>
      </div>

      {/* Alerts Table */}
      <div className="card-surface overflow-hidden">
        <div className="overflow-x-auto">
          <table className="min-w-full divide-y divide-slate-200 text-xs">
            <thead className="bg-slate-50 text-left font-semibold uppercase tracking-wide text-slate-500">
              <tr>
                <th className="px-4 py-3">Severity</th>
                <th className="px-4 py-3">Type</th>
                <th className="px-4 py-3">Summary</th>
                <th className="px-4 py-3">Audience</th>
                <th className="px-4 py-3">Status</th>
                <th className="px-4 py-3">Created</th>
                <th className="px-4 py-3 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 bg-white">
              {loading ? (
                <tr>
                  <td colSpan={7} className="px-4 py-10 text-center text-slate-500">
                    Loading alerts...
                  </td>
                </tr>
              ) : items.length === 0 ? (
                <tr>
                  <td colSpan={7} className="px-4 py-10 text-center text-slate-500">
                    <ShieldAlert className="mx-auto mb-2 h-6 w-6 text-slate-300" />
                    No security alerts match this filter.
                  </td>
                </tr>
              ) : (
                items.map((a) => (
                  <tr key={a.id} className="hover:bg-slate-50">
                    <td className="whitespace-nowrap px-4 py-3">
                      <span
                        className={`inline-flex rounded-full border px-2.5 py-0.5 text-[11px] font-semibold uppercase ${
                          SEVERITY_STYLES[a.severity] || SEVERITY_STYLES.medium
                        }`}
                      >
                        {a.severity}
                      </span>
                    </td>
                    <td className="whitespace-nowrap px-4 py-3 font-mono text-[11px] font-semibold text-slate-800">
                      {a.alertType}
                    </td>
                    <td className="min-w-[220px] px-4 py-3 text-slate-800">{a.summary}</td>
                    <td className="whitespace-nowrap px-4 py-3 font-mono text-[11px] text-slate-600">
                      {a.audience || '—'}
                    </td>
                    <td className="whitespace-nowrap px-4 py-3">
                      <StatusBadge
                        status={
                          a.status === 'resolved'
                            ? 'active'
                            : a.status === 'acknowledged'
                            ? 'past_due'
                            : 'expired'
                        }
                        label={a.status}
                      />
                    </td>
                    <td className="whitespace-nowrap px-4 py-3 tabular-nums text-slate-500">
                      {formatDateTime(a.createdAt)}
                    </td>
                    <td className="whitespace-nowrap px-4 py-3 text-right">
                      <div className="inline-flex gap-1.5">
                        {a.status === 'open' && (
                          <button
                            type="button"
                            onClick={() => handleAction(a.id, 'acknowledge')}
                            className="rounded border border-slate-300 px-2.5 py-1 text-[11px] font-semibold text-slate-700 hover:bg-slate-100"
                          >
                            Acknowledge
                          </button>
                        )}
                        {a.status !== 'resolved' && (
                          <button
                            type="button"
                            onClick={() => handleAction(a.id, 'resolve')}
                            className="inline-flex items-center gap-1 rounded bg-emerald-600 px-2.5 py-1 text-[11px] font-semibold text-white hover:bg-emerald-700"
                          >
                            <CheckCircle2 className="h-3 w-3" />
                            Resolve
                          </button>
                        )}
                      </div>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* Explicit Login Unlock Form */}
      <form onSubmit={handleUnlock} className="card-surface space-y-3 p-5">
        <div className="flex items-center gap-2">
          <Unlock className="h-4 w-4 text-amber-600" />
          <h2 className="text-sm font-bold text-slate-900">Unlock Locked Account</h2>
        </div>
        <p className="text-xs text-slate-500">
          Manually clear 3-strike login lockouts for a verified Studio Owner or Admin email (audit-logged).
        </p>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-12">
          <select
            value={unlockAudience}
            onChange={(e) => setUnlockAudience(e.target.value)}
            className="input-field sm:col-span-3"
          >
            <option value="STUDIO_OWNER">STUDIO_OWNER</option>
            <option value="SUPER_ADMIN">SUPER_ADMIN</option>
          </select>
          <input
            type="email"
            required
            value={unlockEmail}
            onChange={(e) => setUnlockEmail(e.target.value)}
            placeholder="owner@studio.in"
            className="input-field sm:col-span-6"
          />
          <button
            type="submit"
            disabled={unlocking}
            className="btn-primary sm:col-span-3"
          >
            {unlocking ? 'Unlocking...' : 'Unlock Login'}
          </button>
        </div>
      </form>
    </div>
  );
}
