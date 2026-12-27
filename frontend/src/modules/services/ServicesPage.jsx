import React, { useCallback, useEffect, useState } from 'react';
import { Archive, Pencil, Plus, RotateCcw, Search, ToggleLeft, ToggleRight } from 'lucide-react';
import { parseApiError } from '../../api/client.js';
import { ApiErrorBanner, PageHeader, StatusBadge } from '../../components/Feedback.jsx';
import { Modal, QuotaPill } from '../../components/Modal.jsx';
import { useSubscription } from '../../hooks/useSubscription.js';
import { formatInr, paiseToRupeeInput, rupeesToPaise } from '../../utils/format.js';
import {
  archiveServiceApi,
  createServiceApi,
  listServicesApi,
  restoreServiceApi,
  toggleServiceActiveApi,
  updateServiceApi,
} from './api.js';

const EMPTY_FORM = {
  itemType: 'service',
  name: '',
  code: '',
  category: '',
  description: '',
  priceRupees: '',
  unitLabel: 'unit',
  hsnSacCode: '',
  taxRatePercent: '18',
  defaultDurationMin: '',
  isActive: true,
};

export function ServicesPage() {
  const { getQuota, isGraceReadOnly, isInactive, isSuspended, refreshSubscription } =
    useSubscription();
  const mutationsBlocked = isGraceReadOnly || isInactive || isSuspended;
  const blockedHint = isGraceReadOnly
    ? 'Disabled during read-only grace period'
    : 'Subscription inactive';

  const [services, setServices] = useState([]);
  const [search, setSearch] = useState('');
  const [typeFilter, setTypeFilter] = useState('');
  const [categoryFilter, setCategoryFilter] = useState('');
  const [activeFilter, setActiveFilter] = useState('all');
  const [archiveFilter, setArchiveFilter] = useState('active');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState(null);
  const [form, setForm] = useState(EMPTY_FORM);
  const [saving, setSaving] = useState(false);
  const [formError, setFormError] = useState(null);

  const loadServices = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const params = { status: archiveFilter, limit: 100 };
      if (search.trim()) params.q = search.trim();
      if (typeFilter) params.itemType = typeFilter;
      if (categoryFilter.trim()) params.category = categoryFilter.trim();
      if (activeFilter === 'active') params.isActive = true;
      if (activeFilter === 'inactive') params.isActive = false;
      const data = await listServicesApi(params);
      setServices(data.items || []);
    } catch (err) {
      setError(err.apiError || parseApiError(err));
    } finally {
      setLoading(false);
    }
  }, [search, typeFilter, categoryFilter, activeFilter, archiveFilter]);

  useEffect(() => {
    loadServices();
  }, [loadServices]);

  function openCreate() {
    setEditing(null);
    setForm(EMPTY_FORM);
    setFormError(null);
    setModalOpen(true);
  }

  function openEdit(s) {
    setEditing(s);
    setForm({
      itemType: s.itemType,
      name: s.name,
      code: s.code || '',
      category: s.category || '',
      description: s.description || '',
      priceRupees: paiseToRupeeInput(s.defaultPriceMinor),
      unitLabel: s.unitLabel || 'unit',
      hsnSacCode: s.hsnSacCode || '',
      taxRatePercent: String((s.taxRateBps || 0) / 100),
      defaultDurationMin: s.defaultDurationMin ? String(s.defaultDurationMin) : '',
      isActive: Boolean(s.isActive),
    });
    setFormError(null);
    setModalOpen(true);
  }

  function updateField(key) {
    return (e) => setForm((prev) => ({ ...prev, [key]: e.target.value }));
  }

  async function handleSave(e) {
    e.preventDefault();
    setFormError(null);
    const pricePaise = rupeesToPaise(form.priceRupees);
    if (pricePaise === null) {
      setFormError({ code: 'VALIDATION_ERROR', message: 'Enter a valid INR price (e.g., 1500.00).' });
      return;
    }
    const taxBps = Math.round(Number(form.taxRatePercent || 0) * 100);
    const payload = {
      itemType: form.itemType,
      name: form.name.trim(),
      defaultPriceMinor: pricePaise,
      unitLabel: form.unitLabel.trim() || 'unit',
      taxRateBps: Math.min(10000, Math.max(0, taxBps)),
      isActive: Boolean(form.isActive),
    };
    if (form.code.trim()) payload.code = form.code.trim();
    if (form.category.trim()) payload.category = form.category.trim();
    if (form.description.trim()) payload.description = form.description.trim();
    if (form.hsnSacCode.trim()) payload.hsnSacCode = form.hsnSacCode.trim();
    if (form.defaultDurationMin.trim()) payload.defaultDurationMin = Number(form.defaultDurationMin);

    setSaving(true);
    try {
      if (editing) {
        await updateServiceApi(editing.id, { ...payload, expectedVersion: editing.version });
      } else {
        await createServiceApi(payload);
        await refreshSubscription();
      }
      setModalOpen(false);
      await loadServices();
    } catch (err) {
      setFormError(err.apiError || parseApiError(err));
    } finally {
      setSaving(false);
    }
  }

  async function handleToggle(svc) {
    setError(null);
    try {
      await toggleServiceActiveApi(svc.id, svc.version, !svc.isActive);
      await loadServices();
    } catch (err) {
      setError(err.apiError || parseApiError(err));
    }
  }

  async function handleArchive(svc) {
    if (!window.confirm(`Archive "${svc.name}"?`)) return;
    setError(null);
    try {
      await archiveServiceApi(svc.id);
      await Promise.all([loadServices(), refreshSubscription()]);
    } catch (err) {
      setError(err.apiError || parseApiError(err));
    }
  }

  async function handleRestore(svc) {
    setError(null);
    try {
      await restoreServiceApi(svc.id);
      await Promise.all([loadServices(), refreshSubscription()]);
    } catch (err) {
      setError(err.apiError || parseApiError(err));
    }
  }

  return (
    <div>
      <PageHeader
        title="Services & Packages"
        subtitle="Manage photography services, shoot packages, print products, and GST HSN/SAC rates."
        badge={<QuotaPill label="Catalog" quota={getQuota('catalog_total')} />}
        action={
          <button
            type="button"
            disabled={mutationsBlocked}
            title={mutationsBlocked ? blockedHint : 'Add service'}
            onClick={openCreate}
            className="btn-primary"
          >
            <Plus className="h-4 w-4" />
            Add Service
          </button>
        }
      />

      {error && (
        <div className="mb-4">
          <ApiErrorBanner error={error} onDismiss={() => setError(null)} />
        </div>
      )}

      {/* Filters */}
      <div className="card-surface mb-4 grid gap-3 p-4 sm:grid-cols-5">
        <div className="relative sm:col-span-2">
          <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search name or code..."
            className="input-field pl-9"
          />
        </div>
        <select
          value={typeFilter}
          onChange={(e) => setTypeFilter(e.target.value)}
          className="input-field"
        >
          <option value="">All Types</option>
          <option value="service">Service</option>
          <option value="package">Package</option>
          <option value="product">Product</option>
        </select>
        <input
          value={categoryFilter}
          onChange={(e) => setCategoryFilter(e.target.value)}
          placeholder="Category (e.g. Wedding)"
          className="input-field"
        />
        <select
          value={`${archiveFilter}:${activeFilter}`}
          onChange={(e) => {
            const [ar, ac] = e.target.value.split(':');
            setArchiveFilter(ar);
            setActiveFilter(ac);
          }}
          className="input-field"
        >
          <option value="active:all">Active (Non-Archived)</option>
          <option value="active:active">Enabled Only</option>
          <option value="active:inactive">Disabled Only</option>
          <option value="archived:all">Archived</option>
          <option value="all:all">All Records</option>
        </select>
      </div>

      {/* Table */}
      <div className="card-surface overflow-hidden">
        <div className="overflow-x-auto">
          <table className="min-w-full divide-y divide-slate-200 text-sm">
            <thead className="bg-slate-50 text-left text-xs font-semibold uppercase tracking-wide text-slate-500">
              <tr>
                <th className="px-5 py-3">Name</th>
                <th className="px-5 py-3">Type</th>
                <th className="px-5 py-3">Category</th>
                <th className="px-5 py-3">HSN/SAC</th>
                <th className="px-5 py-3 text-right">Price (₹)</th>
                <th className="px-5 py-3 text-right">GST %</th>
                <th className="px-5 py-3">Status</th>
                <th className="px-5 py-3 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 bg-white">
              {loading ? (
                <tr>
                  <td colSpan={8} className="px-5 py-8 text-center text-xs text-slate-500">
                    Loading catalog...
                  </td>
                </tr>
              ) : services.length === 0 ? (
                <tr>
                  <td colSpan={8} className="px-5 py-8 text-center text-xs text-slate-500">
                    No catalog items found.
                  </td>
                </tr>
              ) : (
                services.map((s) => (
                  <tr key={s.id} className="hover:bg-slate-50">
                    <td className="px-5 py-3">
                      <div className="font-semibold text-slate-900">{s.name}</div>
                      {s.code && <div className="font-mono text-[11px] text-slate-500">{s.code}</div>}
                    </td>
                    <td className="px-5 py-3 text-xs capitalize text-slate-600">{s.itemType}</td>
                    <td className="px-5 py-3 text-xs text-slate-600">{s.category || '—'}</td>
                    <td className="px-5 py-3 font-mono text-xs text-slate-600">
                      {s.hsnSacCode || '—'}
                    </td>
                    <td className="whitespace-nowrap px-5 py-3 text-right font-semibold text-slate-900">
                      {formatInr(s.defaultPriceMinor)}
                    </td>
                    <td className="px-5 py-3 text-right text-xs text-slate-600">
                      {(s.taxRateBps / 100).toFixed(2)}%
                    </td>
                    <td className="px-5 py-3">
                      <StatusBadge
                        status={s.isArchived ? 'cancelled' : s.isActive ? 'active' : 'past_due'}
                        label={s.isArchived ? 'Archived' : s.isActive ? 'Active' : 'Inactive'}
                      />
                    </td>
                    <td className="whitespace-nowrap px-5 py-3 text-right">
                      <div className="inline-flex items-center gap-1">
                        {!s.isArchived && (
                          <button
                            type="button"
                            disabled={mutationsBlocked}
                            onClick={() => handleToggle(s)}
                            title={mutationsBlocked ? blockedHint : 'Toggle active status'}
                            className="rounded-md p-1.5 text-slate-600 hover:bg-slate-100 disabled:opacity-40"
                          >
                            {s.isActive ? (
                              <ToggleRight className="h-4 w-4 text-emerald-600" />
                            ) : (
                              <ToggleLeft className="h-4 w-4 text-slate-400" />
                            )}
                          </button>
                        )}
                        <button
                          type="button"
                          disabled={mutationsBlocked}
                          onClick={() => openEdit(s)}
                          title={mutationsBlocked ? blockedHint : 'Edit service'}
                          className="rounded-md p-1.5 text-slate-600 hover:bg-slate-100 disabled:opacity-40"
                        >
                          <Pencil className="h-4 w-4" />
                        </button>
                        {s.isArchived ? (
                          <button
                            type="button"
                            disabled={mutationsBlocked}
                            onClick={() => handleRestore(s)}
                            title={mutationsBlocked ? blockedHint : 'Restore'}
                            className="rounded-md p-1.5 text-emerald-600 hover:bg-emerald-50 disabled:opacity-40"
                          >
                            <RotateCcw className="h-4 w-4" />
                          </button>
                        ) : (
                          <button
                            type="button"
                            disabled={mutationsBlocked}
                            onClick={() => handleArchive(s)}
                            title={mutationsBlocked ? blockedHint : 'Archive'}
                            className="rounded-md p-1.5 text-rose-600 hover:bg-rose-50 disabled:opacity-40"
                          >
                            <Archive className="h-4 w-4" />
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

      {/* Create / Edit Modal */}
      <Modal
        open={modalOpen}
        onClose={() => setModalOpen(false)}
        title={editing ? `Edit Service (v${editing.version})` : 'Add Service / Package'}
        subtitle="Enter INR prices; converted safely to exact integer paise."
      >
        {formError && (
          <div className="mb-4 space-y-2">
            <ApiErrorBanner error={formError} onDismiss={() => setFormError(null)} />
            {formError.code === 'STALE_VERSION' && (
              <button
                type="button"
                className="btn-secondary text-xs"
                onClick={async () => {
                  setModalOpen(false);
                  await loadServices();
                }}
              >
                Reload Latest Catalog
              </button>
            )}
          </div>
        )}
        <form onSubmit={handleSave} className="grid gap-3 sm:grid-cols-2">
          <div>
            <label className="mb-1 block text-xs font-semibold text-slate-700">Item Type *</label>
            <select value={form.itemType} onChange={updateField('itemType')} className="input-field">
              <option value="service">Service</option>
              <option value="package">Package</option>
              <option value="product">Product</option>
            </select>
          </div>
          <div>
            <label className="mb-1 block text-xs font-semibold text-slate-700">Category</label>
            <input
              value={form.category}
              onChange={updateField('category')}
              className="input-field"
              placeholder="Wedding, Passport, Frames"
            />
          </div>
          <div className="sm:col-span-2">
            <label className="mb-1 block text-xs font-semibold text-slate-700">Name *</label>
            <input
              required
              minLength={2}
              value={form.name}
              onChange={updateField('name')}
              className="input-field"
              placeholder="Full Day Wedding Photography"
            />
          </div>
          <div>
            <label className="mb-1 block text-xs font-semibold text-slate-700">
              Default Price (₹ INR) *
            </label>
            <input
              required
              type="number"
              step="0.01"
              min="0"
              value={form.priceRupees}
              onChange={updateField('priceRupees')}
              className="input-field"
              placeholder="15000.00"
            />
          </div>
          <div>
            <label className="mb-1 block text-xs font-semibold text-slate-700">GST Rate (%)</label>
            <input
              type="number"
              step="0.01"
              min="0"
              max="100"
              value={form.taxRatePercent}
              onChange={updateField('taxRatePercent')}
              className="input-field"
            />
          </div>
          <div>
            <label className="mb-1 block text-xs font-semibold text-slate-700">HSN / SAC Code</label>
            <input
              value={form.hsnSacCode}
              onChange={updateField('hsnSacCode')}
              className="input-field font-mono"
              placeholder="998386"
            />
          </div>
          <div>
            <label className="mb-1 block text-xs font-semibold text-slate-700">Unit Label</label>
            <input
              value={form.unitLabel}
              onChange={updateField('unitLabel')}
              className="input-field"
              placeholder="unit / hour / sheet"
            />
          </div>
          <div>
            <label className="mb-1 block text-xs font-semibold text-slate-700">Code</label>
            <input
              value={form.code}
              onChange={updateField('code')}
              className="input-field font-mono"
              placeholder="WED-01"
            />
          </div>
          <div>
            <label className="mb-1 block text-xs font-semibold text-slate-700">
              Duration (minutes)
            </label>
            <input
              type="number"
              min="1"
              value={form.defaultDurationMin}
              onChange={updateField('defaultDurationMin')}
              className="input-field"
              placeholder="480"
            />
          </div>
          <div className="sm:col-span-2">
            <label className="inline-flex items-center gap-2 text-xs font-medium text-slate-700">
              <input
                type="checkbox"
                checked={form.isActive}
                onChange={(e) => setForm((p) => ({ ...p, isActive: e.target.checked }))}
              />
              Active in catalog for bookings, orders &amp; invoices
            </label>
          </div>
          <div className="flex justify-end gap-2 pt-2 sm:col-span-2">
            <button type="button" onClick={() => setModalOpen(false)} className="btn-secondary">
              Cancel
            </button>
            <button type="submit" disabled={saving || mutationsBlocked} className="btn-primary">
              {saving ? 'Saving...' : editing ? 'Save Changes' : 'Create Service'}
            </button>
          </div>
        </form>
      </Modal>
    </div>
  );
}
