import React, { useCallback, useEffect, useState } from 'react';
import {
  ChevronDown,
  ChevronRight,
  History,
  RefreshCw,
  Search,
} from 'lucide-react';
import { parseApiError } from '../../api/client.js';
import { ApiErrorBanner, PageHeader } from '../../components/Feedback.jsx';
import { formatDateTime } from '../../utils/format.js';
import { listAuditLogsApi } from './api.js';

const CATEGORY_TABS = [
  { key: 'all', label: 'All Activity' },
  { key: 'bookings_orders', label: 'Bookings & Orders' },
  { key: 'invoices_payments', label: 'Invoices & Payments' },
  { key: 'customers_services', label: 'Customers & Services' },
  { key: 'expenses', label: 'Expenses' },
  { key: 'settings_auth', label: 'Settings & Auth' },
];

const OUTCOME_STYLES = {
  SUCCESS: 'border-[#BDD9CF] bg-[#EAF4F0] text-[#2F6F5E]',
  DENIED: 'border-amber-300 bg-amber-50 text-amber-900',
  FAILURE: 'border-rose-200 bg-rose-50 text-rose-800',
};

const ACTOR_LABELS = {
  STUDIO_OWNER: 'Studio Owner',
  SUPER_ADMIN: 'Platform Owner',
  SYSTEM: 'System',
  WEBHOOK: 'Webhook',
};

