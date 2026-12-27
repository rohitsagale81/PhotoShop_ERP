import React, { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  Building2,
  CalendarPlus,
  CheckCircle2,
  ClipboardCheck,
  CreditCard,
  Edit3,
  Eye,
  Plus,
  RefreshCw,
  Search,
  ShieldAlert,
  ShieldCheck,
  Trash2,
  XCircle,
} from 'lucide-react';
import { parseApiError } from '../../api/client.js';
import { ApiErrorBanner, PageHeader, StatusBadge } from '../../components/Feedback.jsx';
import { Modal } from '../../components/Modal.jsx';
import {
  formatDate,
  formatDateTime,
  formatInr,
  newIdempotencyKey,
  paiseToRupeeInput,
  rupeesToPaise,
} from '../../utils/format.js';
import {
  approveSignupRequestApi,
  createAdminPlanApi,
  extendSubscriptionApi,
  fetchAdminKpisApi,
  inspectAdminTenantApi,
  listAdminPlansApi,
  listAdminTenantsApi,
  listSignupRequestsApi,
  manualActivateSubscriptionApi,
  reactivateTenantApi,
  rejectSignupRequestApi,
  suspendTenantApi,
  updateAdminPlanApi,
} from './api.js';

export function AdminDashboardPage() {
  const [kpis, setKpis] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const loadKpis = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setKpis(await fetchAdminKpisApi());
    } catch (err) {
      setError(err.apiError || parseApiError(err));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadKpis();
  }, [loadKpis]);

  return (
    <div className="space-y-6">
      <PageHeader
        title="Platform KPIs"
        subtitle="Aggregate control-plane metrics only (zero tenant customer PII)."
        action={
          <button type="button" onClick={loadKpis} disabled={loading} className="btn-secondary text-xs">
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
            Refresh
          </button>
        }
      />

      <ApiErrorBanner error={error} onDismiss={() => setError(null)} />

      {loading && !kpis ? (
        <div className="card-surface py-12 text-center text-xs text-slate-500">
          Loading platform KPIs...
        </div>
      ) : kpis ? (
        <>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
            <Link
              to="/admin/requests"
              className={`card-surface p-5 transition hover:shadow-md ${
                (kpis.pendingSignupRequests ?? 0) > 0
                  ? 'border-amber-300 bg-amber-50/70'
                  : ''
              }`}
            >
              <div className="flex items-center justify-between">
                <p className="text-xs font-semibold uppercase tracking-wide text-slate-600">
                  Pending Approvals
                </p>
                <ClipboardCheck className="h-4 w-4 text-amber-600" />
              </div>
              <p className="mt-2 text-2xl font-bold text-slate-900">
                {kpis.pendingSignupRequests ?? 0}
              </p>
              <p className="mt-1 text-xs font-medium text-amber-800">
                {(kpis.pendingSignupRequests ?? 0) > 0 ? 'Review signup queue →' : 'All caught up'}
              </p>
            </Link>

            <div className="card-surface p-5">
              <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                Total Tenants
              </p>
              <p className="mt-2 text-2xl font-bold text-slate-900">{kpis.tenants?.total ?? 0}</p>
              <p className="mt-1 text-xs text-slate-500">
                {kpis.tenants?.active ?? 0} active • {kpis.tenants?.suspended ?? 0} suspended
              </p>
            </div>

            <div className="card-surface p-5">
              <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                Monthly SaaS Revenue
              </p>
              <p className="mt-2 text-2xl font-bold text-emerald-700">
                {formatInr(kpis.saasRevenue?.currentMonthCapturedMinor)}
              </p>
              <p className="mt-1 text-xs text-slate-500">Captured this month</p>
            </div>

            <div className="card-surface p-5">
              <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                Total SaaS Revenue
              </p>
              <p className="mt-2 text-2xl font-bold text-slate-900">
                {formatInr(kpis.saasRevenue?.totalCapturedMinor)}
              </p>
              <p className="mt-1 text-xs text-slate-500">
                {kpis.saasRevenue?.paidInvoiceCount ?? 0} paid SaaS invoices
              </p>
            </div>

            <div className="card-surface p-5">
              <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                SaaS Refunded
              </p>
              <p className="mt-2 text-2xl font-bold text-rose-700">
                {formatInr(kpis.saasRevenue?.refundedMinor)}
              </p>
              <p className="mt-1 text-xs text-slate-500">Currency: {kpis.saasRevenue?.currency || 'INR'}</p>
            </div>
          </div>

          <div className="card-surface p-5">
            <h2 className="text-sm font-bold text-slate-900">Subscriptions by Status</h2>
            <div className="mt-4 grid gap-3 sm:grid-cols-3 lg:grid-cols-6">
              {Object.keys(kpis.subscriptionsByStatus || {}).length === 0 ? (
                <p className="col-span-full text-xs text-slate-500">No subscriptions yet.</p>
              ) : (
                Object.entries(kpis.subscriptionsByStatus).map(([statusKey, count]) => (
                  <div
                    key={statusKey}
                    className="rounded-xl border border-slate-200 bg-slate-50 p-3 text-center"
                  >
                    <StatusBadge status={statusKey} />
                    <p className="mt-2 text-xl font-bold text-slate-900">{count}</p>
                  </div>
                ))
              )}
            </div>
          </div>
        </>
      ) : null}
    </div>
  );
}

