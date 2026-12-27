import React from 'react';
import { Link } from 'react-router-dom';
import { Lock } from 'lucide-react';
import { PageHeader, StatusBadge } from './Feedback.jsx';
import { useSubscription } from '../hooks/useSubscription.js';

/**
 * Clean placeholder shell for MVP modules pending full CRUD forms (Prompt 9+).
 * Visually mirrors backend entitlement & quota state while backend remains source of truth.
 */
export function ModulePlaceholderPage({
  title,
  subtitle,
  featureKey,
  quotaMetricKey,
  endpointHint,
  notes,
}) {
  const { subscription, hasFeature, getQuota, isGraceReadOnly, isInactive, isSuspended } =
    useSubscription();
  const featureAllowed = !featureKey || !subscription || hasFeature(featureKey);
  const quota = quotaMetricKey ? getQuota(quotaMetricKey) : null;

  return (
    <div>
      <PageHeader
        title={title}
        subtitle={subtitle}
        badge={
          !featureAllowed ? (
            <StatusBadge status="locked" label="Upgrade Required" />
          ) : isGraceReadOnly ? (
            <StatusBadge status="grace_period" label="Read-Only" />
          ) : (
            <StatusBadge status={subscription?.status || 'active'} label="Ready for UI" />
          )
        }
      />

      {!featureAllowed && (
        <div className="mb-5 flex flex-col gap-3 rounded-xl border border-amber-200 bg-amber-50 p-4 sm:flex-row sm:items-center sm:justify-between">
          <div className="flex items-start gap-2.5 text-amber-900">
            <Lock className="mt-0.5 h-4 w-4 shrink-0" />
            <div>
              <p className="text-sm font-semibold">Feature locked on current plan</p>
              <p className="text-xs opacity-90">
                Backend entitlement <code>{featureKey}</code> is disabled on your{' '}
                {subscription?.plan?.name || 'current'} plan.
              </p>
            </div>
          </div>
          <Link to="/subscriptions" className="btn-primary text-xs">
            View Plans
          </Link>
        </div>
      )}

      <div className="grid gap-4 md:grid-cols-2">
        <div className="card-surface p-5">
          <h2 className="text-sm font-semibold text-slate-900">API Integration Status</h2>
          <p className="mt-1 text-xs text-slate-600">
            Backend endpoint connected and ready for full interactive screens:
          </p>
          <p className="mt-3 rounded-lg bg-slate-100 px-3 py-2 font-mono text-xs text-slate-800">
            {endpointHint}
          </p>
          {notes && <p className="mt-3 text-xs text-slate-500">{notes}</p>}
        </div>

        <div className="card-surface p-5">
          <h2 className="text-sm font-semibold text-slate-900">Plan & Access Posture</h2>
          <dl className="mt-3 space-y-2 text-xs">
            <div className="flex justify-between">
              <dt className="text-slate-500">Current Plan</dt>
              <dd className="font-semibold text-slate-900">
                {subscription?.plan?.name || 'Loading...'}
              </dd>
            </div>
            <div className="flex justify-between">
              <dt className="text-slate-500">Write Access</dt>
              <dd className="font-semibold text-slate-900">
                {isSuspended || isInactive || isGraceReadOnly ? 'Blocked (Read-Only / Inactive)' : 'Enabled'}
              </dd>
            </div>
            {quota && (
              <div className="flex justify-between">
                <dt className="text-slate-500">Quota ({quotaMetricKey})</dt>
                <dd className="font-semibold text-slate-900">
                  {quota.used} / {quota.limit === -1 ? 'Unlimited' : quota.limit}
                </dd>
              </div>
            )}
          </dl>
        </div>
      </div>
    </div>
  );
}
