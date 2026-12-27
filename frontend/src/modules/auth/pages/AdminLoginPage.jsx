import React, { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { Lock, Terminal } from 'lucide-react';
import { parseApiError } from '../../../api/client.js';
import { ApiErrorBanner } from '../../../components/Feedback.jsx';
import { useAuth } from '../AuthContext.jsx';

export function AdminLoginPage() {
  const { loginAdmin } = useAuth();
  const navigate = useNavigate();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState(null);

  async function handleSubmit(e) {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      await loginAdmin({ email: email.trim(), password });
      navigate('/admin/dashboard', { replace: true });
    } catch (err) {
      setError(err.apiError || parseApiError(err));
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="flex min-h-screen flex-col items-center justify-center bg-[#0B1120] px-4 py-12 text-slate-100">
      <div className="w-full max-w-sm">
        {/* Minimal operational header badge — no marketing hero */}
        <div className="mb-4 flex items-center justify-between px-1 font-mono text-[10px] uppercase tracking-[0.14em] text-slate-400">
          <span className="inline-flex items-center gap-1.5 rounded border border-slate-700/80 bg-slate-900/90 px-2 py-0.5 text-sky-300">
            <Terminal className="h-3 w-3" />
            Ops Console
          </span>
          <span className="inline-flex items-center gap-1 text-slate-500">
            <Lock className="h-3 w-3" />
            Isolated Audience
          </span>
        </div>

        <div className="rounded-xl border border-slate-800 bg-slate-900/95 p-7 shadow-2xl">
          <div className="border-b border-slate-800 pb-4">
            <h1 className="font-mono text-base font-semibold tracking-tight text-white">
              Control Plane Authentication
            </h1>
            <p className="mt-1 font-mono text-[11px] text-slate-400">
              aud: photostudio-admin • separate session cookie
            </p>
          </div>

          <div className="mt-4">
            <ApiErrorBanner error={error} onDismiss={() => setError(null)} />
          </div>

          <form onSubmit={handleSubmit} className="mt-4 space-y-4">
            <div>
              <label
                htmlFor="adminEmail"
                className="mb-1.5 block font-mono text-[11px] font-medium uppercase tracking-wider text-slate-400"
              >
                Operator Email
              </label>
              <input
                id="adminEmail"
                type="email"
                required
                autoComplete="username"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                className="block w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 font-mono text-sm text-white placeholder-slate-500 transition-colors focus:border-sky-400 focus:outline-none focus:ring-2 focus:ring-sky-400/20"
                placeholder="operator@domain"
              />
            </div>

            <div>
              <label
                htmlFor="adminPassword"
                className="mb-1.5 block font-mono text-[11px] font-medium uppercase tracking-wider text-slate-400"
              >
                Passphrase
              </label>
              <input
                id="adminPassword"
                type="password"
                required
                autoComplete="current-password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                className="block w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 font-mono text-sm text-white placeholder-slate-500 transition-colors focus:border-sky-400 focus:outline-none focus:ring-2 focus:ring-sky-400/20"
                placeholder="••••••••••••"
              />
            </div>

            <button
              type="submit"
              disabled={submitting}
              className="inline-flex w-full items-center justify-center rounded-lg border border-sky-400/30 bg-sky-500 px-4 py-2.5 font-mono text-xs font-semibold uppercase tracking-wider text-slate-950 transition-colors hover:bg-sky-400 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400/50 disabled:opacity-50"
            >
              {submitting ? 'Authenticating...' : 'Authenticate'}
            </button>
          </form>
        </div>

        <div className="mt-4 flex items-center justify-between px-1 font-mono text-[11px] text-slate-500">
          <span>Audit-logged session</span>
          <Link to="/" className="transition-colors hover:text-slate-300">
            ← Exit
          </Link>
        </div>
      </div>
    </div>
  );
}
