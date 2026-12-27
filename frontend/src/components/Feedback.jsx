import React from 'react';
import { AlertCircle, Lock, Loader2, ShieldAlert } from 'lucide-react';

const BADGE_STYLES = {
  active: 'bg-[#EEF6F3] text-[#2F6F5E] border-[#C4DDD4]',
  trialing: 'bg-[#EFEDE8] text-[#18181B] border-[#D4D1C9]',
  past_due: 'bg-[#FFFBEB] text-[#92400E] border-[#FDE68A]',
  grace_period: 'bg-[#FEF3C7] text-[#92400E] border-[#F59E0B]/50',
  expired: 'bg-rose-50 text-rose-800 border-rose-200',
  cancelled: 'bg-zinc-100 text-zinc-700 border-zinc-300',
  suspended: 'bg-red-50 text-red-800 border-red-200',
  locked: 'bg-[#F6F5F1] text-[#B45309] border-[#E4E2DC]',
};

export function StatusBadge({ status, label }) {
  const style = BADGE_STYLES[status] || 'bg-zinc-100 text-zinc-700 border-zinc-200';
  const text = label || String(status || 'unknown').replace(/_/g, ' ');
  return (
    <span
      className={`inline-flex items-center gap-1 whitespace-nowrap rounded-full border px-2.5 py-0.5 text-[11px] font-semibold tracking-wide capitalize tabular-nums ${style}`}
    >
      {status === 'locked' && <Lock className="h-3 w-3 shrink-0" />}
      {text}
    </span>
  );
}

export function LoadingScreen({ message = 'Loading workspace...' }) {
  return (
    <div className="flex min-h-dvh items-center justify-center bg-[#F6F5F1] px-4">
      <div className="flex items-center gap-3 rounded-xl border border-[#E4E2DC] bg-white px-6 py-4 shadow-[0_1px_2px_rgba(24,24,27,0.04)]">
        <Loader2 className="h-5 w-5 animate-spin text-[#B45309]" />
        <span className="text-sm font-medium text-[#18181B]">{message}</span>
      </div>
    </div>
  );
}

export function ApiErrorBanner({ error, onDismiss }) {
  if (!error) return null;
  const isAccessBlock = [
    'ENTITLEMENT_NOT_IN_PLAN',
    'QUOTA_EXCEEDED',
    'SUBSCRIPTION_READ_ONLY',
    'SUBSCRIPTION_INACTIVE',
    'TENANT_SUSPENDED',
  ].includes(error.code);

  const Icon = isAccessBlock ? ShieldAlert : AlertCircle;
  return (
    <div
      role="alert"
      className={`flex items-start justify-between gap-3 rounded-xl border px-4 py-3 text-sm shadow-[0_1px_2px_rgba(28,25,23,0.03)] ${
        isAccessBlock
          ? 'border-amber-300 bg-amber-50 text-amber-900'
          : 'border-rose-200 bg-rose-50 text-rose-800'
      }`}
    >
      <div className="flex items-start gap-2.5">
        <Icon className="mt-0.5 h-4 w-4 shrink-0" />
        <div>
          <p className="font-semibold tracking-tight">{error.code || 'ERROR'}</p>
          <p className="mt-0.5 text-xs leading-relaxed opacity-90">{error.message}</p>
          {error.requestId && (
            <p className="mt-1 font-mono text-[11px] tabular-nums opacity-65">
              Ref: {error.requestId}
            </p>
          )}
        </div>
      </div>
      {onDismiss && (
        <button
          type="button"
          onClick={onDismiss}
          className="shrink-0 rounded px-1.5 py-0.5 text-xs font-semibold underline underline-offset-2 opacity-75 transition hover:opacity-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-current/30"
        >
          Dismiss
        </button>
      )}
    </div>
  );
}

export function PageHeader({ title, subtitle, badge, action }) {
  return (
    <div className="mb-6 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
      <div>
        <div className="flex flex-wrap items-center gap-2.5">
          <h1 className="text-2xl font-bold tracking-tight text-[#18181B]">{title}</h1>
          {badge}
        </div>
        {subtitle && <p className="mt-1 text-sm text-[#52525B]">{subtitle}</p>}
      </div>
      {action && <div className="flex items-center gap-2">{action}</div>}
    </div>
  );
}
