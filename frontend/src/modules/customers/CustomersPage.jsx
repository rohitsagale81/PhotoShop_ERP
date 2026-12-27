import React, { useCallback, useEffect, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import {
  Archive,
  AlertTriangle,
  Eye,
  Pencil,
  Plus,
  RotateCcw,
  Search,
} from 'lucide-react';
import { parseApiError } from '../../api/client.js';
import { ApiErrorBanner, PageHeader, StatusBadge } from '../../components/Feedback.jsx';
import { Modal, QuotaPill } from '../../components/Modal.jsx';
import { useSubscription } from '../../hooks/useSubscription.js';
import { formatDate, formatDateTime, formatInr } from '../../utils/format.js';
import {
  archiveCustomerApi,
  createCustomerApi,
  getCustomerSummaryApi,
  listCustomersApi,
  restoreCustomerApi,
  updateCustomerApi,
} from './api.js';

const EMPTY_FORM = {
  fullName: '',
  phoneE164: '',
  altPhoneE164: '',
  email: '',
  addressLine1: '',
  city: '',
  stateName: '',
  stateCode: '',
  postalCode: '',
  gstin: '',
  sourceNote: '',
  notes: '',
};

export function CustomersPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const { getQuota, isGraceReadOnly, isInactive, isSuspended, refreshSubscription } =
    useSubscription();
  const mutationsBlocked = isGraceReadOnly || isInactive || isSuspended;
  const blockedHint = isGraceReadOnly
    ? 'Disabled during read-only grace period'
    : 'Subscription inactive';

  const [customers, setCustomers] = useState([]);
  const [search, setSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState('active');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [duplicateNotice, setDuplicateNotice] = useState(null);

  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState(null);
  const [form, setForm] = useState(EMPTY_FORM);
  const [saving, setSaving] = useState(false);
  const [formError, setFormError] = useState(null);

  const [summaryOpen, setSummaryOpen] = useState(false);
  const [summaryData, setSummaryData] = useState(null);
  const [summaryLoading, setSummaryLoading] = useState(false);

  const loadCustomers = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await listCustomersApi({
        q: search.trim() || undefined,
        status: statusFilter,
        limit: 50,
      });
      setCustomers(data.items || []);
    } catch (err) {
      setError(err.apiError || parseApiError(err));
    } finally {
      setLoading(false);
    }
  }, [search, statusFilter]);

  useEffect(() => {
    loadCustomers();
  }, [loadCustomers]);

  const openCreateModal = useCallback(() => {
    setEditing(null);
    setForm(EMPTY_FORM);
    setFormError(null);
    setModalOpen(true);
  }, []);

  useEffect(() => {
    if (searchParams.get('new') === '1' && !mutationsBlocked) {
      openCreateModal();
      setSearchParams({}, { replace: true });
    }
  }, [searchParams, setSearchParams, openCreateModal, mutationsBlocked]);

  function openEditModal(c) {
    setEditing(c);
    setForm({
      fullName: c.fullName || '',
      phoneE164: c.phoneE164 || '',
      altPhoneE164: c.altPhoneE164 || '',
      email: c.email || '',
      addressLine1: c.addressLine1 || '',
      city: c.city || '',
      stateName: c.stateName || '',
      stateCode: c.stateCode || '',
      postalCode: c.postalCode || '',
      gstin: c.gstin || '',
      sourceNote: c.sourceNote || '',
      notes: c.notes || '',
    });
    setFormError(null);
    setModalOpen(true);
  }

  function updateField(key) {
    return (e) => setForm((prev) => ({ ...prev, [key]: e.target.value }));
  }

  function buildPayload(isEdit) {
    const payload = { fullName: form.fullName.trim() };
    const optionalKeys = [
      'phoneE164',
      'altPhoneE164',
      'email',
      'addressLine1',
      'city',
      'stateName',
      'stateCode',
      'postalCode',
      'gstin',
      'sourceNote',
      'notes',
    ];
    for (const k of optionalKeys) {
      const val = (form[k] || '').trim();
      if (val) payload[k] = val;
    }
    if (isEdit) payload.expectedVersion = editing.version;
    return payload;
  }

  async function handleSave(e) {
    e.preventDefault();
    setFormError(null);
    setSaving(true);
    try {
      if (editing) {
        await updateCustomerApi(editing.id, buildPayload(true));
      } else {
        const created = await createCustomerApi(buildPayload(false));
        if (created.duplicateWarning?.exists) {
          setDuplicateNotice(created.duplicateWarning);
        } else {
          setDuplicateNotice(null);
        }
        await refreshSubscription();
      }
      setModalOpen(false);
      await loadCustomers();
    } catch (err) {
      setFormError(err.apiError || parseApiError(err));
    } finally {
      setSaving(false);
    }
  }

  async function handleArchive(c) {
    if (!window.confirm(`Archive customer "${c.fullName}"?`)) return;
    setError(null);
    try {
      await archiveCustomerApi(c.id);
      await Promise.all([loadCustomers(), refreshSubscription()]);
    } catch (err) {
      setError(err.apiError || parseApiError(err));
    }
  }

  async function handleRestore(c) {
    setError(null);
    try {
      await restoreCustomerApi(c.id);
      await Promise.all([loadCustomers(), refreshSubscription()]);
    } catch (err) {
      setError(err.apiError || parseApiError(err));
    }
  }

  async function openSummary(c) {
    setSummaryOpen(true);
    setSummaryLoading(true);
    setSummaryData(null);
    try {
      const data = await getCustomerSummaryApi(c.id);
      setSummaryData(data);
    } catch (err) {
      setError(err.apiError || parseApiError(err));
      setSummaryOpen(false);
    } finally {
      setSummaryLoading(false);
    }
  }

  return (
    <div>
      <PageHeader
        title="Customers"
        subtitle="Manage studio contacts, GST details, and linked booking/order/payment history."
        badge={<QuotaPill label="Quota" quota={getQuota('customers_total')} />}
        action={
          <button
            type="button"
            disabled={mutationsBlocked}
            title={mutationsBlocked ? blockedHint : 'Add new customer'}
            onClick={openCreateModal}
            className="btn-primary"
          >
            <Plus className="h-4 w-4" />
            Add Customer
          </button>
        }
      />

      {duplicateNotice?.exists && (
        <div className="mb-4 flex items-start justify-between gap-3 rounded-xl border border-amber-300 bg-amber-50 px-4 py-3 text-xs text-amber-900">
          <div className="flex items-start gap-2">
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
            <div>
              <p className="font-semibold">Duplicate contact warning (non-blocking)</p>
              <p className="mt-0.5">
                Saved successfully, but similar phone/email already exists:{' '}
                {duplicateNotice.matches.map((m) => m.fullName).join(', ')}.
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={() => setDuplicateNotice(null)}
            className="font-semibold underline"
          >
            Dismiss
          </button>
        </div>
      )}

      {error && (
        <div className="mb-4">
          <ApiErrorBanner error={error} onDismiss={() => setError(null)} />
        </div>
      )}

      {/* Search & Status Filter */}
      <div className="card-surface mb-4 flex flex-col gap-3 p-4 sm:flex-row sm:items-center sm:justify-between">
        <div className="relative flex-1 sm:max-w-sm">
          <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search name, phone, or email..."
            className="input-field pl-9"
          />
        </div>
        <div className="flex items-center gap-1.5 rounded-lg bg-slate-100 p-1">
          {['active', 'archived', 'all'].map((st) => (
            <button
              key={st}
              type="button"
              onClick={() => setStatusFilter(st)}
              className={`rounded-md px-3 py-1 text-xs font-semibold capitalize transition ${
                statusFilter === st
                  ? 'bg-white text-slate-900 shadow-sm'
                  : 'text-slate-600 hover:text-slate-900'
              }`}
            >
              {st}
            </button>
          ))}
        </div>
      </div>

      {/* Table */}
      <div className="card-surface overflow-hidden">
        <div className="overflow-x-auto">
          <table className="min-w-full divide-y divide-slate-200 text-sm">
            <thead className="bg-slate-50 text-left text-xs font-semibold uppercase tracking-wide text-slate-500">
              <tr>
                <th className="px-5 py-3">Customer</th>
                <th className="px-5 py-3">Phone</th>
                <th className="px-5 py-3">Email</th>
                <th className="px-5 py-3">City / State</th>
                <th className="px-5 py-3">Status</th>
                <th className="px-5 py-3 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 bg-white">
              {loading ? (
                <tr>
                  <td colSpan={6} className="px-5 py-8 text-center text-xs text-slate-500">
                    Loading customers...
                  </td>
                </tr>
              ) : customers.length === 0 ? (
                <tr>
                  <td colSpan={6} className="px-5 py-8 text-center text-xs text-slate-500">
                    No customers match your filter.
                  </td>
                </tr>
              ) : (
                customers.map((c) => (
                  <tr key={c.id} className="hover:bg-slate-50">
                    <td className="px-5 py-3">
                      <div className="font-semibold text-slate-900">{c.fullName}</div>
                      {c.gstin && (
                        <div className="font-mono text-[11px] text-slate-500">GSTIN: {c.gstin}</div>
                      )}
                    </td>
                    <td className="whitespace-nowrap px-5 py-3 text-xs text-slate-700">
                      {c.phoneE164 || '—'}
                    </td>
                    <td className="px-5 py-3 text-xs text-slate-600">{c.email || '—'}</td>
                    <td className="px-5 py-3 text-xs text-slate-600">
                      {[c.city, c.stateCode].filter(Boolean).join(', ') || '—'}
                    </td>
                    <td className="px-5 py-3">
                      <StatusBadge status={c.isArchived ? 'cancelled' : 'active'} label={c.isArchived ? 'Archived' : 'Active'} />
                    </td>
                    <td className="whitespace-nowrap px-5 py-3 text-right">
                      <div className="inline-flex items-center gap-1">
                        <button
                          type="button"
                          onClick={() => openSummary(c)}
                          title="Customer summary"
                          className="rounded-md p-1.5 text-slate-600 hover:bg-slate-100"
                        >
                          <Eye className="h-4 w-4" />
                        </button>
                        <button
                          type="button"
                          disabled={mutationsBlocked}
                          title={mutationsBlocked ? blockedHint : 'Edit customer'}
                          onClick={() => openEditModal(c)}
                          className="rounded-md p-1.5 text-slate-600 hover:bg-slate-100 disabled:opacity-40"
                        >
                          <Pencil className="h-4 w-4" />
                        </button>
                        {c.isArchived ? (
                          <button
                            type="button"
                            disabled={mutationsBlocked}
                            title={mutationsBlocked ? blockedHint : 'Restore customer'}
                            onClick={() => handleRestore(c)}
                            className="rounded-md p-1.5 text-emerald-600 hover:bg-emerald-50 disabled:opacity-40"
                          >
                            <RotateCcw className="h-4 w-4" />
                          </button>
                        ) : (
                          <button
                            type="button"
                            disabled={mutationsBlocked}
                            title={mutationsBlocked ? blockedHint : 'Archive customer'}
                            onClick={() => handleArchive(c)}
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
        title={editing ? `Edit Customer (v${editing.version})` : 'Add Customer'}
        subtitle="Contacts have no portal login in MVP."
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
                  await loadCustomers();
                }}
              >
                Reload Latest Record
              </button>
            )}
          </div>
        )}
        <form onSubmit={handleSave} className="grid gap-3 sm:grid-cols-2">
          <div className="sm:col-span-2">
            <label className="mb-1 block text-xs font-semibold text-slate-700">Full Name *</label>
            <input
              required
              minLength={2}
              value={form.fullName}
              onChange={updateField('fullName')}
              className="input-field"
              placeholder="Aarav Mehta"
            />
          </div>
          <div>
            <label className="mb-1 block text-xs font-semibold text-slate-700">
              Mobile (E.164)
            </label>
            <input
              value={form.phoneE164}
              onChange={updateField('phoneE164')}
              className="input-field"
              placeholder="+919820001111"
            />
          </div>
          <div>
            <label className="mb-1 block text-xs font-semibold text-slate-700">Email</label>
            <input
              type="email"
              value={form.email}
              onChange={updateField('email')}
              className="input-field"
              placeholder="client@example.in"
            />
          </div>
          <div className="sm:col-span-2">
            <label className="mb-1 block text-xs font-semibold text-slate-700">Address</label>
            <input
              value={form.addressLine1}
              onChange={updateField('addressLine1')}
              className="input-field"
            />
          </div>
          <div>
            <label className="mb-1 block text-xs font-semibold text-slate-700">City</label>
            <input value={form.city} onChange={updateField('city')} className="input-field" />
          </div>
          <div>
            <label className="mb-1 block text-xs font-semibold text-slate-700">
              State Code (2-digit GST)
            </label>
            <input
              value={form.stateCode}
              onChange={updateField('stateCode')}
              className="input-field"
              placeholder="27"
            />
          </div>
          <div>
            <label className="mb-1 block text-xs font-semibold text-slate-700">GSTIN</label>
            <input
              value={form.gstin}
              onChange={updateField('gstin')}
              className="input-field font-mono uppercase"
              placeholder="27AAPFU0939F1ZV"
            />
          </div>
          <div>
            <label className="mb-1 block text-xs font-semibold text-slate-700">Source Note</label>
            <input
              value={form.sourceNote}
              onChange={updateField('sourceNote')}
              className="input-field"
              placeholder="Walk-in / Referral"
            />
          </div>
          <div className="sm:col-span-2">
            <label className="mb-1 block text-xs font-semibold text-slate-700">Notes</label>
            <textarea
              rows={2}
              value={form.notes}
              onChange={updateField('notes')}
              className="input-field"
            />
          </div>
          <div className="flex justify-end gap-2 pt-2 sm:col-span-2">
            <button type="button" onClick={() => setModalOpen(false)} className="btn-secondary">
              Cancel
            </button>
            <button type="submit" disabled={saving || mutationsBlocked} className="btn-primary">
              {saving ? 'Saving...' : editing ? 'Save Changes' : 'Create Customer'}
            </button>
          </div>
        </form>
      </Modal>

      {/* Customer Summary Drawer / Modal */}
      <Modal
        open={summaryOpen}
        onClose={() => setSummaryOpen(false)}
        title={summaryData?.customer?.fullName || 'Customer Summary'}
        subtitle="Linked bookings, orders, invoices, and net payment totals."
        maxWidth="max-w-3xl"
      >
        {summaryLoading ? (
          <p className="py-8 text-center text-sm text-slate-500">Loading ledger summary...</p>
        ) : !summaryData ? null : (
          <div className="space-y-5">
            <div className="grid gap-3 sm:grid-cols-4">
              <div className="rounded-lg border border-slate-200 p-3">
                <p className="text-[11px] font-semibold uppercase text-slate-500">Bookings</p>
                <p className="mt-1 text-lg font-bold">{summaryData.bookings.count}</p>
                <p className="text-[11px] text-slate-500">
                  Est. {formatInr(summaryData.bookings.estimatedTotalMinor)}
                </p>
              </div>
              <div className="rounded-lg border border-slate-200 p-3">
                <p className="text-[11px] font-semibold uppercase text-slate-500">Orders</p>
                <p className="mt-1 text-lg font-bold">{summaryData.orders.count}</p>
              </div>
              <div className="rounded-lg border border-slate-200 p-3">
                <p className="text-[11px] font-semibold uppercase text-slate-500">Total Billed</p>
                <p className="mt-1 text-lg font-bold">
                  {formatInr(summaryData.invoices.totalBilledMinor)}
                </p>
                <p className="text-[11px] text-amber-700">
                  Due {formatInr(summaryData.invoices.balanceDueMinor)}
                </p>
              </div>
              <div className="rounded-lg border border-slate-200 p-3">
                <p className="text-[11px] font-semibold uppercase text-slate-500">Net Paid</p>
                <p className="mt-1 text-lg font-bold text-emerald-700">
                  {formatInr(summaryData.payments.netReceivedMinor)}
                </p>
                <p className="text-[11px] text-slate-500">
                  Ref. {formatInr(summaryData.payments.refundedOrReversedMinor)}
                </p>
              </div>
            </div>

            <div className="grid gap-4 sm:grid-cols-2">
              <div>
                <h3 className="mb-2 text-xs font-bold uppercase text-slate-600">Recent Bookings</h3>
                {summaryData.bookings.recent.length === 0 ? (
                  <p className="text-xs text-slate-400">No bookings yet.</p>
                ) : (
                  <ul className="space-y-1.5 text-xs">
                    {summaryData.bookings.recent.map((b) => (
                      <li
                        key={b.id}
                        className="flex items-center justify-between rounded-md border border-slate-100 bg-slate-50 px-3 py-2"
                      >
                        <div>
                          <p className="font-semibold text-slate-800">{b.title}</p>
                          <p className="text-[11px] text-slate-500">
                            {b.bookingNumber} • {formatDateTime(b.eventStartAt)}
                          </p>
                        </div>
                        <StatusBadge status={b.status} />
                      </li>
                    ))}
                  </ul>
                )}
              </div>
              <div>
                <h3 className="mb-2 text-xs font-bold uppercase text-slate-600">Recent Orders</h3>
                {summaryData.orders.recent.length === 0 ? (
                  <p className="text-xs text-slate-400">No orders yet.</p>
                ) : (
                  <ul className="space-y-1.5 text-xs">
                    {summaryData.orders.recent.map((o) => (
                      <li
                        key={o.id}
                        className="flex items-center justify-between rounded-md border border-slate-100 bg-slate-50 px-3 py-2"
                      >
                        <div>
                          <p className="font-mono font-semibold text-slate-800">{o.orderNumber}</p>
                          <p className="text-[11px] text-slate-500">
                            Ordered {formatDate(o.orderDate)}
                          </p>
                        </div>
                        <StatusBadge status={o.status} />
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            </div>
          </div>
        )}
      </Modal>
    </div>
  );
}
