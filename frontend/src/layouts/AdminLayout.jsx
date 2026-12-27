import React, { useEffect, useState } from 'react';
import { NavLink, Outlet, useNavigate } from 'react-router-dom';
import {
  Building2,
  ClipboardCheck,
  CreditCard,
  Layers,
  LayoutDashboard,
  LifeBuoy,
  LogOut,
  Menu,
  Shield,
  ShieldAlert,
  X,
} from 'lucide-react';
import { apiClient } from '../api/client.js';
import { useAuth } from '../modules/auth/AuthContext.jsx';
import { listAdminTicketsApi } from '../modules/support/api.js';

const ADMIN_NAV_ITEMS = [
  { to: '/admin/dashboard', label: 'Platform KPIs', icon: LayoutDashboard },
  { to: '/admin/requests', label: 'Signup Requests', icon: ClipboardCheck },
  { to: '/admin/alerts', label: 'Security Alerts', icon: ShieldAlert, showAlertBadge: true },
  { to: '/admin/tickets', label: 'Support Tickets', icon: LifeBuoy, showTicketBadge: true },
  { to: '/admin/tenants', label: 'Tenants', icon: Building2 },
  { to: '/admin/plans', label: 'Plans & Entitlements', icon: Layers },
  { to: '/admin/subscriptions', label: 'SaaS Subscriptions', icon: CreditCard },
];

export function AdminLayout() {
  const { adminUser, logoutAdmin } = useAuth();
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [openTicketCount, setOpenTicketCount] = useState(0);
  const [openAlertCount, setOpenAlertCount] = useState(0);
  const navigate = useNavigate();

  useEffect(() => {
    let active = true;
    listAdminTicketsApi({ status: 'all', limit: 1 })
      .then((d) => {
        if (active) setOpenTicketCount(d?.counts?.unreadByAdmin || d?.counts?.activeTotal || 0);
      })
      .catch(() => {});
    apiClient
      .get('/admin/alerts/unread-count')
      .then((r) => {
        if (active) setOpenAlertCount(r?.data?.data?.open || 0);
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    if (!drawerOpen) return undefined;
    function onKeyDown(e) {
      if (e.key === 'Escape') setDrawerOpen(false);
    }
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [drawerOpen]);

  async function handleLogout() {
    await logoutAdmin();
    navigate('/admin/login', { replace: true });
  }

  const sidebar = (
    <div className="flex h-full flex-col bg-slate-950 text-slate-100">
      <div className="flex h-16 items-center justify-between border-b border-slate-800 px-5">
        <div className="flex items-center gap-2.5">
          <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-amber-500 text-slate-950">
            <Shield className="h-4 w-4" />
          </div>
          <div className="leading-tight">
            <p className="text-sm font-bold text-white">Super Admin</p>
            <p className="text-[11px] text-slate-400">Control Plane</p>
          </div>
        </div>
        <button
          type="button"
          className="flex h-11 w-11 items-center justify-center rounded-md text-slate-400 hover:bg-slate-800 lg:hidden"
          onClick={() => setDrawerOpen(false)}
          aria-label="Close admin navigation"
        >
          <X className="h-5 w-5" />
        </button>
      </div>

      <nav className="flex-1 space-y-1 px-3 py-4">
        {ADMIN_NAV_ITEMS.map(({ to, label, icon: Icon, showTicketBadge, showAlertBadge }) => (
          <NavLink
            key={to}
            to={to}
            onClick={() => setDrawerOpen(false)}
            className={({ isActive }) =>
              `flex items-center justify-between gap-2.5 rounded-lg px-3 py-2 text-sm font-medium transition ${
                isActive
                  ? 'bg-amber-500 text-slate-950'
                  : 'text-slate-300 hover:bg-slate-900 hover:text-white'
              }`
            }
          >
            <span className="flex items-center gap-2.5">
              <Icon className="h-4 w-4 shrink-0" />
              {label}
            </span>
            {showAlertBadge && openAlertCount > 0 && (
              <span className="rounded-full bg-rose-600 px-2 py-0.5 text-[10px] font-bold tabular-nums text-white">
                {openAlertCount}
              </span>
            )}
            {showTicketBadge && openTicketCount > 0 && (
              <span className="rounded-full bg-amber-600 px-2 py-0.5 text-[10px] font-bold tabular-nums text-white">
                {openTicketCount}
              </span>
            )}
          </NavLink>
        ))}
      </nav>

      <div className="border-t border-slate-800 p-4">
        <button
          type="button"
          onClick={handleLogout}
          className="flex w-full items-center justify-center gap-2 rounded-lg border border-slate-700 px-3 py-2 text-xs font-semibold text-slate-200 hover:bg-slate-900"
        >
          <LogOut className="h-3.5 w-3.5" />
          Sign Out Admin
        </button>
      </div>
    </div>
  );

  return (
    <div className="flex min-h-dvh overflow-x-clip bg-slate-100">
      <aside className="hidden w-64 shrink-0 lg:fixed lg:inset-y-0 lg:block">{sidebar}</aside>
      {drawerOpen && (
        <div className="fixed inset-0 z-40 flex lg:hidden">
          <div className="fixed inset-0 bg-slate-950/60" onClick={() => setDrawerOpen(false)} />
          <aside className="relative z-50 w-64 max-w-[82vw]">{sidebar}</aside>
        </div>
      )}

      <div className="flex min-w-0 flex-1 flex-col lg:pl-64">
        <header
          className="sticky top-0 z-20 flex min-h-16 items-center justify-between gap-2 border-b border-slate-200 bg-white px-3 sm:px-6"
          style={{ paddingTop: 'env(safe-area-inset-top)' }}
        >
          <div className="flex min-w-0 items-center gap-2 sm:gap-3">
            <button
              type="button"
              className="flex h-11 w-11 shrink-0 items-center justify-center rounded-lg text-slate-600 hover:bg-slate-100 lg:hidden"
              onClick={() => setDrawerOpen(true)}
              aria-label="Open admin menu"
            >
              <Menu className="h-5 w-5" />
            </button>
            <span className="truncate text-xs font-medium text-slate-600 sm:text-sm">
              <span className="hidden sm:inline">Platform Operator: </span>
              <strong className="text-slate-900">{adminUser?.fullName || 'Super Admin'}</strong>
            </span>
          </div>
          <span className="shrink-0 whitespace-nowrap rounded-full bg-amber-100 px-2.5 py-1 text-[11px] font-semibold text-amber-800 sm:px-3 sm:text-xs">
            Admin
          </span>
        </header>

        <main
          className="mx-auto w-full max-w-7xl flex-1 px-3 py-5 sm:px-6 sm:py-6"
          style={{ paddingBottom: 'max(1.5rem, env(safe-area-inset-bottom))' }}
        >
          <Outlet />
        </main>
      </div>
    </div>
  );
}
