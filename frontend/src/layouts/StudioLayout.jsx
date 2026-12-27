import React, { useEffect, useRef, useState } from 'react';
import { Link, NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom';
import {
  BarChart3,
  Bell,
  Briefcase,
  CalendarDays,
  Camera,
  Check,
  CheckCheck,
  ChevronDown,
  CreditCard,
  FileText,
  History,
  LayoutDashboard,
  LifeBuoy,
  Lock,
  LogOut,
  Menu,
  Moon,
  Package,
  Palette,
  PanelLeftClose,
  PanelLeftOpen,
  Receipt,
  RefreshCw,
  Settings,
  Sparkles,
  Sun,
  Users,
  Wallet,
  X,
} from 'lucide-react';
import { ApiErrorBanner, StatusBadge } from '../components/Feedback.jsx';
import { useStudioAppearance } from '../hooks/useStudioAppearance.js';
import { useSubscription } from '../hooks/useSubscription.js';
import { useAuth } from '../modules/auth/AuthContext.jsx';
import { fetchNotificationsApi } from '../modules/dashboard/api.js';
import { RaiseTicketModal } from '../modules/support/SupportPage.jsx';
import { formatDate, formatDateTime } from '../utils/format.js';

const STUDIO_NAV_ITEMS = [
  { to: '/dashboard', label: 'Dashboard', icon: LayoutDashboard, feature: 'dashboard_basic' },
  { to: '/customers', label: 'Customers', icon: Users, feature: 'customers' },
  { to: '/services', label: 'Services', icon: Briefcase, feature: 'services_catalog' },
  { to: '/bookings', label: 'Bookings', icon: CalendarDays, feature: 'bookings' },
  { to: '/orders', label: 'Orders', icon: Package, feature: 'orders' },
  { to: '/invoices', label: 'Invoices', icon: FileText, feature: 'invoices' },
  { to: '/payments', label: 'Payments', icon: Wallet, feature: 'payments' },
  { to: '/expenses', label: 'Expenses', icon: Receipt, feature: 'expenses_module' },
  {
    to: '/reports',
    label: 'Reports',
    icon: BarChart3,
    feature: 'reports_basic',
    premiumBadgeFeature: 'reports_advanced',
  },
  { to: '/audit-logs', label: 'Audit Activity', icon: History, feature: null },
  { to: '/support', label: 'Support Tickets', icon: LifeBuoy, feature: null },
  { to: '/subscriptions', label: 'Subscriptions', icon: Sparkles, feature: null },
  { to: '/settings', label: 'Settings', icon: Settings, feature: null },
];

const PAGE_META = {
  '/dashboard': { title: 'Dashboard', subtitle: 'Daily studio command center' },
  '/customers': { title: 'Customers', subtitle: 'Directory & client ledger' },
  '/services': { title: 'Services', subtitle: 'Packages, rates & HSN/SAC' },
  '/bookings': { title: 'Bookings', subtitle: 'Upcoming shoots & event calendar' },
  '/orders': { title: 'Orders', subtitle: 'Execution & delivery workflow' },
  '/invoices': { title: 'Invoices', subtitle: 'GST billing, A4 & thermal print' },
  '/payments': { title: 'Payments', subtitle: 'Collections, receipts & refunds' },
  '/expenses': { title: 'Expenses', subtitle: 'Operating spend & vendor bills' },
  '/reports': { title: 'Reports', subtitle: 'Revenue, profit & daily cashbook' },
  '/audit-logs': { title: 'Audit Activity', subtitle: 'Redacted tenant activity log' },
  '/support': { title: 'Support Tickets', subtitle: 'Direct desk for studio support' },
  '/subscriptions': { title: 'Subscriptions', subtitle: 'Plan, quotas & SaaS billing' },
  '/settings': { title: 'Settings', subtitle: 'Profile, GST/FY, UPI & branding' },
};

function getInitials(name) {
  if (!name) return 'SO';
  const parts = String(name).trim().split(/\s+/).filter(Boolean);
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return `${parts[0][0]}${parts[parts.length - 1][0]}`.toUpperCase();
}

function SubscriptionStateBanner({ subscription, status }) {
  if (!status || status === 'active' || status === 'trialing') return null;

  const configMap = {
    past_due: {
      classes: 'border-[var(--st-warn-border)] bg-[var(--st-warn-bg)] text-[var(--st-warn-text)]',
      title: 'Payment Past Due',
      body: 'Your renewal payment is overdue. Renew soon to avoid moving into read-only grace mode.',
    },
    grace_period: {
      classes: 'border-[var(--st-warn-border)] bg-[var(--st-warn-bg)] text-[var(--st-warn-text)]',
      title: 'Read-Only Grace Period',
      body: `Viewing historical records is enabled, but creating or editing records is blocked by the server${
        subscription?.graceEndsAt ? ` until ${formatDate(subscription.graceEndsAt)}` : ''
      }.`,
    },
    expired: {
      classes:
        'border-[var(--st-danger-border)] bg-[var(--st-danger-bg)] text-[var(--st-danger-text)]',
      title: 'Subscription Expired',
      body: 'Studio modules are blocked by the server. Renew your plan from Subscriptions to restore access.',
    },
    cancelled: {
      classes: 'border-[var(--st-border-strong)] bg-[var(--st-surface-alt)] text-[var(--st-ink)]',
      title: 'Subscription Cancelled',
      body: 'Your workspace is inactive. Choose a plan in Subscriptions to reactivate your studio.',
    },
    suspended: {
      classes:
        'border-[var(--st-danger-border)] bg-[var(--st-danger-bg)] text-[var(--st-danger-text)]',
      title: 'Account Suspended',
      body: 'This studio account has been suspended. Please contact platform support for assistance.',
    },
  };

  const banner = configMap[status];
  if (!banner) return null;

  return (
    <div
      className={`mb-5 flex flex-col gap-3 rounded-xl border px-4 py-3 sm:flex-row sm:items-center sm:justify-between ${banner.classes}`}
    >
      <div>
        <p className="text-sm font-bold">{banner.title}</p>
        <p className="text-xs opacity-90">{banner.body}</p>
      </div>
      {status !== 'suspended' && (
        <Link
          to="/subscriptions"
          className="inline-flex shrink-0 items-center gap-1.5 rounded-lg bg-[var(--st-accent)] px-3 py-1.5 text-xs font-semibold text-white transition-colors hover:bg-[var(--st-accent-hover)]"
        >
          <CreditCard className="h-3.5 w-3.5" />
          Manage Plan
        </Link>
      )}
    </div>
  );
}

export function StudioLayout() {
  const { studioUser, studioTenant, logoutStudio } = useAuth();
  const { subscription, status, hasFeature, accessAlert, clearAccessAlert } = useSubscription();
  const { mode, theme, isDark, setMode, toggleMode, setTheme, themes } = useStudioAppearance();
  const location = useLocation();
  const navigate = useNavigate();

  // Desktop sidebar stays collapsed by default.
  const [isCollapsed, setIsCollapsed] = useState(true);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [profileOpen, setProfileOpen] = useState(false);
  const [notifOpen, setNotifOpen] = useState(false);
  const [appearanceOpen, setAppearanceOpen] = useState(false);
  const [notifTab, setNotifTab] = useState('all');
  const [notifData, setNotifData] = useState({
    items: [],
    counts: { all: 0, reminders: 0, bookings: 0, states: 0 },
  });
  const [notifLoading, setNotifLoading] = useState(false);
  const [readIds, setReadIds] = useState(() => new Set());
  const [ticketModalOpen, setTicketModalOpen] = useState(false);

  const profileRef = useRef(null);
  const notifRef = useRef(null);
  const appearanceRef = useRef(null);

  const loadNotifications = async () => {
    setNotifLoading(true);
    try {
      const data = await fetchNotificationsApi();
      setNotifData(data || { items: [], counts: { all: 0, reminders: 0, bookings: 0, states: 0 } });
    } catch {
      // Fail quietly inside navbar bell without disrupting page content.
    } finally {
      setNotifLoading(false);
    }
  };

  useEffect(() => {
    loadNotifications();
  }, [status]);

  const studioDisplayName = studioTenant?.name?.trim() || 'My Studio';
  const ownerDisplayName =
    studioUser?.fullName?.trim() || studioUser?.email?.split('@')[0] || 'Studio Owner';
  const ownerInitials = getInitials(ownerDisplayName);
  const activeThemeMeta = themes.find((t) => t.id === theme) || themes[0];

  const pageMeta = PAGE_META[location.pathname] || {
    title: 'Studio Portal',
    subtitle: studioDisplayName,
  };

  useEffect(() => {
    if (!profileOpen && !notifOpen && !appearanceOpen && !drawerOpen) return undefined;
    function handleClickOutside(e) {
      if (profileRef.current && !profileRef.current.contains(e.target)) {
        setProfileOpen(false);
      }
      if (notifRef.current && !notifRef.current.contains(e.target)) {
        setNotifOpen(false);
      }
      if (appearanceRef.current && !appearanceRef.current.contains(e.target)) {
        setAppearanceOpen(false);
      }
    }
    function handleEsc(e) {
      if (e.key === 'Escape') {
        setProfileOpen(false);
        setNotifOpen(false);
        setAppearanceOpen(false);
        setDrawerOpen(false);
      }
    }
    document.addEventListener('mousedown', handleClickOutside);
    window.addEventListener('keydown', handleEsc);
    return () => {
      document.removeEventListener('mousedown', handleClickOutside);
      window.removeEventListener('keydown', handleEsc);
    };
  }, [profileOpen, notifOpen, appearanceOpen, drawerOpen]);

  const unreadCount = (notifData.items || []).filter((n) => !readIds.has(n.id)).length;
  const filteredNotifs = (notifData.items || []).filter(
    (n) => notifTab === 'all' || n.category === notifTab
  );

  function markRead(id) {
    setReadIds((prev) => {
      const next = new Set(prev);
      next.add(id);
      return next;
    });
  }

  function markAllRead() {
    setReadIds(new Set((notifData.items || []).map((n) => n.id)));
  }

  async function handleLogout() {
    setProfileOpen(false);
    await logoutStudio();
    navigate('/login', { replace: true });
  }

  function renderSidebar({ collapsed, mobile = false }) {
    return (
      <div
        className="flex h-full flex-col text-zinc-100"
        style={{ backgroundColor: 'var(--st-sidebar-bg)' }}
      >
        {/* Sidebar Header */}
        <div
          className={`flex h-16 items-center border-b ${
            collapsed ? 'justify-center px-2' : 'justify-between px-4'
          }`}
          style={{ borderColor: 'var(--st-sidebar-border)' }}
        >
          <Link
            to="/dashboard"
            className="flex items-center gap-2.5 overflow-hidden"
            title={studioDisplayName}
          >
            <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-[var(--st-accent)] text-white ring-1 ring-[var(--st-accent-sidebar-ring)]">
              <Camera className="h-4 w-4" />
            </div>
            {!collapsed && (
              <div className="min-w-0 leading-tight">
                <p className="truncate text-sm font-bold text-white">{studioDisplayName}</p>
                <p className="truncate text-[11px] text-zinc-400">PhotoStudio ERP</p>
              </div>
            )}
          </Link>
          {mobile && (
            <button
              type="button"
              className="rounded-md p-1 text-zinc-400 hover:bg-zinc-800"
              onClick={() => setDrawerOpen(false)}
              aria-label="Close navigation"
            >
              <X className="h-5 w-5" />
            </button>
          )}
        </div>

        {/* Navigation Links Only — clean bottom (zero logout or trial pop-ups) */}
        <nav
          className={`flex-1 space-y-1 overflow-y-auto overflow-x-visible py-4 ${
            collapsed ? 'px-2' : 'px-3'
          }`}
        >
          {STUDIO_NAV_ITEMS.map(({ to, label, icon: Icon, feature, premiumBadgeFeature }) => {
            const allowed = !feature || !subscription || hasFeature(feature);
            const showAdvLocked =
              premiumBadgeFeature && subscription && !hasFeature(premiumBadgeFeature);
            return (
              <NavLink
                key={to}
                to={to}
                onClick={() => mobile && setDrawerOpen(false)}
                title={collapsed ? `${label}${!allowed ? ' (Upgrade)' : ''}` : undefined}
                aria-label={label}
                className={({ isActive }) =>
                  `group relative flex items-center rounded-lg py-2 text-sm font-medium transition-colors ${
                    collapsed ? 'justify-center px-2' : 'justify-between px-3'
                  } ${
                    isActive
                      ? 'bg-[var(--st-accent-sidebar-bg)] text-[var(--st-accent-sidebar)] ring-1 ring-[var(--st-accent-sidebar-ring)]'
                      : allowed
                      ? 'text-zinc-300 hover:bg-[var(--st-sidebar-hover)] hover:text-white'
                      : 'text-zinc-500 hover:bg-[var(--st-sidebar-hover)]'
                  }`
                }
              >
                <span className="flex items-center gap-2.5">
                  <Icon className="h-4 w-4 shrink-0" />
                  {!collapsed && <span className="truncate">{label}</span>}
                </span>

                {!collapsed && !allowed && (
                  <span className="inline-flex items-center gap-1 rounded bg-zinc-800 px-1.5 py-0.5 text-[10px] font-semibold text-amber-400">
                    <Lock className="h-2.5 w-2.5" />
                    Upgrade
                  </span>
                )}
                {!collapsed && allowed && showAdvLocked && (
                  <span className="rounded bg-zinc-800 px-1.5 py-0.5 text-[10px] text-zinc-400">
                    Basic
                  </span>
                )}

                {collapsed && (
                  <span
                    className="pointer-events-none fixed left-[74px] z-50 hidden whitespace-nowrap rounded-md border px-2.5 py-1 text-xs font-medium text-white shadow-lg group-hover:block"
                    style={{
                      backgroundColor: 'var(--st-sidebar-bg)',
                      borderColor: 'var(--st-sidebar-border)',
                    }}
                  >
                    {label}
                    {!allowed ? ' (Upgrade)' : ''}
                  </span>
                )}
              </NavLink>
            );
          })}
        </nav>
      </div>
    );
  }

  return (
    <div
      className="studio-shell flex min-h-dvh overflow-x-clip bg-[var(--st-bg)] text-[var(--st-ink)] transition-colors duration-200"
      data-studio-mode={mode}
      data-studio-theme={theme}
    >
      {/* Desktop Collapsible Sidebar (collapsed by default) */}
      <aside
        className={`hidden shrink-0 transition-[width] duration-200 lg:fixed lg:inset-y-0 lg:z-30 lg:block ${
          isCollapsed ? 'w-[68px]' : 'w-64'
        }`}
      >
        {renderSidebar({ collapsed: isCollapsed })}
      </aside>

      {/* Mobile Drawer */}
      {drawerOpen && (
        <div className="fixed inset-0 z-40 flex lg:hidden">
          <div
            className="fixed inset-0 bg-black/60"
            onClick={() => setDrawerOpen(false)}
            aria-hidden="true"
          />
          <aside className="relative z-50 w-64 max-w-[82vw]">
            {renderSidebar({ collapsed: false, mobile: true })}
          </aside>
        </div>
      )}

      {/* Main Column */}
      <div
        className={`flex min-w-0 flex-1 flex-col transition-[padding] duration-200 ${
          isCollapsed ? 'lg:pl-[68px]' : 'lg:pl-64'
        }`}
      >
        {/* Sticky Top Navbar */}
        <header
          className="sticky top-0 z-20 flex min-h-16 items-center justify-between gap-2 border-b border-[var(--st-border)] px-3 py-1 backdrop-blur sm:gap-3 sm:px-6"
          style={{
            backgroundColor: 'var(--st-header-bg)',
            boxShadow: 'var(--st-card-shadow)',
            paddingTop: 'max(0.25rem, env(safe-area-inset-top))',
          }}
        >
          {/* Left: Collapse toggle + Clear Studio Name + Owner Name */}
          <div className="flex min-w-0 items-center gap-2 sm:gap-3">
            <button
              type="button"
              className="flex h-11 w-11 shrink-0 items-center justify-center rounded-lg border border-[var(--st-border)] bg-[var(--st-surface)] text-[var(--st-ink-muted)] transition-colors hover:bg-[var(--st-surface-alt)] hover:text-[var(--st-ink)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--st-accent-ring)] lg:hidden"
              onClick={() => setDrawerOpen(true)}
              aria-label="Open menu"
            >
              <Menu className="h-5 w-5" />
            </button>

            <button
              type="button"
              onClick={() => setIsCollapsed((prev) => !prev)}
              className="hidden rounded-lg border border-[var(--st-border)] bg-[var(--st-surface)] p-2 text-[var(--st-ink-muted)] transition-colors hover:bg-[var(--st-surface-alt)] hover:text-[var(--st-ink)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--st-accent-ring)] lg:inline-flex"
              aria-label={isCollapsed ? 'Expand sidebar' : 'Collapse sidebar'}
              title={isCollapsed ? 'Expand sidebar' : 'Collapse sidebar'}
            >
              {isCollapsed ? (
                <PanelLeftOpen className="h-4 w-4" />
              ) : (
                <PanelLeftClose className="h-4 w-4" />
              )}
            </button>

            <Link
              to="/dashboard"
              className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-[var(--st-accent)] text-white lg:hidden"
              aria-label={studioDisplayName}
            >
              <Camera className="h-4 w-4" />
            </Link>

            <div className="min-w-0 leading-tight">
              <div className="flex items-center gap-2">
                <Link
                  to="/dashboard"
                  className="truncate font-serif text-base font-semibold tracking-tight text-[var(--st-ink)] sm:text-[17px]"
                  title={studioDisplayName}
                >
                  {studioDisplayName}
                </Link>
              </div>
              <p className="flex items-center gap-1.5 truncate text-[11px] text-[var(--st-ink-muted)]">
                <span className="truncate font-medium">{ownerDisplayName}</span>
                <span className="hidden text-[var(--st-border-strong)] sm:inline">•</span>
                <span className="hidden font-mono text-[10px] uppercase tracking-wider text-[var(--st-ink-subtle)] sm:inline">
                  Owner
                </span>
              </p>
            </div>
          </div>

          {/* Center: Active Page Context */}
          <div className="hidden min-w-0 items-center gap-2 rounded-full border border-[var(--st-border)] bg-[var(--st-surface-soft)] px-3.5 py-1.5 lg:flex">
            <span className="h-1.5 w-1.5 shrink-0 rounded-full bg-[var(--st-accent)]" />
            <span className="truncate text-xs font-semibold text-[var(--st-ink)]">
              {pageMeta.title}
            </span>
            <span className="text-[var(--st-border-strong)]">|</span>
            <span className="truncate text-[11px] text-[var(--st-ink-muted)]">
              {pageMeta.subtitle}
            </span>
          </div>

          {/* Right: Status Pill + Notification Bell + Appearance Popover + Profile Menu */}
          <div className="flex shrink-0 items-center gap-1.5 sm:gap-2.5">
            {status && (
              <Link
                to="/subscriptions"
                className="hidden items-center gap-1.5 rounded-full border border-[var(--st-border)] bg-[var(--st-surface-soft)] px-2.5 py-1 text-[11px] font-medium text-[var(--st-ink-muted)] transition-colors hover:border-[var(--st-border-strong)] hover:bg-[var(--st-surface-alt)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--st-accent-ring)] xl:inline-flex"
                title="View plan & quotas"
              >
                <span className="font-semibold capitalize text-[var(--st-ink)]">
                  {subscription?.plan?.code || 'Plan'}
                </span>
                <span className="text-[var(--st-border-strong)]">•</span>
                <StatusBadge
                  status={status}
                  label={
                    status === 'grace_period'
                      ? 'Grace (Read-Only)'
                      : status.replace(/_/g, ' ')
                  }
                />
              </Link>
            )}

            {/* Appearance / Theme Popover */}
            <div className="relative" ref={appearanceRef}>
              <button
                type="button"
                onClick={() => {
                  setAppearanceOpen((prev) => !prev);
                  setNotifOpen(false);
                  setProfileOpen(false);
                }}
                aria-expanded={appearanceOpen}
                aria-label="Appearance and color theme"
                title={`Theme: ${activeThemeMeta.label} (${mode})`}
                className="flex h-11 items-center gap-1.5 rounded-full border border-[var(--st-border)] bg-[var(--st-surface-soft)] px-2.5 text-[var(--st-ink-muted)] transition-colors hover:border-[var(--st-border-strong)] hover:bg-[var(--st-surface-alt)] hover:text-[var(--st-ink)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--st-accent-ring)] sm:h-10"
              >
                {isDark ? <Moon className="h-4 w-4" /> : <Sun className="h-4 w-4" />}
                <span
                  className="h-2.5 w-2.5 rounded-full ring-1 ring-black/10"
                  style={{
                    backgroundColor: isDark
                      ? activeThemeMeta.darkSwatch
                      : activeThemeMeta.swatch,
                  }}
                />
              </button>

              {appearanceOpen && (
                <div
                  className="absolute right-0 mt-2 w-72 overflow-hidden rounded-xl border border-[var(--st-border)] bg-[var(--st-surface)]"
                  style={{ boxShadow: 'var(--st-popover-shadow)' }}
                >
                  <div className="flex items-center gap-2 border-b border-[var(--st-border)] bg-[var(--st-surface-soft)] px-4 py-3">
                    <Palette className="h-4 w-4 text-[var(--st-accent-text)]" />
                    <div>
                      <p className="text-xs font-bold text-[var(--st-ink)]">Appearance</p>
                      <p className="text-[10px] text-[var(--st-ink-muted)]">
                        Saved locally on this browser
                      </p>
                    </div>
                  </div>

                  {/* Mode Toggle */}
                  <div className="border-b border-[var(--st-border)] px-4 py-3">
                    <p className="mb-2 text-[10px] font-semibold uppercase tracking-[0.08em] text-[var(--st-ink-subtle)]">
                      Display Mode
                    </p>
                    <div className="grid grid-cols-2 gap-1.5 rounded-lg border border-[var(--st-border)] bg-[var(--st-surface-alt)] p-1">
                      <button
                        type="button"
                        onClick={() => setMode('light')}
                        className={`inline-flex items-center justify-center gap-1.5 rounded-md px-2.5 py-1.5 text-xs font-semibold transition-colors ${
                          !isDark
                            ? 'bg-[var(--st-surface)] text-[var(--st-ink)] shadow-sm'
                            : 'text-[var(--st-ink-muted)] hover:text-[var(--st-ink)]'
                        }`}
                      >
                        <Sun className="h-3.5 w-3.5" />
                        Light
                      </button>
                      <button
                        type="button"
                        onClick={() => setMode('dark')}
                        className={`inline-flex items-center justify-center gap-1.5 rounded-md px-2.5 py-1.5 text-xs font-semibold transition-colors ${
                          isDark
                            ? 'bg-[var(--st-surface)] text-[var(--st-ink)] shadow-sm'
                            : 'text-[var(--st-ink-muted)] hover:text-[var(--st-ink)]'
                        }`}
                      >
                        <Moon className="h-3.5 w-3.5" />
                        Dark
                      </button>
                    </div>
                  </div>

                  {/* Color Themes */}
                  <div className="px-4 py-3">
                    <p className="mb-2 text-[10px] font-semibold uppercase tracking-[0.08em] text-[var(--st-ink-subtle)]">
                      Studio Color Theme
                    </p>
                    <div className="space-y-1.5">
                      {themes.map((t) => {
                        const active = theme === t.id;
                        return (
                          <button
                            key={t.id}
                            type="button"
                            onClick={() => setTheme(t.id)}
                            className={`flex w-full items-center justify-between rounded-lg border px-2.5 py-2 text-left transition-colors ${
                              active
                                ? 'border-[var(--st-accent)] bg-[var(--st-accent-soft)]'
                                : 'border-[var(--st-border)] bg-[var(--st-surface)] hover:bg-[var(--st-surface-hover)]'
                            }`}
                          >
                            <span className="flex items-center gap-2.5">
                              <span
                                className="h-4 w-4 shrink-0 rounded-full ring-1 ring-black/15"
                                style={{
                                  backgroundColor: isDark ? t.darkSwatch : t.swatch,
                                }}
                              />
                              <span className="leading-tight">
                                <span className="block text-xs font-semibold text-[var(--st-ink)]">
                                  {t.label}
                                </span>
                                <span className="block text-[10px] text-[var(--st-ink-muted)]">
                                  {t.description}
                                </span>
                              </span>
                            </span>
                            {active && (
                              <Check className="h-4 w-4 shrink-0 text-[var(--st-accent-text)]" />
                            )}
                          </button>
                        );
                      })}
                    </div>
                  </div>
                </div>
              )}
            </div>

            {/* Notification Bell Center */}
            <div className="relative" ref={notifRef}>
              <button
                type="button"
                onClick={() => {
                  const next = !notifOpen;
                  setNotifOpen(next);
                  setProfileOpen(false);
                  setAppearanceOpen(false);
                  if (next) loadNotifications();
                }}
                aria-expanded={notifOpen}
                aria-label="Open notifications"
                className="relative flex h-11 w-11 items-center justify-center rounded-full border border-[var(--st-border)] bg-[var(--st-surface-soft)] text-[var(--st-ink-muted)] transition-colors hover:border-[var(--st-border-strong)] hover:bg-[var(--st-surface-alt)] hover:text-[var(--st-ink)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--st-accent-ring)] sm:h-10 sm:w-10"
              >
                <Bell className="h-4 w-4" />
                {unreadCount > 0 && (
                  <span className="absolute -right-0.5 -top-0.5 flex h-4 min-w-[16px] items-center justify-center rounded-full bg-[var(--st-accent)] px-1 text-[10px] font-bold tabular-nums text-white ring-2 ring-[var(--st-surface)]">
                    {unreadCount > 9 ? '9+' : unreadCount}
                  </span>
                )}
              </button>

              {notifOpen && (
                <div
                  className="absolute right-0 mt-2 w-80 max-w-[92vw] overflow-hidden rounded-xl border border-[var(--st-border)] bg-[var(--st-surface)] sm:w-96"
                  style={{ boxShadow: 'var(--st-popover-shadow)' }}
                >
                  <div className="flex items-center justify-between border-b border-[var(--st-border)] bg-[var(--st-surface-soft)] px-4 py-3">
                    <div>
                      <p className="text-xs font-bold tracking-tight text-[var(--st-ink)]">
                        Notifications
                      </p>
                      <p className="text-[10px] tabular-nums text-[var(--st-ink-muted)]">
                        {unreadCount} unread of {notifData.counts?.all ?? 0}
                      </p>
                    </div>
                    <div className="flex items-center gap-2">
                      <button
                        type="button"
                        onClick={loadNotifications}
                        disabled={notifLoading}
                        className="rounded-md p-1 text-[var(--st-ink-muted)] transition-colors hover:bg-[var(--st-surface-alt)] hover:text-[var(--st-ink)] disabled:opacity-50"
                        title="Refresh notifications"
                        aria-label="Refresh notifications"
                      >
                        <RefreshCw className={`h-3.5 w-3.5 ${notifLoading ? 'animate-spin' : ''}`} />
                      </button>
                      {unreadCount > 0 && (
                        <button
                          type="button"
                          onClick={markAllRead}
                          className="inline-flex items-center gap-1 rounded-md border border-[var(--st-border-strong)] bg-[var(--st-surface)] px-2 py-1 text-[10px] font-semibold text-[var(--st-ink)] transition-colors hover:bg-[var(--st-surface-alt)]"
                        >
                          <CheckCheck className="h-3 w-3" />
                          Mark all read
                        </button>
                      )}
                    </div>
                  </div>

                  {/* Category Tabs */}
                  <div className="flex gap-1 border-b border-[var(--st-border)] px-3 py-2 text-[11px]">
                    {[
                      { key: 'all', label: 'All' },
                      { key: 'reminders', label: 'Reminders' },
                      { key: 'bookings', label: 'Bookings' },
                      { key: 'states', label: 'States' },
                    ].map((t) => (
                      <button
                        key={t.key}
                        type="button"
                        onClick={() => setNotifTab(t.key)}
                        className={`rounded-md px-2.5 py-1 font-semibold tabular-nums transition-colors ${
                          notifTab === t.key
                            ? 'bg-[var(--st-accent)] text-white'
                            : 'text-[var(--st-ink-muted)] hover:bg-[var(--st-surface-alt)] hover:text-[var(--st-ink)]'
                        }`}
                      >
                        {t.label} ({notifData.counts?.[t.key] ?? 0})
                      </button>
                    ))}
                  </div>

                  {/* Items */}
                  <div className="max-h-80 divide-y divide-[var(--st-divider)] overflow-y-auto">
                    {notifLoading && filteredNotifs.length === 0 ? (
                      <div className="space-y-3 p-4">
                        {[0, 1].map((i) => (
                          <div key={i} className="space-y-1.5">
                            <div className="h-3 w-3/5 animate-pulse rounded bg-[var(--st-divider)]" />
                            <div className="h-2.5 w-4/5 animate-pulse rounded bg-[var(--st-surface-alt)]" />
                          </div>
                        ))}
                      </div>
                    ) : filteredNotifs.length === 0 ? (
                      <div className="flex flex-col items-center justify-center px-4 py-9 text-center">
                        <span className="mb-2 flex h-9 w-9 items-center justify-center rounded-full border border-[var(--st-border)] bg-[var(--st-surface-soft)] text-[var(--st-ink-subtle)]">
                          <Bell className="h-4 w-4" />
                        </span>
                        <p className="text-xs font-medium text-[var(--st-ink)]">All caught up</p>
                        <p className="mt-0.5 text-[11px] text-[var(--st-ink-muted)]">
                          No items in this category right now.
                        </p>
                      </div>
                    ) : (
                      filteredNotifs.map((item) => {
                        const isRead = readIds.has(item.id);
                        const dotCls =
                          item.severity === 'urgent'
                            ? 'bg-rose-500'
                            : item.severity === 'warning'
                            ? 'bg-[var(--st-accent-chart)]'
                            : 'bg-[var(--st-sage)]';
                        return (
                          <button
                            key={item.id}
                            type="button"
                            onClick={() => {
                              markRead(item.id);
                              setNotifOpen(false);
                              navigate(item.to || '/dashboard');
                            }}
                            className={`flex w-full items-start gap-2.5 px-4 py-3 text-left transition-colors hover:bg-[var(--st-surface-hover)] ${
                              isRead ? 'opacity-65' : 'bg-[var(--st-surface)]'
                            }`}
                          >
                            <span className={`mt-1.5 h-2 w-2 shrink-0 rounded-full ${dotCls}`} />
                            <div className="min-w-0 flex-1">
                              <p
                                className={`truncate text-xs ${
                                  isRead ? 'font-medium' : 'font-bold'
                                } text-[var(--st-ink)]`}
                              >
                                {item.title}
                              </p>
                              <p className="mt-0.5 text-[11px] leading-relaxed text-[var(--st-ink-muted)]">
                                {item.body}
                              </p>
                              <p className="mt-1 font-mono text-[10px] tabular-nums text-[var(--st-ink-subtle)]">
                                {item.category} • {formatDateTime(item.timestamp)}
                              </p>
                            </div>
                          </button>
                        );
                      })
                    )}
                  </div>
                </div>
              )}
            </div>

            <span className="hidden h-6 w-px bg-[var(--st-border)] sm:block" aria-hidden="true" />

            {/* Profile Icon Menu Button */}
            <div className="relative" ref={profileRef}>
              <button
                type="button"
                onClick={() => {
                  setProfileOpen((prev) => !prev);
                  setNotifOpen(false);
                  setAppearanceOpen(false);
                }}
                aria-expanded={profileOpen}
                aria-haspopup="menu"
                aria-label={`${studioDisplayName} — ${ownerDisplayName} profile menu`}
                className="flex items-center gap-2 rounded-full border border-[var(--st-border)] bg-[var(--st-surface-soft)] p-1 pr-2 transition-colors hover:border-[var(--st-border-strong)] hover:bg-[var(--st-surface-alt)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--st-accent-ring)]"
              >
                <span
                  className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-[#18181B] text-[11px] font-bold tracking-wide ring-1 ring-[var(--st-accent-sidebar-ring)]"
                  style={{ color: 'var(--st-accent-on-avatar)' }}
                >
                  {ownerInitials}
                </span>
                <ChevronDown
                  className={`h-3.5 w-3.5 shrink-0 text-[var(--st-ink-muted)] transition-transform duration-150 ${
                    profileOpen ? 'rotate-180' : ''
                  }`}
                />
              </button>

              {profileOpen && (
                <div
                  role="menu"
                  className="absolute right-0 mt-2 w-64 overflow-hidden rounded-xl border border-[var(--st-border)] bg-[var(--st-surface)]"
                  style={{ boxShadow: 'var(--st-popover-shadow)' }}
                >
                  <div className="border-b border-[var(--st-border)] bg-[var(--st-surface-soft)] px-4 py-3.5">
                    <p className="truncate text-sm font-bold tracking-tight text-[var(--st-ink)]">
                      {studioDisplayName}
                    </p>
                    <p className="mt-0.5 truncate text-xs font-medium text-[var(--st-ink-muted)]">
                      {ownerDisplayName}
                    </p>
                    <p className="mt-0.5 truncate font-mono text-[11px] text-[var(--st-ink-subtle)]">
                      {studioUser?.email || '—'}
                    </p>
                    <div className="mt-2 flex flex-wrap items-center gap-1.5">
                      <span className="inline-block rounded-full border border-[var(--st-sage-border)] bg-[var(--st-sage-soft)] px-2 py-0.5 text-[10px] font-semibold text-[var(--st-sage)]">
                        {studioUser?.role || 'STUDIO_OWNER'}
                      </span>
                      {subscription?.plan?.code && (
                        <span className="inline-block rounded-full border border-[var(--st-border)] bg-[var(--st-surface)] px-2 py-0.5 text-[10px] font-semibold capitalize text-[var(--st-ink-muted)]">
                          {subscription.plan.code}
                        </span>
                      )}
                    </div>
                  </div>

                  <div className="py-1.5 text-xs">
                    <button
                      type="button"
                      role="menuitem"
                      onClick={toggleMode}
                      className="flex w-full items-center justify-between px-4 py-2 text-left font-medium text-[var(--st-ink)] transition-colors hover:bg-[var(--st-surface-hover)]"
                    >
                      <span className="flex items-center gap-2.5">
                        {isDark ? (
                          <Sun className="h-4 w-4 text-[var(--st-accent-text)]" />
                        ) : (
                          <Moon className="h-4 w-4 text-[var(--st-ink-muted)]" />
                        )}
                        {isDark ? 'Switch to Light Mode' : 'Switch to Dark Mode'}
                      </span>
                      <span className="rounded border border-[var(--st-border)] bg-[var(--st-surface-alt)] px-1.5 py-0.5 font-mono text-[10px] uppercase text-[var(--st-ink-muted)]">
                        {mode}
                      </span>
                    </button>
                    <Link
                      to="/subscriptions"
                      role="menuitem"
                      onClick={() => setProfileOpen(false)}
                      className="flex items-center gap-2.5 px-4 py-2 font-medium text-[var(--st-ink)] transition-colors hover:bg-[var(--st-surface-hover)]"
                    >
                      <Sparkles className="h-4 w-4 text-[var(--st-accent-text)]" />
                      Plan &amp; Usage
                    </Link>
                    <Link
                      to="/settings"
                      role="menuitem"
                      onClick={() => setProfileOpen(false)}
                      className="flex items-center gap-2.5 px-4 py-2 font-medium text-[var(--st-ink)] transition-colors hover:bg-[var(--st-surface-hover)]"
                    >
                      <Settings className="h-4 w-4 text-[var(--st-ink-muted)]" />
                      Studio Settings
                    </Link>
                    <Link
                      to="/audit-logs"
                      role="menuitem"
                      onClick={() => setProfileOpen(false)}
                      className="flex items-center gap-2.5 px-4 py-2 font-medium text-[var(--st-ink)] transition-colors hover:bg-[var(--st-surface-hover)]"
                    >
                      <History className="h-4 w-4 text-[var(--st-ink-muted)]" />
                      Audit Activity
                    </Link>
                    <button
                      type="button"
                      role="menuitem"
                      onClick={() => {
                        setProfileOpen(false);
                        setTicketModalOpen(true);
                      }}
                      className="flex w-full items-center gap-2.5 px-4 py-2 text-left font-medium text-[var(--st-ink)] transition-colors hover:bg-[var(--st-surface-hover)]"
                    >
                      <LifeBuoy className="h-4 w-4 text-[var(--st-accent-text)]" />
                      Raise Ticket
                    </button>
                  </div>

                  <div className="border-t border-[var(--st-border)] py-1.5">
                    <button
                      type="button"
                      role="menuitem"
                      onClick={handleLogout}
                      className="flex w-full items-center gap-2.5 px-4 py-2 text-left text-xs font-semibold text-rose-600 transition-colors hover:bg-[var(--st-danger-bg)]"
                    >
                      <LogOut className="h-4 w-4" />
                      Logout
                    </button>
                  </div>
                </div>
              )}
            </div>
          </div>
        </header>

        <main
          className="studio-content mx-auto w-full max-w-7xl flex-1 px-3 py-5 sm:px-6 sm:py-6"
          style={{ paddingBottom: 'max(1.5rem, env(safe-area-inset-bottom))' }}
        >
          <SubscriptionStateBanner subscription={subscription} status={status} />
          {accessAlert && (
            <div className="mb-5">
              <ApiErrorBanner error={accessAlert} onDismiss={clearAccessAlert} />
            </div>
          )}
          <Outlet />
        </main>
      </div>

      <RaiseTicketModal
        open={ticketModalOpen}
        onClose={() => setTicketModalOpen(false)}
      />
    </div>
  );
}