export function AdminTenantsPage() {
  const [tenants, setTenants] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [notice, setNotice] = useState(null);

  const [search, setSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState('');
  const [planFilter, setPlanFilter] = useState('');

  // Inspect modal
  const [inspectOpen, setInspectOpen] = useState(false);
  const [inspectData, setInspectData] = useState(null);
  const [inspectLoading, setInspectLoading] = useState(false);
  const [inspectError, setInspectError] = useState(null);

  // Suspend / Reactivate modal
  const [modAction, setModAction] = useState(null); // { type: 'suspend'|'reactivate', tenant }
  const [reason, setReason] = useState('');
  const [restoreStatus, setRestoreStatus] = useState('');
  const [modSaving, setModSaving] = useState(false);
  const [modError, setModError] = useState(null);

  const loadTenants = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const params = { limit: 100 };
      if (search.trim()) params.search = search.trim();
      if (statusFilter) params.status = statusFilter;
      if (planFilter) params.planCode = planFilter;
      const data = await listAdminTenantsApi(params);
      setTenants(data?.items || []);
    } catch (err) {
      setError(err.apiError || parseApiError(err));
    } finally {
      setLoading(false);
    }
  }, [search, statusFilter, planFilter]);

  useEffect(() => {
    loadTenants();
  }, [loadTenants]);

  async function openInspect(tenantId) {
    setInspectOpen(true);
    setInspectLoading(true);
    setInspectError(null);
    setInspectData(null);
    try {
      setInspectData(await inspectAdminTenantApi(tenantId));
    } catch (err) {
      setInspectError(err.apiError || parseApiError(err));
    } finally {
      setInspectLoading(false);
    }
  }

  function openModModal(type, tenant) {
    setModAction({ type, tenant });
    setReason('');
    setRestoreStatus('');
    setModError(null);
  }

  async function handleModSubmit(e) {
    e.preventDefault();
    if (!modAction) return;
    if (reason.trim().length < 5) {
      setModError({ code: 'VALIDATION', message: 'Reason must be at least 5 characters.' });
      return;
    }
    setModSaving(true);
    setModError(null);
    try {
      if (modAction.type === 'suspend') {
        await suspendTenantApi(modAction.tenant.id, { reason: reason.trim() });
        setNotice(`Tenant "${modAction.tenant.name}" suspended and active sessions revoked.`);
      } else {
        const payload = { reason: reason.trim() };
        if (restoreStatus) payload.restoreSubscriptionStatus = restoreStatus;
        await reactivateTenantApi(modAction.tenant.id, payload);
        setNotice(`Tenant "${modAction.tenant.name}" reactivated.`);
      }
      setModAction(null);
      await loadTenants();
    } catch (err) {
      setModError(err.apiError || parseApiError(err));
    } finally {
      setModSaving(false);
    }
  }

  return (
    <div className="space-y-5">
      <PageHeader
        title="Tenants"
        subtitle="Zero-PII operational tenant directory. Every read and status action is audit-logged."
        action={
          <button type="button" onClick={loadTenants} disabled={loading} className="btn-secondary text-xs">
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
            Refresh
          </button>
        }
      />

      {notice && (
        <div className="flex items-center justify-between rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-2.5 text-xs font-medium text-emerald-800">
          <span className="flex items-center gap-2">
            <CheckCircle2 className="h-4 w-4" />
            {notice}
          </span>
          <button type="button" onClick={() => setNotice(null)} className="underline">
            Dismiss
          </button>
        </div>
      )}

      <ApiErrorBanner error={error} onDismiss={() => setError(null)} />

      <div className="card-surface grid gap-3 p-4 sm:grid-cols-4">
        <div className="relative sm:col-span-2">
          <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search studio name or slug..."
            className="input-field pl-9 text-xs"
          />
        </div>
        <select
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          className="input-field text-xs"
        >
          <option value="">All statuses</option>
          <option value="active">Active</option>
          <option value="suspended">Suspended</option>
          <option value="archived">Archived</option>
        </select>
        <select
          value={planFilter}
          onChange={(e) => setPlanFilter(e.target.value)}
          className="input-field text-xs"
        >
          <option value="">All plans</option>
          <option value="basic">Basic</option>
          <option value="advanced">Advanced</option>
          <option value="premium">Premium</option>
        </select>
      </div>

      <div className="card-surface overflow-hidden">
        <div className="overflow-x-auto">
          <table className="min-w-full divide-y divide-slate-200 text-xs">
            <thead className="bg-slate-50 text-left font-semibold uppercase tracking-wide text-slate-500">
              <tr>
                <th className="px-4 py-3">Studio / Slug</th>
                <th className="px-4 py-3">Tenant Status</th>
                <th className="px-4 py-3">Subscription</th>
                <th className="px-4 py-3">Period / Trial End</th>
                <th className="px-4 py-3">Created</th>
                <th className="px-4 py-3 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 bg-white">
              {loading ? (
                <tr>
                  <td colSpan={6} className="px-4 py-10 text-center text-slate-500">
                    Loading tenants...
                  </td>
                </tr>
              ) : tenants.length === 0 ? (
                <tr>
                  <td colSpan={6} className="px-4 py-10 text-center text-slate-500">
                    No tenants found.
                  </td>
                </tr>
              ) : (
                tenants.map((t) => (
                  <tr key={t.id} className="hover:bg-slate-50">
                    <td className="px-4 py-3">
                      <div className="flex items-center gap-2 font-semibold text-slate-900">
                        <Building2 className="h-3.5 w-3.5 text-slate-400" />
                        {t.name}
                      </div>
                      <div className="font-mono text-[11px] text-slate-500">{t.slug}</div>
                    </td>
                    <td className="px-4 py-3">
                      <StatusBadge status={t.status} />
                    </td>
                    <td className="px-4 py-3">
                      {t.subscription ? (
                        <div className="space-y-1">
                          <span className="font-semibold text-slate-800">
                            {t.subscription.planName || t.subscription.planCode}
                          </span>
                          <div>
                            <StatusBadge status={t.subscription.status} />
                          </div>
                        </div>
                      ) : (
                        '—'
                      )}
                    </td>
                    <td className="px-4 py-3 text-slate-600">
                      {t.subscription?.currentPeriodEnd
                        ? formatDate(t.subscription.currentPeriodEnd)
                        : t.subscription?.trialEndsAt
                        ? `Trial: ${formatDate(t.subscription.trialEndsAt)}`
                        : '—'}
                    </td>
                    <td className="px-4 py-3 text-slate-600">{formatDate(t.createdAt)}</td>
                    <td className="px-4 py-3 text-right">
                      <div className="inline-flex items-center gap-1.5">
                        <button
                          type="button"
                          onClick={() => openInspect(t.id)}
                          className="rounded-md border border-slate-200 px-2 py-1 text-slate-700 hover:bg-slate-100"
                          title="Inspect Operational Metadata"
                        >
                          <Eye className="h-3.5 w-3.5" />
                        </button>
                        {t.status !== 'suspended' ? (
                          <button
                            type="button"
                            onClick={() => openModModal('suspend', t)}
                            className="inline-flex items-center gap-1 rounded-md border border-rose-200 px-2 py-1 font-medium text-rose-700 hover:bg-rose-50"
                          >
                            <ShieldAlert className="h-3 w-3" />
                            Suspend
                          </button>
                        ) : (
                          <button
                            type="button"
                            onClick={() => openModModal('reactivate', t)}
                            className="inline-flex items-center gap-1 rounded-md border border-emerald-200 px-2 py-1 font-medium text-emerald-700 hover:bg-emerald-50"
                          >
                            <ShieldCheck className="h-3 w-3" />
                            Reactivate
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

      {/* Inspect Modal */}
      <Modal
        open={inspectOpen}
        title={inspectData ? inspectData.name : 'Tenant Operational Detail'}
        subtitle="Zero customer PII exposed — operational posture & aggregate counters only."
        onClose={() => setInspectOpen(false)}
        maxWidth="max-w-2xl"
      >
        {inspectLoading ? (
          <p className="py-8 text-center text-xs text-slate-500">Loading tenant detail...</p>
        ) : inspectError ? (
          <ApiErrorBanner error={inspectError} onDismiss={() => setInspectError(null)} />
        ) : inspectData ? (
          <div className="space-y-4 text-xs">
            <div className="grid gap-3 rounded-xl border border-slate-200 bg-slate-50 p-4 sm:grid-cols-2">
              <div>
                <p className="text-slate-500">Tenant ID</p>
                <p className="font-mono text-[11px] font-semibold text-slate-800">
                  {inspectData.id}
                </p>
              </div>
              <div>
                <p className="text-slate-500">Status</p>
                <StatusBadge status={inspectData.status} />
              </div>
              <div>
                <p className="text-slate-500">Locale</p>
                <p className="font-medium text-slate-800">
                  {inspectData.countryCode} • {inspectData.defaultCurrency} • {inspectData.timezone}
                </p>
              </div>
              <div>
                <p className="text-slate-500">Owner Posture</p>
                <p className="font-medium text-slate-800">
                  {inspectData.ownerPosture
                    ? `${inspectData.ownerPosture.status} • Last login: ${
                        inspectData.ownerPosture.lastLoginAt
                          ? formatDateTime(inspectData.ownerPosture.lastLoginAt)
                          : 'Never'
                      }`
                    : '—'}
                </p>
              </div>
              {inspectData.suspensionReason && (
                <div className="sm:col-span-2 text-rose-700">
                  <strong>Suspension Reason:</strong> {inspectData.suspensionReason}
                </div>
              )}
            </div>

            {inspectData.subscription && (
              <div className="rounded-xl border border-slate-200 p-4">
                <p className="mb-2 font-bold text-slate-900">Subscription</p>
                <dl className="grid gap-2 sm:grid-cols-2">
                  <div className="flex justify-between">
                    <dt className="text-slate-500">Plan</dt>
                    <dd className="font-semibold">{inspectData.subscription.planName}</dd>
                  </div>
                  <div className="flex justify-between">
                    <dt className="text-slate-500">Status</dt>
                    <dd><StatusBadge status={inspectData.subscription.status} /></dd>
                  </div>
                  <div className="flex justify-between">
                    <dt className="text-slate-500">Period End</dt>
                    <dd>{formatDate(inspectData.subscription.currentPeriodEnd)}</dd>
                  </div>
                  <div className="flex justify-between">
                    <dt className="text-slate-500">Grace End</dt>
                    <dd>{formatDate(inspectData.subscription.graceEndsAt)}</dd>
                  </div>
                </dl>
              </div>
            )}

            <div className="rounded-xl border border-slate-200 p-4">
              <p className="mb-2 font-bold text-slate-900">Aggregate Usage Counters</p>
              {!inspectData.usageCounters?.length ? (
                <p className="text-slate-500">No counters recorded yet.</p>
              ) : (
                <div className="grid gap-2 sm:grid-cols-2">
                  {inspectData.usageCounters.map((c) => (
                    <div
                      key={`${c.metricKey}_${c.periodKey}`}
                      className="flex justify-between rounded bg-slate-50 px-3 py-1.5"
                    >
                      <span className="font-mono text-slate-600">
                        {c.metricKey} ({c.periodKey})
                      </span>
                      <span className="font-bold text-slate-900">{c.currentValue}</span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        ) : null}
      </Modal>

      {/* Suspend / Reactivate Confirmation Modal */}
      <Modal
        open={Boolean(modAction)}
        title={
          modAction
            ? `${modAction.type === 'suspend' ? 'Suspend' : 'Reactivate'} ${modAction.tenant.name}`
            : ''
        }
        subtitle={
          modAction?.type === 'suspend'
            ? 'Immediately bumps token_version, revokes active refresh sessions, and blocks API access.'
            : 'Restores tenant access and clears entitlement cache immediately.'
        }
        onClose={() => setModAction(null)}
        maxWidth="max-w-lg"
      >
        <form onSubmit={handleModSubmit} className="space-y-4">
          <ApiErrorBanner error={modError} onDismiss={() => setModError(null)} />
          <div>
            <label className="mb-1 block text-xs font-medium text-slate-700">
              Audit Reason (min 5 chars)
            </label>
            <textarea
              required
              minLength={5}
              rows={3}
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              className="input-field text-xs"
              placeholder="Explain the operational reason for this action..."
            />
          </div>
          {modAction?.type === 'reactivate' && (
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">
                Restore Subscription Status (optional)
              </label>
              <select
                value={restoreStatus}
                onChange={(e) => setRestoreStatus(e.target.value)}
                className="input-field text-xs"
              >
                <option value="">Auto-detect from dates</option>
                <option value="trialing">Trialing</option>
                <option value="active">Active</option>
                <option value="grace_period">Grace Period (read-only)</option>
              </select>
            </div>
          )}
          <div className="flex justify-end gap-2">
            <button type="button" onClick={() => setModAction(null)} className="btn-secondary">
              Cancel
            </button>
            <button
              type="submit"
              disabled={modSaving}
              className={
                modAction?.type === 'suspend'
                  ? 'rounded-lg bg-rose-600 px-4 py-2 text-sm font-semibold text-white hover:bg-rose-700 disabled:opacity-50'
                  : 'btn-primary'
              }
            >
              {modSaving
                ? 'Processing...'
                : modAction?.type === 'suspend'
                ? 'Confirm Suspend'
                : 'Confirm Reactivate'}
            </button>
          </div>
        </form>
      </Modal>
    </div>
  );
}

function emptyEntRow() {
  return {
    key: `${Date.now()}_${Math.random().toString(16).slice(2)}`,
    featureKey: '',
    valueType: 'boolean',
    boolValue: true,
    intValue: '0',
    textValue: '',
  };
}

function mapEntToDraft(ent) {
  return {
    key: ent.id || `${Date.now()}_${Math.random().toString(16).slice(2)}`,
    featureKey: ent.featureKey,
    valueType: ent.valueType,
    boolValue: ent.boolValue ?? true,
    intValue: ent.intValue !== null && ent.intValue !== undefined ? String(ent.intValue) : '0',
    textValue: ent.textValue || '',
  };
}

function serializeEntDrafts(rows) {
  return rows
    .filter((r) => r.featureKey.trim())
    .map((r) => {
      const base = { featureKey: r.featureKey.trim().toLowerCase(), valueType: r.valueType };
      if (r.valueType === 'boolean') base.boolValue = Boolean(r.boolValue);
      if (r.valueType === 'integer_limit') base.intValue = Number(r.intValue || 0);
      if (r.valueType === 'text') base.textValue = r.textValue;
      return base;
    });
}

export function AdminPlansPage() {
  const [plans, setPlans] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [notice, setNotice] = useState(null);

  const [modalOpen, setModalOpen] = useState(false);
  const [editingPlan, setEditingPlan] = useState(null);
  const [form, setForm] = useState({
    code: 'basic',
    name: '',
    description: '',
    billingInterval: 'monthly',
    planVersion: '1',
    priceRupees: '0.00',
    taxRateBps: '1800',
    sortOrder: '0',
    isPublic: true,
    isActive: true,
  });
  const [entRows, setEntRows] = useState([]);
  const [saving, setSaving] = useState(false);
  const [formError, setFormError] = useState(null);

  const loadPlans = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const list = await listAdminPlansApi();
      setPlans(Array.isArray(list) ? list : []);
    } catch (err) {
      setError(err.apiError || parseApiError(err));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadPlans();
  }, [loadPlans]);

  function openCreate() {
    setEditingPlan(null);
    setForm({
      code: 'basic',
      name: '',
      description: '',
      billingInterval: 'monthly',
      planVersion: '1',
      priceRupees: '0.00',
      taxRateBps: '1800',
      sortOrder: '0',
      isPublic: true,
      isActive: true,
    });
    setEntRows([emptyEntRow()]);
    setFormError(null);
    setModalOpen(true);
  }

  function openEdit(plan) {
    setEditingPlan(plan);
    setForm({
      code: plan.code,
      name: plan.name,
      description: plan.description || '',
      billingInterval: plan.billingInterval,
      planVersion: String(plan.planVersion),
      priceRupees: paiseToRupeeInput(plan.priceMinor),
      taxRateBps: String(plan.taxRateBps),
      sortOrder: String(plan.sortOrder ?? 0),
      isPublic: Boolean(plan.isPublic),
      isActive: Boolean(plan.isActive),
    });
    setEntRows((plan.entitlements || []).map(mapEntToDraft));
    setFormError(null);
    setModalOpen(true);
  }

  async function handleSave(e) {
    e.preventDefault();
    setFormError(null);
    const pricePaise = rupeesToPaise(form.priceRupees);
    if (pricePaise === null) {
      setFormError({ code: 'VALIDATION', message: 'Invalid price amount.' });
      return;
    }

    const ents = serializeEntDrafts(entRows);
    setSaving(true);
    try {
      if (editingPlan) {
        await updateAdminPlanApi(editingPlan.id, {
          name: form.name.trim(),
          description: form.description.trim() || null,
          priceMinor: pricePaise,
          taxRateBps: Number(form.taxRateBps) || 0,
          sortOrder: Number(form.sortOrder) || 0,
          isPublic: Boolean(form.isPublic),
          isActive: Boolean(form.isActive),
          entitlements: ents,
        });
        setNotice(`Plan "${form.name}" updated. All entitlement caches invalidated.`);
      } else {
        await createAdminPlanApi({
          code: form.code,
          name: form.name.trim(),
          description: form.description.trim() || null,
          billingInterval: form.billingInterval,
          planVersion: Number(form.planVersion) || 1,
          priceMinor: pricePaise,
          taxRateBps: Number(form.taxRateBps) || 0,
          currency: 'INR',
          sortOrder: Number(form.sortOrder) || 0,
          isPublic: Boolean(form.isPublic),
          isActive: Boolean(form.isActive),
          entitlements: ents,
        });
        setNotice(`Plan "${form.name}" created. Entitlement caches invalidated.`);
      }
      setModalOpen(false);
      await loadPlans();
    } catch (err) {
      setFormError(err.apiError || parseApiError(err));
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="space-y-5">
      <PageHeader
        title="Plans & Entitlements"
        subtitle="Configure Basic, Advanced, and Premium tiers. Saves invalidate backend entitlement caches immediately."
        action={
          <button type="button" onClick={openCreate} className="btn-primary text-xs">
            <Plus className="h-4 w-4" />
            New Plan Version
          </button>
        }
      />

      {notice && (
        <div className="flex items-center justify-between rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-2.5 text-xs font-medium text-emerald-800">
          <span className="flex items-center gap-2">
            <CheckCircle2 className="h-4 w-4" />
            {notice}
          </span>
          <button type="button" onClick={() => setNotice(null)} className="underline">
            Dismiss
          </button>
        </div>
      )}

      <ApiErrorBanner error={error} onDismiss={() => setError(null)} />

      <div className="card-surface overflow-hidden">
        <div className="overflow-x-auto">
          <table className="min-w-full divide-y divide-slate-200 text-xs">
            <thead className="bg-slate-50 text-left font-semibold uppercase tracking-wide text-slate-500">
              <tr>
                <th className="px-4 py-3">Plan</th>
                <th className="px-4 py-3">Interval / Ver</th>
                <th className="px-4 py-3 text-right">Price (Excl. GST)</th>
                <th className="px-4 py-3">Visibility</th>
                <th className="px-4 py-3 text-right">Entitlements</th>
                <th className="px-4 py-3 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 bg-white">
              {loading ? (
                <tr>
                  <td colSpan={6} className="px-4 py-10 text-center text-slate-500">
                    Loading plans...
                  </td>
                </tr>
              ) : plans.length === 0 ? (
                <tr>
                  <td colSpan={6} className="px-4 py-10 text-center text-slate-500">
                    No plans configured.
                  </td>
                </tr>
              ) : (
                plans.map((p) => (
                  <tr key={p.id} className="hover:bg-slate-50">
                    <td className="px-4 py-3">
                      <div className="font-semibold text-slate-900">{p.name}</div>
                      <div className="text-[11px] uppercase text-slate-500">{p.code}</div>
                    </td>
                    <td className="px-4 py-3 capitalize text-slate-700">
                      {p.billingInterval} • v{p.planVersion}
                    </td>
                    <td className="px-4 py-3 text-right font-semibold text-slate-900">
                      {formatInr(p.priceMinor)}{' '}
                      <span className="font-normal text-slate-400">
                        ({p.taxRateBps / 100}% GST)
                      </span>
                    </td>
                    <td className="px-4 py-3">
                      <div className="flex flex-wrap gap-1">
                        <StatusBadge status={p.isActive ? 'active' : 'cancelled'} label={p.isActive ? 'Active' : 'Inactive'} />
                        {p.isPublic && (
                          <span className="rounded-full bg-indigo-50 px-2 py-0.5 text-[10px] font-medium text-indigo-700">
                            Public
                          </span>
                        )}
                      </div>
                    </td>
                    <td className="px-4 py-3 text-right font-mono text-slate-700">
                      {p.entitlements?.length || 0} keys
                    </td>
                    <td className="px-4 py-3 text-right">
                      <button
                        type="button"
                        onClick={() => openEdit(p)}
                        className="inline-flex items-center gap-1 rounded-md border border-slate-200 px-2.5 py-1 font-medium text-slate-700 hover:bg-slate-100"
                      >
                        <Edit3 className="h-3.5 w-3.5" />
                        Edit
                      </button>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* Create / Edit Plan Modal */}
      <Modal
        open={modalOpen}
        title={editingPlan ? `Edit Plan: ${editingPlan.name}` : 'Create Subscription Plan'}
        subtitle="Changes invalidate all tenant entitlement caches immediately."
        onClose={() => setModalOpen(false)}
        maxWidth="max-w-4xl"
      >
        <form onSubmit={handleSave} className="space-y-4">
          <ApiErrorBanner error={formError} onDismiss={() => setFormError(null)} />

          <div className="grid gap-3 sm:grid-cols-3">
            {!editingPlan && (
              <>
                <div>
                  <label className="mb-1 block text-xs font-medium text-slate-700">Tier Code</label>
                  <select
                    value={form.code}
                    onChange={(e) => setForm((p) => ({ ...p, code: e.target.value }))}
                    className="input-field text-xs"
                  >
                    <option value="basic">basic</option>
                    <option value="advanced">advanced</option>
                    <option value="premium">premium</option>
                  </select>
                </div>
                <div>
                  <label className="mb-1 block text-xs font-medium text-slate-700">Interval</label>
                  <select
                    value={form.billingInterval}
                    onChange={(e) => setForm((p) => ({ ...p, billingInterval: e.target.value }))}
                    className="input-field text-xs"
                  >
                    <option value="monthly">monthly</option>
                    <option value="yearly">yearly</option>
                  </select>
                </div>
                <div>
                  <label className="mb-1 block text-xs font-medium text-slate-700">Version</label>
                  <input
                    type="number"
                    min="1"
                    value={form.planVersion}
                    onChange={(e) => setForm((p) => ({ ...p, planVersion: e.target.value }))}
                    className="input-field text-xs"
                  />
                </div>
              </>
            )}

            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Display Name</label>
              <input
                required
                value={form.name}
                onChange={(e) => setForm((p) => ({ ...p, name: e.target.value }))}
                className="input-field text-xs"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Price (₹)</label>
              <input
                type="number"
                step="0.01"
                min="0"
                required
                value={form.priceRupees}
                onChange={(e) => setForm((p) => ({ ...p, priceRupees: e.target.value }))}
                className="input-field text-xs"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">
                GST Rate (bps, 1800 = 18%)
              </label>
              <input
                type="number"
                min="0"
                max="10000"
                value={form.taxRateBps}
                onChange={(e) => setForm((p) => ({ ...p, taxRateBps: e.target.value }))}
                className="input-field text-xs"
              />
            </div>
            <div className="sm:col-span-2">
              <label className="mb-1 block text-xs font-medium text-slate-700">Description</label>
              <input
                value={form.description}
                onChange={(e) => setForm((p) => ({ ...p, description: e.target.value }))}
                className="input-field text-xs"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Sort Order</label>
              <input
                type="number"
                value={form.sortOrder}
                onChange={(e) => setForm((p) => ({ ...p, sortOrder: e.target.value }))}
                className="input-field text-xs"
              />
            </div>
          </div>

          <div className="flex gap-6 text-xs text-slate-700">
            <label className="flex items-center gap-2">
              <input
                type="checkbox"
                checked={form.isPublic}
                onChange={(e) => setForm((p) => ({ ...p, isPublic: e.target.checked }))}
              />
              Public (visible to Studio Owners)
            </label>
            <label className="flex items-center gap-2">
              <input
                type="checkbox"
                checked={form.isActive}
                onChange={(e) => setForm((p) => ({ ...p, isActive: e.target.checked }))}
              />
              Active
            </label>
          </div>

          {/* Entitlements Editor */}
          <div className="space-y-2 border-t border-slate-200 pt-4">
            <div className="flex items-center justify-between">
              <h3 className="text-xs font-bold uppercase tracking-wide text-slate-600">
                Entitlements ({entRows.length})
              </h3>
              <button
                type="button"
                onClick={() => setEntRows((prev) => [...prev, emptyEntRow()])}
                className="btn-secondary px-2.5 py-1 text-xs"
              >
                <Plus className="h-3.5 w-3.5" />
                Add Key
              </button>
            </div>
            <div className="max-h-64 space-y-2 overflow-y-auto pr-1">
              {entRows.map((row, idx) => (
                <div key={row.key} className="grid grid-cols-12 items-center gap-2 rounded-lg bg-slate-50 p-2">
                  <input
                    value={row.featureKey}
                    onChange={(e) =>
                      setEntRows((prev) =>
                        prev.map((r, i) => (i === idx ? { ...r, featureKey: e.target.value } : r))
                      )
                    }
                    placeholder="feature_key"
                    className="input-field col-span-5 py-1 font-mono text-xs"
                  />
                  <select
                    value={row.valueType}
                    onChange={(e) =>
                      setEntRows((prev) =>
                        prev.map((r, i) => (i === idx ? { ...r, valueType: e.target.value } : r))
                      )
                    }
                    className="input-field col-span-3 py-1 text-xs"
                  >
                    <option value="boolean">boolean</option>
                    <option value="integer_limit">integer_limit</option>
                    <option value="text">text</option>
                  </select>
                  <div className="col-span-3">
                    {row.valueType === 'boolean' ? (
                      <select
                        value={row.boolValue ? 'true' : 'false'}
                        onChange={(e) =>
                          setEntRows((prev) =>
                            prev.map((r, i) =>
                              i === idx ? { ...r, boolValue: e.target.value === 'true' } : r
                            )
                          )
                        }
                        className="input-field py-1 text-xs"
                      >
                        <option value="true">true</option>
                        <option value="false">false</option>
                      </select>
                    ) : row.valueType === 'integer_limit' ? (
                      <input
                        type="number"
                        value={row.intValue}
                        onChange={(e) =>
                          setEntRows((prev) =>
                            prev.map((r, i) => (i === idx ? { ...r, intValue: e.target.value } : r))
                          )
                        }
                        placeholder="-1 = unlimited"
                        className="input-field py-1 text-xs"
                      />
                    ) : (
                      <input
                        value={row.textValue}
                        onChange={(e) =>
                          setEntRows((prev) =>
                            prev.map((r, i) => (i === idx ? { ...r, textValue: e.target.value } : r))
                          )
                        }
                        className="input-field py-1 text-xs"
                      />
                    )}
                  </div>
                  <button
                    type="button"
                    onClick={() => setEntRows((prev) => prev.filter((_, i) => i !== idx))}
                    className="col-span-1 flex justify-center rounded p-1 text-rose-500 hover:bg-rose-50"
                    aria-label="Remove entitlement"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </div>
              ))}
            </div>
          </div>

          <div className="flex justify-end gap-2 border-t border-slate-200 pt-4">
            <button type="button" onClick={() => setModalOpen(false)} className="btn-secondary">
              Cancel
            </button>
            <button type="submit" disabled={saving} className="btn-primary">
              {saving ? 'Saving...' : 'Save Plan'}
            </button>
          </div>
        </form>
      </Modal>
    </div>
  );
}

export function AdminSubscriptionsPage() {
  const [tenants, setTenants] = useState([]);
  const [plans, setPlans] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  // Manual Activation Form
  const [actForm, setActForm] = useState({
    tenantId: '',
    planId: '',
    paymentMode: 'bank_transfer',
    referenceNumber: '',
    periodDays: '',
    amountRupees: '',
    discountRupees: '0',
    isInterState: true,
    existingInvoiceId: '',
    notes: '',
  });
  const [actIdemKey, setActIdemKey] = useState(() => newIdempotencyKey('saas_act'));
  const [actSaving, setActSaving] = useState(false);
  const [actError, setActError] = useState(null);
  const [actResult, setActResult] = useState(null);

  // Extension Form
  const [extForm, setExtForm] = useState({
    tenantId: '',
    targetStatus: 'active',
    days: '7',
    reason: '',
  });
  const [extSaving, setExtSaving] = useState(false);
  const [extError, setExtError] = useState(null);
  const [extResult, setExtResult] = useState(null);

  useEffect(() => {
    async function load() {
      setLoading(true);
      setError(null);
      try {
        const [tRes, pRes] = await Promise.all([
          listAdminTenantsApi({ limit: 100 }),
          listAdminPlansApi(),
        ]);
        setTenants(tRes?.items || []);
        setPlans(Array.isArray(pRes) ? pRes : []);
      } catch (err) {
        setError(err.apiError || parseApiError(err));
      } finally {
        setLoading(false);
      }
    }
    load();
  }, []);

  async function handleActivate(e) {
    e.preventDefault();
    setActError(null);
    setActResult(null);

    const payload = {
      tenantId: actForm.tenantId,
      planId: actForm.planId,
      paymentMode: actForm.paymentMode,
      referenceNumber: actForm.referenceNumber.trim(),
      isInterState: Boolean(actForm.isInterState),
      discountMinor: rupeesToPaise(actForm.discountRupees || '0') ?? 0,
    };
    if (actForm.periodDays) payload.periodDays = Number(actForm.periodDays);
    if (actForm.amountRupees) {
      const amt = rupeesToPaise(actForm.amountRupees);
      if (amt === null || amt <= 0) {
        setActError({ code: 'VALIDATION', message: 'Invalid captured amount.' });
        return;
      }
      payload.amountMinor = amt;
    }
    if (actForm.existingInvoiceId.trim()) {
      payload.existingInvoiceId = actForm.existingInvoiceId.trim();
    }
    if (actForm.notes.trim()) payload.notes = actForm.notes.trim();

    setActSaving(true);
    try {
      const res = await manualActivateSubscriptionApi(payload, actIdemKey);
      setActResult(res);
      setActIdemKey(newIdempotencyKey('saas_act'));
      setActForm((prev) => ({ ...prev, referenceNumber: '', existingInvoiceId: '', notes: '' }));
    } catch (err) {
      setActError(err.apiError || parseApiError(err));
    } finally {
      setActSaving(false);
    }
  }

  async function handleExtend(e) {
    e.preventDefault();
    setExtError(null);
    setExtResult(null);
    if (extForm.reason.trim().length < 5) {
      setExtError({ code: 'VALIDATION', message: 'Provide a reason (min 5 characters).' });
      return;
    }
    setExtSaving(true);
    try {
      const res = await extendSubscriptionApi(extForm.tenantId, {
        days: Number(extForm.days),
        targetStatus: extForm.targetStatus,
        reason: extForm.reason.trim(),
      });
      setExtResult(res);
      setExtForm((prev) => ({ ...prev, reason: '' }));
    } catch (err) {
      setExtError(err.apiError || parseApiError(err));
    } finally {
      setExtSaving(false);
    }
  }

  return (
    <div className="space-y-6">
      <PageHeader
        title="SaaS Subscriptions & Manual Activation"
        subtitle="Record verified NEFT/IMPS/UPI bank transfers (idempotent) or extend trial/active/grace windows."
      />

      <ApiErrorBanner error={error} onDismiss={() => setError(null)} />

      <div className="grid gap-6 lg:grid-cols-2">
        {/* Manual Activation */}
        <section className="card-surface p-5 space-y-4">
          <div className="flex items-center gap-2">
            <CreditCard className="h-5 w-5 text-amber-600" />
            <div>
              <h2 className="text-sm font-bold text-slate-900">
                Manual Bank-Transfer Activation
              </h2>
              <p className="text-[11px] text-slate-500">
                Generates a paid SaaS FY invoice & payment, activates plan, and evicts cache.
              </p>
            </div>
          </div>

          <ApiErrorBanner error={actError} onDismiss={() => setActError(null)} />
          {actResult && (
            <div className="rounded-xl border border-emerald-200 bg-emerald-50 p-3 text-xs text-emerald-900">
              <p className="font-bold">
                Activated {actResult.planName} ({actResult.status})
              </p>
              <p>
                SaaS Invoice: <strong>{actResult.subscriptionInvoice?.invoiceNumber}</strong> •
                Paid: <strong>{formatInr(actResult.subscriptionPayment?.amountMinor)}</strong>
              </p>
              <p>Period ends: {formatDate(actResult.currentPeriodEnd)}</p>
            </div>
          )}

          <form onSubmit={handleActivate} className="space-y-3">
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Tenant</label>
              <select
                required
                disabled={loading}
                value={actForm.tenantId}
                onChange={(e) => setActForm((p) => ({ ...p, tenantId: e.target.value }))}
                className="input-field text-xs"
              >
                <option value="">Select tenant...</option>
                {tenants.map((t) => (
                  <option key={t.id} value={t.id}>
                    {t.name} ({t.slug}) — {t.subscription?.status || 'no sub'}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Target Plan</label>
              <select
                required
                disabled={loading}
                value={actForm.planId}
                onChange={(e) => setActForm((p) => ({ ...p, planId: e.target.value }))}
                className="input-field text-xs"
              >
                <option value="">Select plan...</option>
                {plans.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name} ({p.billingInterval}, v{p.planVersion}) — {formatInr(p.priceMinor)} + GST
                  </option>
                ))}
              </select>
            </div>

            <div className="grid gap-3 sm:grid-cols-2">
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-700">Payment Mode</label>
                <select
                  value={actForm.paymentMode}
                  onChange={(e) => setActForm((p) => ({ ...p, paymentMode: e.target.value }))}
                  className="input-field text-xs"
                >
                  <option value="bank_transfer">Bank Transfer</option>
                  <option value="neft">NEFT</option>
                  <option value="imps">IMPS</option>
                  <option value="upi">UPI</option>
                  <option value="card">Card</option>
                  <option value="netbanking">Netbanking</option>
                </select>
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-700">
                  UTR / Reference No
                </label>
                <input
                  required
                  minLength={3}
                  value={actForm.referenceNumber}
                  onChange={(e) => setActForm((p) => ({ ...p, referenceNumber: e.target.value }))}
                  placeholder="NEFT123456789"
                  className="input-field font-mono text-xs"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-700">
                  Override Period Days (optional)
                </label>
                <input
                  type="number"
                  min="1"
                  max="730"
                  value={actForm.periodDays}
                  onChange={(e) => setActForm((p) => ({ ...p, periodDays: e.target.value }))}
                  placeholder="Auto (30/365)"
                  className="input-field text-xs"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-700">
                  Captured Amount ₹ (optional)
                </label>
                <input
                  type="number"
                  step="0.01"
                  min="0.01"
                  value={actForm.amountRupees}
                  onChange={(e) => setActForm((p) => ({ ...p, amountRupees: e.target.value }))}
                  placeholder="Auto (plan + GST)"
                  className="input-field text-xs"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-700">
                  Discount ₹
                </label>
                <input
                  type="number"
                  step="0.01"
                  min="0"
                  value={actForm.discountRupees}
                  onChange={(e) => setActForm((p) => ({ ...p, discountRupees: e.target.value }))}
                  className="input-field text-xs"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-700">
                  Existing SaaS Invoice ID (optional)
                </label>
                <input
                  value={actForm.existingInvoiceId}
                  onChange={(e) => setActForm((p) => ({ ...p, existingInvoiceId: e.target.value }))}
                  placeholder="UUID to settle"
                  className="input-field font-mono text-xs"
                />
              </div>
            </div>

            <label className="flex items-center gap-2 text-xs text-slate-700">
              <input
                type="checkbox"
                checked={actForm.isInterState}
                onChange={(e) => setActForm((p) => ({ ...p, isInterState: e.target.checked }))}
              />
              Inter-state supply (IGST instead of CGST/SGST)
            </label>

            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Notes</label>
              <textarea
                rows={2}
                value={actForm.notes}
                onChange={(e) => setActForm((p) => ({ ...p, notes: e.target.value }))}
                className="input-field text-xs"
              />
            </div>

            <button type="submit" disabled={actSaving} className="btn-primary w-full text-xs">
              {actSaving ? 'Activating...' : 'Verify & Activate Subscription'}
            </button>
          </form>
        </section>

        {/* Extend Trial / Active / Grace Window */}
        <section className="card-surface p-5 space-y-4">
          <div className="flex items-center gap-2">
            <CalendarPlus className="h-5 w-5 text-brand-600" />
            <div>
              <h2 className="text-sm font-bold text-slate-900">
                Extend Trial / Active / Grace Period
              </h2>
              <p className="text-[11px] text-slate-500">
                Extends window without creating a payment record. Fully audit-logged.
              </p>
            </div>
          </div>

          <ApiErrorBanner error={extError} onDismiss={() => setExtError(null)} />
          {extResult && (
            <div className="rounded-xl border border-emerald-200 bg-emerald-50 p-3 text-xs text-emerald-900">
              <p className="font-bold">Subscription Extended ({extResult.status})</p>
              <p>New end date: {formatDateTime(extResult.newEnd)}</p>
            </div>
          )}

          <form onSubmit={handleExtend} className="space-y-3">
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Tenant</label>
              <select
                required
                disabled={loading}
                value={extForm.tenantId}
                onChange={(e) => setExtForm((p) => ({ ...p, tenantId: e.target.value }))}
                className="input-field text-xs"
              >
                <option value="">Select tenant...</option>
                {tenants.map((t) => (
                  <option key={t.id} value={t.id}>
                    {t.name} ({t.slug}) — {t.subscription?.status || 'no sub'}
                  </option>
                ))}
              </select>
            </div>

            <div className="grid gap-3 sm:grid-cols-2">
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-700">Target Status</label>
                <select
                  value={extForm.targetStatus}
                  onChange={(e) => setExtForm((p) => ({ ...p, targetStatus: e.target.value }))}
                  className="input-field text-xs"
                >
                  <option value="trialing">Trialing</option>
                  <option value="active">Active</option>
                  <option value="grace_period">Grace Period (read-only)</option>
                </select>
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-700">Days to Add</label>
                <input
                  type="number"
                  min="1"
                  max="365"
                  required
                  value={extForm.days}
                  onChange={(e) => setExtForm((p) => ({ ...p, days: e.target.value }))}
                  className="input-field text-xs"
                />
              </div>
            </div>

            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">
                Mandatory Audit Reason (min 5 chars)
              </label>
              <textarea
                required
                minLength={5}
                rows={3}
                value={extForm.reason}
                onChange={(e) => setExtForm((p) => ({ ...p, reason: e.target.value }))}
                placeholder="e.g. Pilot onboarding extension approved pending bank clearance"
                className="input-field text-xs"
              />
            </div>

            <button type="submit" disabled={extSaving} className="btn-secondary w-full text-xs">
              {extSaving ? 'Extending...' : 'Apply Window Extension'}
            </button>
          </form>
        </section>
      </div>
    </div>
  );
}

const REQUEST_STATUS_TABS = [
  { key: 'pending', label: 'Pending' },
  { key: 'approved', label: 'Approved' },
  { key: 'rejected', label: 'Rejected' },
  { key: 'all', label: 'All' },
];

export function AdminRequestsPage() {
  const [statusTab, setStatusTab] = useState('pending');
  const [items, setItems] = useState([]);
  const [counts, setCounts] = useState({ pending: 0, approved: 0, rejected: 0, all: 0 });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [notice, setNotice] = useState(null);

  // Approve confirmation modal
  const [approveTarget, setApproveTarget] = useState(null);
  const [approveTrialDays, setApproveTrialDays] = useState('14');
  const [approvePlanOverride, setApprovePlanOverride] = useState('');
  const [approveBusy, setApproveBusy] = useState(false);
  const [approveError, setApproveError] = useState(null);

  // Reject confirmation modal
  const [rejectTarget, setRejectTarget] = useState(null);
  const [rejectReason, setRejectReason] = useState('');
  const [rejectBusy, setRejectBusy] = useState(false);
  const [rejectError, setRejectError] = useState(null);

  const loadRequests = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await listSignupRequestsApi({ status: statusTab, limit: 100, offset: 0 });
      setItems(data?.items || []);
      setCounts(data?.counts || { pending: 0, approved: 0, rejected: 0, all: 0 });
    } catch (err) {
      setError(err.apiError || parseApiError(err));
    } finally {
      setLoading(false);
    }
  }, [statusTab]);

  useEffect(() => {
    loadRequests();
  }, [loadRequests]);

  function openApprove(req) {
    setApproveTarget(req);
    setApproveTrialDays('14');
    setApprovePlanOverride('');
    setApproveError(null);
  }

  async function handleApproveSubmit(e) {
    e.preventDefault();
    if (!approveTarget) return;
    setApproveBusy(true);
    setApproveError(null);
    try {
      const payload = {};
      if (approveTrialDays) payload.trialDays = Number(approveTrialDays);
      if (approvePlanOverride) payload.planCodeOverride = approvePlanOverride;
      const res = await approveSignupRequestApi(approveTarget.id, payload);
      setNotice(
        `Approved "${approveTarget.studioName}". Tenant ${res.tenantId.slice(0, 8)} provisioned — owner can now log in.`
      );
      setApproveTarget(null);
      await loadRequests();
    } catch (err) {
      setApproveError(err.apiError || parseApiError(err));
    } finally {
      setApproveBusy(false);
    }
  }

  function openReject(req) {
    setRejectTarget(req);
    setRejectReason('');
    setRejectError(null);
  }

  async function handleRejectSubmit(e) {
    e.preventDefault();
    if (!rejectTarget) return;
    if (rejectReason.trim().length < 3) {
      setRejectError({ code: 'VALIDATION', message: 'Provide a reason (min 3 characters).' });
      return;
    }
    setRejectBusy(true);
    setRejectError(null);
    try {
      await rejectSignupRequestApi(rejectTarget.id, { reason: rejectReason.trim() });
      setNotice(`Rejected signup request for "${rejectTarget.studioName}".`);
      setRejectTarget(null);
      await loadRequests();
    } catch (err) {
      setRejectError(err.apiError || parseApiError(err));
    } finally {
      setRejectBusy(false);
    }
  }

  return (
    <div className="space-y-5">
      <PageHeader
        title="Studio Signup Requests"
        subtitle="Approve or reject new Studio Owner registrations before their workspace is provisioned."
        action={
          <button
            type="button"
            onClick={loadRequests}
            disabled={loading}
            className="btn-secondary text-xs"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
            Refresh
          </button>
        }
      />

      {notice && (
        <div className="flex items-center justify-between rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-2.5 text-xs font-medium text-emerald-800">
          <span className="flex items-center gap-2">
            <CheckCircle2 className="h-4 w-4" />
            {notice}
          </span>
          <button type="button" onClick={() => setNotice(null)} className="underline">
            Dismiss
          </button>
        </div>
      )}

      <ApiErrorBanner error={error} onDismiss={() => setError(null)} />

      {/* Status Tabs */}
      <div className="card-surface flex flex-wrap gap-2 p-3">
        {REQUEST_STATUS_TABS.map((tab) => (
          <button
            key={tab.key}
            type="button"
            onClick={() => setStatusTab(tab.key)}
            className={`inline-flex items-center gap-2 rounded-lg px-3.5 py-1.5 text-xs font-semibold transition ${
              statusTab === tab.key
                ? 'bg-amber-500 text-slate-950'
                : 'bg-slate-100 text-slate-700 hover:bg-slate-200'
            }`}
          >
            {tab.label}
            <span
              className={`rounded-full px-1.5 py-0.5 text-[10px] font-bold ${
                statusTab === tab.key ? 'bg-slate-950/15 text-slate-950' : 'bg-white text-slate-600'
              }`}
            >
              {counts[tab.key] ?? 0}
            </span>
          </button>
        ))}
      </div>

      {/* Table */}
      <div className="card-surface overflow-hidden">
        <div className="overflow-x-auto">
          <table className="min-w-full divide-y divide-slate-200 text-xs">
            <thead className="bg-slate-50 text-left font-semibold uppercase tracking-wide text-slate-500">
              <tr>
                <th className="px-4 py-3">Studio / Notes</th>
                <th className="px-4 py-3">Owner</th>
                <th className="px-4 py-3">Contact</th>
                <th className="px-4 py-3">City</th>
                <th className="px-4 py-3">Plan</th>
                <th className="px-4 py-3">Requested</th>
                <th className="px-4 py-3">Status</th>
                <th className="px-4 py-3 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 bg-white">
              {loading ? (
                <tr>
                  <td colSpan={8} className="px-4 py-10 text-center text-slate-500">
                    Loading signup requests...
                  </td>
                </tr>
              ) : items.length === 0 ? (
                <tr>
                  <td colSpan={8} className="px-4 py-10 text-center text-slate-500">
                    No {statusTab === 'all' ? '' : statusTab} signup requests found.
                  </td>
                </tr>
              ) : (
                items.map((req) => (
                  <tr key={req.id} className="hover:bg-slate-50">
                    <td className="px-4 py-3">
                      <div className="font-semibold text-slate-900">{req.studioName}</div>
                      {req.notes && (
                        <div className="mt-0.5 max-w-xs truncate text-[11px] text-slate-500" title={req.notes}>
                          {req.notes}
                        </div>
                      )}
                      {req.rejectionReason && (
                        <div className="mt-0.5 text-[11px] text-rose-700">
                          Reason: {req.rejectionReason}
                        </div>
                      )}
                    </td>
                    <td className="px-4 py-3 font-medium text-slate-800">{req.ownerName}</td>
                    <td className="px-4 py-3">
                      <div className="font-mono text-[11px] text-slate-800">{req.email}</div>
                      <div className="text-[11px] text-slate-500">{req.phoneE164 || '—'}</div>
                    </td>
                    <td className="px-4 py-3 text-slate-700">{req.city || '—'}</td>
                    <td className="px-4 py-3 capitalize">
                      <span className="font-semibold text-slate-900">{req.requestedPlanCode}</span>
                      <div className="text-[11px] text-slate-500">{req.billingCycle}</div>
                    </td>
                    <td className="px-4 py-3 text-slate-600">{formatDateTime(req.createdAt)}</td>
                    <td className="px-4 py-3">
                      <StatusBadge
                        status={
                          req.status === 'approved'
                            ? 'active'
                            : req.status === 'rejected'
                            ? 'suspended'
                            : 'past_due'
                        }
                        label={req.status}
                      />
                    </td>
                    <td className="px-4 py-3 text-right">
                      {req.status === 'pending' ? (
                        <div className="inline-flex items-center gap-1.5">
                          <button
                            type="button"
                            onClick={() => openApprove(req)}
                            className="inline-flex items-center gap-1 rounded-md border border-emerald-200 bg-emerald-50 px-2.5 py-1 font-semibold text-emerald-800 hover:bg-emerald-100"
                          >
                            <CheckCircle2 className="h-3.5 w-3.5" />
                            Approve
                          </button>
                          <button
                            type="button"
                            onClick={() => openReject(req)}
                            className="inline-flex items-center gap-1 rounded-md border border-rose-200 bg-white px-2.5 py-1 font-semibold text-rose-700 hover:bg-rose-50"
                          >
                            <XCircle className="h-3.5 w-3.5" />
                            Reject
                          </button>
                        </div>
                      ) : req.createdTenantId ? (
                        <span className="font-mono text-[11px] text-slate-500">
                          Tenant: {req.createdTenantId.slice(0, 8)}
                        </span>
                      ) : (
                        <span className="text-[11px] text-slate-400">
                          {req.reviewedAt ? formatDate(req.reviewedAt) : 'Reviewed'}
                        </span>
                      )}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* Approve Confirmation Modal */}
      <Modal
        open={Boolean(approveTarget)}
        title={approveTarget ? `Approve "${approveTarget.studioName}"` : 'Approve Request'}
        subtitle="Atomically creates tenant, single STUDIO_OWNER login, settings, FY sequences, and trial subscription."
        onClose={() => setApproveTarget(null)}
        maxWidth="max-w-lg"
      >
        {approveTarget && (
          <form onSubmit={handleApproveSubmit} className="space-y-4">
            <ApiErrorBanner error={approveError} onDismiss={() => setApproveError(null)} />
            <div className="rounded-xl border border-slate-200 bg-slate-50 p-3 text-xs">
              <p>
                <strong>Owner:</strong> {approveTarget.ownerName} ({approveTarget.email})
              </p>
              <p className="mt-1">
                <strong>Requested:</strong>{' '}
                <span className="capitalize">
                  {approveTarget.requestedPlanCode} ({approveTarget.billingCycle})
                </span>
              </p>
            </div>
            <div className="grid gap-3 sm:grid-cols-2">
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-700">
                  Trial Days (1–90)
                </label>
                <input
                  type="number"
                  min="1"
                  max="90"
                  required
                  value={approveTrialDays}
                  onChange={(e) => setApproveTrialDays(e.target.value)}
                  className="input-field text-xs"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-700">
                  Plan Override (optional)
                </label>
                <select
                  value={approvePlanOverride}
                  onChange={(e) => setApprovePlanOverride(e.target.value)}
                  className="input-field text-xs"
                >
                  <option value="">Use requested ({approveTarget.requestedPlanCode})</option>
                  <option value="basic">basic</option>
                  <option value="advanced">advanced</option>
                  <option value="premium">premium</option>
                </select>
              </div>
            </div>
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setApproveTarget(null)}
                className="btn-secondary"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={approveBusy}
                className="rounded-lg bg-emerald-600 px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-700 disabled:opacity-50"
              >
                {approveBusy ? 'Provisioning...' : 'Confirm Approval'}
              </button>
            </div>
          </form>
        )}
      </Modal>

      {/* Reject Confirmation Modal */}
      <Modal
        open={Boolean(rejectTarget)}
        title={rejectTarget ? `Reject "${rejectTarget.studioName}"` : 'Reject Request'}
        subtitle="Login will remain blocked with a safe rejection notice."
        onClose={() => setRejectTarget(null)}
        maxWidth="max-w-lg"
      >
        <form onSubmit={handleRejectSubmit} className="space-y-4">
          <ApiErrorBanner error={rejectError} onDismiss={() => setRejectError(null)} />
          <div>
            <label className="mb-1 block text-xs font-medium text-slate-700">
              Mandatory Rejection Reason
            </label>
            <textarea
              required
              minLength={3}
              rows={3}
              value={rejectReason}
              onChange={(e) => setRejectReason(e.target.value)}
              placeholder="e.g. Unable to verify studio business details."
              className="input-field text-xs"
            />
          </div>
          <div className="flex justify-end gap-2">
            <button type="button" onClick={() => setRejectTarget(null)} className="btn-secondary">
              Cancel
            </button>
            <button
              type="submit"
              disabled={rejectBusy}
              className="rounded-lg bg-rose-600 px-4 py-2 text-sm font-semibold text-white hover:bg-rose-700 disabled:opacity-50"
            >
              {rejectBusy ? 'Rejecting...' : 'Confirm Rejection'}
            </button>
          </div>
        </form>
      </Modal>
    </div>
  );
}
