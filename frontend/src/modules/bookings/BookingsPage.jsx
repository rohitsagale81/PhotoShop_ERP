import React, { useCallback, useEffect, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import {
  AlertTriangle,
  Ban,
  CalendarClock,
  CheckCircle2,
  Pencil,
  Plus,
  Search,
} from 'lucide-react';
import { parseApiError } from '../../api/client.js';
import { ApiErrorBanner, PageHeader, StatusBadge } from '../../components/Feedback.jsx';
import {
  LineItemsEditor,
  createEmptyLine,
  mapServerItemToDraft,
  serializeDraftLines,
} from '../../components/LineItemsEditor.jsx';
import { Modal, QuotaPill } from '../../components/Modal.jsx';
import { useSubscription } from '../../hooks/useSubscription.js';
import {
  formatDateTime,
  formatInr,
  localDateTimeToUtcIso,
  newIdempotencyKey,
  toDateTimeLocalInput,
} from '../../utils/format.js';
import { listCustomersApi } from '../customers/api.js';
import { listServicesApi } from '../services/api.js';
import {
  cancelBookingApi,
  createBookingApi,
  getBookingApi,
  listBookingsApi,
  rescheduleBookingApi,
  transitionBookingStatusApi,
  updateBookingApi,
} from './api.js';

const BOOKING_TABS = ['all', 'pending', 'confirmed', 'rescheduled', 'completed', 'cancelled'];

export function BookingsPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const { getQuota, isGraceReadOnly, isInactive, isSuspended, refreshSubscription } =
    useSubscription();
  const mutationsBlocked = isGraceReadOnly || isInactive || isSuspended;
  const blockedHint = isGraceReadOnly
    ? 'Disabled during read-only grace period'
    : 'Subscription inactive';

  const [bookings, setBookings] = useState([]);
  const [customers, setCustomers] = useState([]);
  const [services, setServices] = useState([]);
  const [statusTab, setStatusTab] = useState('all');
  const [dateFrom, setDateFrom] = useState('');
  const [dateTo, setDateTo] = useState('');
  const [search, setSearch] = useState('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [conflictAlert, setConflictAlert] = useState(null);

  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState(null);
  const [idemKey, setIdemKey] = useState('');
  const [form, setForm] = useState({
    customerId: '',
    title: '',
    eventStartAt: '',
    eventEndAt: '',
    venue: '',
    status: 'pending',
    notes: '',
  });
  const [items, setItems] = useState([]);
  const [saving, setSaving] = useState(false);
  const [formError, setFormError] = useState(null);

  const [reschedTarget, setReschedTarget] = useState(null);
  const [reschedForm, setReschedForm] = useState({ eventStartAt: '', eventEndAt: '', reason: '' });
  const [cancelTarget, setCancelTarget] = useState(null);
  const [cancelReason, setCancelReason] = useState('');

  const loadBookings = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const params = { limit: 100 };
      if (statusTab !== 'all') params.status = statusTab;
      if (search.trim()) params.q = search.trim();
      if (dateFrom) params.dateFrom = `${dateFrom}T00:00:00Z`;
      if (dateTo) params.dateTo = `${dateTo}T23:59:59Z`;
      const data = await listBookingsApi(params);
      setBookings(data.items || []);
    } catch (err) {
      setError(err.apiError || parseApiError(err));
    } finally {
      setLoading(false);
    }
  }, [statusTab, search, dateFrom, dateTo]);

  const loadReferenceLists = useCallback(async () => {
    try {
      const [cData, sData] = await Promise.all([
        listCustomersApi({ status: 'active', limit: 100 }),
        listServicesApi({ status: 'active', isActive: true, limit: 100 }),
      ]);
      setCustomers(cData.items || []);
      setServices(sData.items || []);
    } catch {
      // Non-fatal; individual errors surface via layout banner.
    }
  }, []);

  useEffect(() => {
    loadBookings();
  }, [loadBookings]);

  useEffect(() => {
    loadReferenceLists();
  }, [loadReferenceLists]);

  const openCreate = useCallback(() => {
    setEditing(null);
    setIdemKey(newIdempotencyKey('bkg'));
    setForm({
      customerId: customers[0]?.id || '',
      title: '',
      eventStartAt: '',
      eventEndAt: '',
      venue: '',
      status: 'pending',
      notes: '',
    });
    setItems([createEmptyLine()]);
    setFormError(null);
    setModalOpen(true);
  }, [customers]);

  useEffect(() => {
    if (searchParams.get('new') === '1' && !mutationsBlocked) {
      openCreate();
      setSearchParams({}, { replace: true });
    }
  }, [searchParams, setSearchParams, openCreate, mutationsBlocked]);

  async function openEdit(b) {
    setError(null);
    try {
      const full = await getBookingApi(b.id);
      setEditing(full);
      setForm({
        customerId: full.customerId,
        title: full.title,
        eventStartAt: toDateTimeLocalInput(full.eventStartAt),
        eventEndAt: toDateTimeLocalInput(full.eventEndAt),
        venue: full.venue || '',
        status: full.status,
        notes: full.notes || '',
      });
      setItems((full.items || []).map(mapServerItemToDraft));
      setFormError(null);
      setModalOpen(true);
    } catch (err) {
      setError(err.apiError || parseApiError(err));
    }
  }

  async function handleSave(e) {
    e.preventDefault();
    setFormError(null);
    setSaving(true);
    try {
      const serializedItems = serializeDraftLines(items);
      let saved;
      if (editing) {
        saved = await updateBookingApi(editing.id, {
          expectedVersion: editing.version,
          title: form.title.trim(),
          venue: form.venue.trim() || undefined,
          notes: form.notes.trim() || undefined,
          items: serializedItems,
        });
      } else {
        saved = await createBookingApi(
          {
            customerId: form.customerId,
            title: form.title.trim(),
            eventStartAt: localDateTimeToUtcIso(form.eventStartAt),
            eventEndAt: localDateTimeToUtcIso(form.eventEndAt),
            venue: form.venue.trim() || undefined,
            status: form.status,
            notes: form.notes.trim() || undefined,
            items: serializedItems,
          },
          idemKey
        );
        await refreshSubscription();
      }
      if (saved.conflictWarning?.hasConflict) {
        setConflictAlert(saved.conflictWarning);
      } else {
        setConflictAlert(null);
      }
      setModalOpen(false);
      await loadBookings();
    } catch (err) {
      setFormError(err.apiError || parseApiError(err));
    } finally {
      setSaving(false);
    }
  }

  async function handleReschedule(e) {
    e.preventDefault();
    setFormError(null);
    setSaving(true);
    try {
      const res = await rescheduleBookingApi(reschedTarget.id, {
        expectedVersion: reschedTarget.version,
        eventStartAt: localDateTimeToUtcIso(reschedForm.eventStartAt),
        eventEndAt: localDateTimeToUtcIso(reschedForm.eventEndAt),
        reason: reschedForm.reason.trim() || undefined,
      });
      if (res.conflictWarning?.hasConflict) {
        setConflictAlert(res.conflictWarning);
      }
      setReschedTarget(null);
      await loadBookings();
    } catch (err) {
      setFormError(err.apiError || parseApiError(err));
    } finally {
      setSaving(false);
    }
  }

  async function handleCancel(e) {
    e.preventDefault();
    setFormError(null);
    setSaving(true);
    try {
      await cancelBookingApi(cancelTarget.id, {
        expectedVersion: cancelTarget.version,
        reason: cancelReason.trim(),
      });
      setCancelTarget(null);
      setCancelReason('');
      await loadBookings();
    } catch (err) {
      setFormError(err.apiError || parseApiError(err));
    } finally {
      setSaving(false);
    }
  }

  async function handleStatusTransition(booking, nextStatus) {
    setError(null);
    try {
      await transitionBookingStatusApi(booking.id, {
        expectedVersion: booking.version,
        status: nextStatus,
      });
      await loadBookings();
    } catch (err) {
      setError(err.apiError || parseApiError(err));
    }
  }

  const customerNameById = Object.fromEntries(customers.map((c) => [c.id, c.fullName]));

  return (
    <div>
      <PageHeader
        title="Bookings & Calendar"
        subtitle="Schedule shoots and events with soft overlap warnings, rescheduling & advance tracking."
        badge={<QuotaPill label="This Month" quota={getQuota('bookings_monthly')} />}
        action={
          <button
            type="button"
            disabled={mutationsBlocked}
            title={mutationsBlocked ? blockedHint : 'Create booking'}
            onClick={openCreate}
            className="btn-primary"
          >
            <Plus className="h-4 w-4" />
            Create Booking
          </button>
        }
      />

      {conflictAlert?.hasConflict && (
        <div className="mb-4 flex items-start justify-between gap-3 rounded-xl border border-amber-300 bg-amber-50 px-4 py-3 text-xs text-amber-900">
          <div className="flex items-start gap-2">
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
            <div>
              <p className="font-semibold">Schedule overlap warning (non-blocking)</p>
              <p className="mt-0.5">
                Overlaps with:{' '}
                {conflictAlert.conflicts.map((c) => `${c.bookingNumber} (${c.title})`).join(', ')}.
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={() => setConflictAlert(null)}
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

      {/* Status Tabs + Calendar Range Filter */}
      <div className="card-surface mb-4 space-y-3 p-4">
        <div className="flex flex-wrap gap-1.5">
          {BOOKING_TABS.map((tab) => (
            <button
              key={tab}
              type="button"
              onClick={() => setStatusTab(tab)}
              className={`rounded-lg px-3 py-1.5 text-xs font-semibold capitalize transition ${
                statusTab === tab
                  ? 'bg-[var(--st-accent)] text-white'
                  : 'bg-slate-100 text-slate-600 hover:bg-slate-200'
              }`}
            >
              {tab}
            </button>
          ))}
        </div>
        <div className="grid gap-3 sm:grid-cols-3">
          <div className="relative">
            <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
            <input
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search title or BKG #..."
              className="input-field pl-9"
            />
          </div>
          <input
            type="date"
            value={dateFrom}
            onChange={(e) => setDateFrom(e.target.value)}
            className="input-field"
            aria-label="From date"
          />
          <input
            type="date"
            value={dateTo}
            onChange={(e) => setDateTo(e.target.value)}
            className="input-field"
            aria-label="To date"
          />
        </div>
      </div>

      {/* Table */}
      <div className="card-surface overflow-hidden">
        <div className="overflow-x-auto">
          <table className="min-w-full divide-y divide-slate-200 text-sm">
            <thead className="bg-slate-50 text-left text-xs font-semibold uppercase tracking-wide text-slate-500">
              <tr>
                <th className="px-5 py-3">Booking</th>
                <th className="px-5 py-3">Customer</th>
                <th className="px-5 py-3">Event Window</th>
                <th className="px-5 py-3 text-right">Est. Total</th>
                <th className="px-5 py-3 text-right">Adv. / Rem.</th>
                <th className="px-5 py-3">Status</th>
                <th className="px-5 py-3 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 bg-white">
              {loading ? (
                <tr>
                  <td colSpan={7} className="px-5 py-8 text-center text-xs text-slate-500">
                    Loading bookings...
                  </td>
                </tr>
              ) : bookings.length === 0 ? (
                <tr>
                  <td colSpan={7} className="px-5 py-8 text-center text-xs text-slate-500">
                    No bookings found.
                  </td>
                </tr>
              ) : (
                bookings.map((b) => {
                  const terminal = b.status === 'completed' || b.status === 'cancelled';
                  return (
                    <tr key={b.id} className="hover:bg-slate-50">
                      <td className="px-5 py-3">
                        <div className="font-semibold text-slate-900">{b.title}</div>
                        <div className="font-mono text-[11px] text-slate-500">
                          {b.bookingNumber}
                          {b.venue ? ` • ${b.venue}` : ''}
                        </div>
                      </td>
                      <td className="px-5 py-3 text-xs text-slate-700">
                        {customerNameById[b.customerId] || b.customerId.slice(0, 8)}
                      </td>
                      <td className="whitespace-nowrap px-5 py-3 text-xs text-slate-600">
                        <div>{formatDateTime(b.eventStartAt)}</div>
                        <div className="text-[11px] text-slate-400">
                          to {formatDateTime(b.eventEndAt)}
                        </div>
                      </td>
                      <td className="whitespace-nowrap px-5 py-3 text-right font-semibold text-slate-900">
                        {formatInr(b.estimatedTotalMinor)}
                      </td>
                      <td className="whitespace-nowrap px-5 py-3 text-right text-xs">
                        <div className="text-emerald-700">{formatInr(b.advancePaidMinor)}</div>
                        <div className="text-slate-500">{formatInr(b.remainingAmountMinor)}</div>
                      </td>
                      <td className="px-5 py-3">
                        <StatusBadge status={b.status} />
                      </td>
                      <td className="whitespace-nowrap px-5 py-3 text-right">
                        <div className="inline-flex items-center gap-1">
                          {!terminal && (
                            <>
                              {(b.status === 'pending' || b.status === 'rescheduled') && (
                                <button
                                  type="button"
                                  disabled={mutationsBlocked}
                                  title={mutationsBlocked ? blockedHint : 'Confirm booking'}
                                  onClick={() => handleStatusTransition(b, 'confirmed')}
                                  className="rounded-md p-1.5 text-emerald-600 hover:bg-emerald-50 disabled:opacity-40"
                                >
                                  <CheckCircle2 className="h-4 w-4" />
                                </button>
                              )}
                              {b.status === 'confirmed' && (
                                <button
                                  type="button"
                                  disabled={mutationsBlocked}
                                  title={mutationsBlocked ? blockedHint : 'Mark completed'}
                                  onClick={() => handleStatusTransition(b, 'completed')}
                                  className="rounded-md px-2 py-1 text-[11px] font-semibold text-brand-700 hover:bg-brand-50 disabled:opacity-40"
                                >
                                  Complete
                                </button>
                              )}
                              <button
                                type="button"
                                disabled={mutationsBlocked}
                                title={mutationsBlocked ? blockedHint : 'Edit booking'}
                                onClick={() => openEdit(b)}
                                className="rounded-md p-1.5 text-slate-600 hover:bg-slate-100 disabled:opacity-40"
                              >
                                <Pencil className="h-4 w-4" />
                              </button>
                              <button
                                type="button"
                                disabled={mutationsBlocked}
                                title={mutationsBlocked ? blockedHint : 'Reschedule'}
                                onClick={() => {
                                  setFormError(null);
                                  setReschedTarget(b);
                                  setReschedForm({
                                    eventStartAt: toDateTimeLocalInput(b.eventStartAt),
                                    eventEndAt: toDateTimeLocalInput(b.eventEndAt),
                                    reason: '',
                                  });
                                }}
                                className="rounded-md p-1.5 text-amber-600 hover:bg-amber-50 disabled:opacity-40"
                              >
                                <CalendarClock className="h-4 w-4" />
                              </button>
                              <button
                                type="button"
                                disabled={mutationsBlocked}
                                title={mutationsBlocked ? blockedHint : 'Cancel booking'}
                                onClick={() => {
                                  setFormError(null);
                                  setCancelTarget(b);
                                  setCancelReason('');
                                }}
                                className="rounded-md p-1.5 text-rose-600 hover:bg-rose-50 disabled:opacity-40"
                              >
                                <Ban className="h-4 w-4" />
                              </button>
                            </>
                          )}
                        </div>
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* Create / Edit Modal */}
      <Modal
        open={modalOpen}
        onClose={() => setModalOpen(false)}
        title={editing ? `Edit Booking (${editing.bookingNumber})` : 'Create Booking'}
        subtitle="Multi-item shoots with non-blocking overlap detection and idempotency."
        maxWidth="max-w-4xl"
      >
        {formError && (
          <div className="mb-4">
            <ApiErrorBanner error={formError} onDismiss={() => setFormError(null)} />
          </div>
        )}
        <form onSubmit={handleSave} className="space-y-4">
          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <label className="mb-1 block text-xs font-semibold text-slate-700">Customer *</label>
              <select
                required
                disabled={Boolean(editing)}
                value={form.customerId}
                onChange={(e) => setForm((p) => ({ ...p, customerId: e.target.value }))}
                className="input-field"
              >
                <option value="">Select customer...</option>
                {customers.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.fullName} {c.phoneE164 ? `(${c.phoneE164})` : ''}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="mb-1 block text-xs font-semibold text-slate-700">Title *</label>
              <input
                required
                minLength={2}
                value={form.title}
                onChange={(e) => setForm((p) => ({ ...p, title: e.target.value }))}
                placeholder="Wedding Reception Shoot"
                className="input-field"
              />
            </div>
            {!editing && (
              <>
                <div>
                  <label className="mb-1 block text-xs font-semibold text-slate-700">
                    Event Start *
                  </label>
                  <input
                    required
                    type="datetime-local"
                    value={form.eventStartAt}
                    onChange={(e) => setForm((p) => ({ ...p, eventStartAt: e.target.value }))}
                    className="input-field"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-xs font-semibold text-slate-700">
                    Event End *
                  </label>
                  <input
                    required
                    type="datetime-local"
                    value={form.eventEndAt}
                    onChange={(e) => setForm((p) => ({ ...p, eventEndAt: e.target.value }))}
                    className="input-field"
                  />
                </div>
              </>
            )}
            <div>
              <label className="mb-1 block text-xs font-semibold text-slate-700">Venue</label>
              <input
                value={form.venue}
                onChange={(e) => setForm((p) => ({ ...p, venue: e.target.value }))}
                placeholder="Royal Palace Hall"
                className="input-field"
              />
            </div>
            {!editing && (
              <div>
                <label className="mb-1 block text-xs font-semibold text-slate-700">
                  Initial Status
                </label>
                <select
                  value={form.status}
                  onChange={(e) => setForm((p) => ({ ...p, status: e.target.value }))}
                  className="input-field"
                >
                  <option value="pending">Pending</option>
                  <option value="confirmed">Confirmed</option>
                </select>
              </div>
            )}
            <div className="sm:col-span-2">
              <label className="mb-1 block text-xs font-semibold text-slate-700">Notes</label>
              <textarea
                rows={2}
                value={form.notes}
                onChange={(e) => setForm((p) => ({ ...p, notes: e.target.value }))}
                className="input-field"
              />
            </div>
          </div>

          <LineItemsEditor
            lines={items}
            onChange={setItems}
            services={services}
            disabled={mutationsBlocked}
          />

          <div className="flex justify-end gap-2 border-t border-slate-200 pt-4">
            <button type="button" onClick={() => setModalOpen(false)} className="btn-secondary">
              Cancel
            </button>
            <button type="submit" disabled={saving || mutationsBlocked} className="btn-primary">
              {saving ? 'Saving...' : editing ? 'Save Booking' : 'Create Booking'}
            </button>
          </div>
        </form>
      </Modal>

      {/* Reschedule Modal */}
      <Modal
        open={Boolean(reschedTarget)}
        onClose={() => setReschedTarget(null)}
        title={`Reschedule ${reschedTarget?.bookingNumber || ''}`}
        subtitle="Previous dates are preserved in the booking reschedule history."
        maxWidth="max-w-lg"
      >
        {formError && (
          <div className="mb-4">
            <ApiErrorBanner error={formError} onDismiss={() => setFormError(null)} />
          </div>
        )}
        <form onSubmit={handleReschedule} className="space-y-3">
          <div>
            <label className="mb-1 block text-xs font-semibold text-slate-700">New Start *</label>
            <input
              required
              type="datetime-local"
              value={reschedForm.eventStartAt}
              onChange={(e) => setReschedForm((p) => ({ ...p, eventStartAt: e.target.value }))}
              className="input-field"
            />
          </div>
          <div>
            <label className="mb-1 block text-xs font-semibold text-slate-700">New End *</label>
            <input
              required
              type="datetime-local"
              value={reschedForm.eventEndAt}
              onChange={(e) => setReschedForm((p) => ({ ...p, eventEndAt: e.target.value }))}
              className="input-field"
            />
          </div>
          <div>
            <label className="mb-1 block text-xs font-semibold text-slate-700">Reason</label>
            <input
              value={reschedForm.reason}
              onChange={(e) => setReschedForm((p) => ({ ...p, reason: e.target.value }))}
              placeholder="Client requested new date"
              className="input-field"
            />
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <button type="button" onClick={() => setReschedTarget(null)} className="btn-secondary">
              Close
            </button>
            <button type="submit" disabled={saving} className="btn-primary">
              {saving ? 'Updating...' : 'Save Reschedule'}
            </button>
          </div>
        </form>
      </Modal>

      {/* Cancel Modal */}
      <Modal
        open={Boolean(cancelTarget)}
        onClose={() => setCancelTarget(null)}
        title={`Cancel ${cancelTarget?.bookingNumber || ''}`}
        subtitle="Cancellation requires a mandatory audit reason."
        maxWidth="max-w-md"
      >
        {formError && (
          <div className="mb-4">
            <ApiErrorBanner error={formError} onDismiss={() => setFormError(null)} />
          </div>
        )}
        <form onSubmit={handleCancel} className="space-y-3">
          <div>
            <label className="mb-1 block text-xs font-semibold text-slate-700">Reason *</label>
            <textarea
              required
              minLength={3}
              rows={3}
              value={cancelReason}
              onChange={(e) => setCancelReason(e.target.value)}
              placeholder="Enter cancellation reason..."
              className="input-field"
            />
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <button type="button" onClick={() => setCancelTarget(null)} className="btn-secondary">
              Keep Booking
            </button>
            <button
              type="submit"
              disabled={saving}
              className="inline-flex items-center justify-center rounded-lg bg-rose-600 px-4 py-2 text-sm font-semibold text-white hover:bg-rose-700 disabled:opacity-50"
            >
              {saving ? 'Cancelling...' : 'Confirm Cancel'}
            </button>
          </div>
        </form>
      </Modal>
    </div>
  );
}