export function AuditActivityPage() {
  const [category, setCategory] = useState('all');
  const [searchText, setSearchText] = useState('');
  const [entityType, setEntityType] = useState('');
  const [actionFilter, setActionFilter] = useState('');
  const [dateFrom, setDateFrom] = useState('');
  const [dateTo, setDateTo] = useState('');
  const [limit] = useState(50);
  const [offset, setOffset] = useState(0);

  const [items, setItems] = useState([]);
  const [total, setTotal] = useState(0);
  const [timezone, setTimezone] = useState('Asia/Kolkata');
  const [expandedId, setExpandedId] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const loadLogs = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const params = { category, limit, offset };
      if (searchText.trim()) params.q = searchText.trim();
      if (entityType.trim()) params.entityType = entityType.trim();
      if (actionFilter.trim()) params.action = actionFilter.trim();
      if (dateFrom) params.dateFrom = dateFrom;
      if (dateTo) params.dateTo = dateTo;
      const data = await listAuditLogsApi(params);
      setItems(data?.items || []);
      setTotal(data?.total ?? 0);
      setTimezone(data?.timezone || 'Asia/Kolkata');
    } catch (err) {
      setError(err.apiError || parseApiError(err));
    } finally {
      setLoading(false);
    }
  }, [category, searchText, entityType, actionFilter, dateFrom, dateTo, limit, offset]);

  useEffect(() => {
    loadLogs();
  }, [loadLogs]);

  function handleCategoryChange(nextCat) {
    setCategory(nextCat);
    setOffset(0);
    setExpandedId(null);
  }

  const fromRow = total === 0 ? 0 : offset + 1;
  const toRow = Math.min(total, offset + items.length);

  return (
    <div className="space-y-5">
      <PageHeader
        title="Audit Activity"
        subtitle="Immutable, redacted timeline of actions recorded strictly inside your studio workspace."
        action={
          <button
            type="button"
            onClick={loadLogs}
            disabled={loading}
            className="btn-secondary text-xs"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
            Refresh
          </button>
        }
      />

      <ApiErrorBanner error={error} onDismiss={() => setError(null)} />

      {/* Category Tabs — defaults to All Activity */}
      <div className="rounded-xl border border-[#E7E0D5] bg-white p-3 shadow-sm">
        <div className="flex flex-wrap gap-1.5">
          {CATEGORY_TABS.map((tab) => (
            <button
              key={tab.key}
              type="button"
              onClick={() => handleCategoryChange(tab.key)}
              className={`rounded-lg px-3 py-1.5 text-xs font-semibold transition ${
                category === tab.key
                  ? 'bg-[var(--st-accent)] text-white'
                  : 'bg-[var(--st-surface-alt)] text-[var(--st-ink-muted)] hover:text-[var(--st-ink)]'
              }`}
            >
              {tab.label}
            </button>
          ))}
        </div>

        {/* Filters */}
        <div className="mt-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
          <div className="relative lg:col-span-2">
            <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-stone-400" />
            <input
              value={searchText}
              onChange={(e) => {
                setSearchText(e.target.value);
                setOffset(0);
              }}
              placeholder="Search action, entity, ID, reason..."
              className="input-field pl-9 text-xs"
            />
          </div>
          <input
            value={entityType}
            onChange={(e) => {
              setEntityType(e.target.value);
              setOffset(0);
            }}
            placeholder="Entity (e.g. invoice)"
            className="input-field text-xs"
          />
          <input
            type="date"
            value={dateFrom}
            onChange={(e) => {
              setDateFrom(e.target.value);
              setOffset(0);
            }}
            className="input-field text-xs"
            aria-label="Date from"
          />
          <input
            type="date"
            value={dateTo}
            onChange={(e) => {
              setDateTo(e.target.value);
              setOffset(0);
            }}
            className="input-field text-xs"
            aria-label="Date to"
          />
        </div>
        <div className="mt-2 flex flex-wrap items-center justify-between gap-2 text-[11px] text-[#57534E]">
          <input
            value={actionFilter}
            onChange={(e) => {
              setActionFilter(e.target.value);
              setOffset(0);
            }}
            placeholder="Filter action (e.g. invoice.issued)"
            className="w-60 rounded-md border border-[#E7E0D5] bg-[#FAF7F2] px-2.5 py-1 font-mono text-[11px]"
          />
          <span>
            Showing <strong>{fromRow}–{toRow}</strong> of <strong>{total}</strong> events ({timezone})
          </span>
        </div>
      </div>

      {/* Activity Table */}
      <div className="overflow-hidden rounded-xl border border-[#E7E0D5] bg-white shadow-sm">
        <div className="overflow-x-auto">
          <table className="min-w-full divide-y divide-[#E7E0D5] text-xs">
            <thead className="bg-[#FAF7F2] text-left font-semibold uppercase tracking-wide text-[#57534E]">
              <tr>
                <th className="w-8 px-3 py-3" />
                <th className="px-4 py-3">Timestamp (IST)</th>
                <th className="px-4 py-3">Actor</th>
                <th className="px-4 py-3">Action</th>
                <th className="px-4 py-3">Entity</th>
                <th className="px-4 py-3">Summary</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#EFEAE2]">
              {loading ? (
                <tr>
                  <td colSpan={6} className="px-4 py-10 text-center text-[#57534E]">
                    Loading activity feed...
                  </td>
                </tr>
              ) : items.length === 0 ? (
                <tr>
                  <td colSpan={6} className="px-4 py-10 text-center text-[#57534E]">
                    <History className="mx-auto mb-2 h-6 w-6 text-stone-300" />
                    No activity recorded for the selected filters.
                  </td>
                </tr>
              ) : (
                items.map((row) => {
                  const isOpen = expandedId === row.id;
                  const outcomeCls =
                    OUTCOME_STYLES[row.outcome] ||
                    'border-stone-200 bg-stone-100 text-stone-700';
                  const hasDiff = Boolean(row.before || row.after || row.reason || row.requestId);
                  return (
                    <React.Fragment key={row.id}>
                      <tr
                        onClick={() => hasDiff && setExpandedId(isOpen ? null : row.id)}
                        className={`transition ${
                          hasDiff ? 'cursor-pointer hover:bg-[#FAF7F2]/80' : ''
                        }`}
                      >
                        <td className="px-3 py-3 text-stone-400">
                          {hasDiff &&
                            (isOpen ? (
                              <ChevronDown className="h-3.5 w-3.5" />
                            ) : (
                              <ChevronRight className="h-3.5 w-3.5" />
                            ))}
                        </td>
                        <td className="whitespace-nowrap px-4 py-3 font-mono text-[11px] text-[#57534E]">
                          {formatDateTime(row.occurredAt, timezone)}
                        </td>
                        <td className="whitespace-nowrap px-4 py-3">
                          <span className="rounded-full border border-[#E7E0D5] bg-[#FAF7F2] px-2 py-0.5 text-[10px] font-semibold text-[#1C1917]">
                            {ACTOR_LABELS[row.actorType] || row.actorType}
                          </span>
                        </td>
                        <td className="px-4 py-3">
                          <span
                            className={`inline-flex items-center rounded-md border px-2 py-0.5 font-mono text-[10px] font-semibold ${outcomeCls}`}
                          >
                            {row.action}
                          </span>
                        </td>
                        <td className="px-4 py-3">
                          <span className="capitalize text-[#1C1917]">
                            {String(row.entityType || '').replace(/_/g, ' ')}
                          </span>
                          {row.entityId && (
                            <div
                              className="font-mono text-[10px] text-[#57534E]"
                              title={row.entityId}
                            >
                              {row.entityId.slice(0, 8)}…
                            </div>
                          )}
                        </td>
                        <td className="px-4 py-3 text-[#1C1917]">
                          <div>{row.summary}</div>
                          {row.reason && (
                            <div className="text-[11px] text-[#57534E]">Reason: {row.reason}</div>
                          )}
                        </td>
                      </tr>

                      {isOpen && (
                        <tr className="bg-[#FAF7F2]/70">
                          <td colSpan={6} className="px-6 py-4">
                            <div className="grid gap-4 md:grid-cols-2">
                              {row.before && (
                                <div>
                                  <p className="mb-1 text-[10px] font-bold uppercase tracking-wider text-[#57534E]">
                                    Before (Redacted)
                                  </p>
                                  <pre className="max-h-48 overflow-auto rounded-lg border border-[#E7E0D5] bg-white p-3 font-mono text-[11px] text-[#1C1917]">
                                    {JSON.stringify(row.before, null, 2)}
                                  </pre>
                                </div>
                              )}
                              {row.after && (
                                <div>
                                  <p className="mb-1 text-[10px] font-bold uppercase tracking-wider text-[#2F6F5E]">
                                    After (Redacted)
                                  </p>
                                  <pre className="max-h-48 overflow-auto rounded-lg border border-[#BDD9CF] bg-white p-3 font-mono text-[11px] text-[#1C1917]">
                                    {JSON.stringify(row.after, null, 2)}
                                  </pre>
                                </div>
                              )}
                            </div>
                            <div className="mt-3 flex flex-wrap gap-4 font-mono text-[10px] text-[#57534E]">
                              <span>Outcome: {row.outcome}</span>
                              {row.entityId && <span>Entity ID: {row.entityId}</span>}
                              {row.requestId && <span>Request ID: {row.requestId}</span>}
                            </div>
                          </td>
                        </tr>
                      )}
                    </React.Fragment>
                  );
                })
              )}
            </tbody>
          </table>
        </div>

        {/* Pagination */}
        {total > limit && (
          <div className="flex items-center justify-between border-t border-[#E7E0D5] bg-[#FAF7F2] px-4 py-3 text-xs">
            <button
              type="button"
              disabled={offset === 0}
              onClick={() => setOffset((prev) => Math.max(0, prev - limit))}
              className="btn-secondary px-3 py-1 text-xs"
            >
              Previous
            </button>
            <span className="text-[#57534E]">
              Page {Math.floor(offset / limit) + 1} of {Math.ceil(total / limit)}
            </span>
            <button
              type="button"
              disabled={offset + limit >= total}
              onClick={() => setOffset((prev) => prev + limit)}
              className="btn-secondary px-3 py-1 text-xs"
            >
              Next
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
