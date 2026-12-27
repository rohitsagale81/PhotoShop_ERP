import React from 'react';
import { Link, Route, Routes } from 'react-router-dom';
import { AdminLayout } from '../layouts/AdminLayout.jsx';
import { StudioLayout } from '../layouts/StudioLayout.jsx';
import { AdminLoginPage } from '../modules/auth/pages/AdminLoginPage.jsx';
import { LoginPage } from '../modules/auth/pages/LoginPage.jsx';
import { RegisterPage } from '../modules/auth/pages/RegisterPage.jsx';
import { AuditActivityPage } from '../modules/audit/AuditActivityPage.jsx';
import { BookingsPage } from '../modules/bookings/BookingsPage.jsx';
import { CustomersPage } from '../modules/customers/CustomersPage.jsx';
import { DashboardPage } from '../modules/dashboard/DashboardPage.jsx';
import { ExpensesPage } from '../modules/expenses/ExpensesPage.jsx';
import { InvoicesPage } from '../modules/invoices/InvoicesPage.jsx';
import { OrdersPage } from '../modules/orders/OrdersPage.jsx';
import { PaymentsPage } from '../modules/payments/PaymentsPage.jsx';
import { ReportsPage } from '../modules/reports/ReportsPage.jsx';
import { ServicesPage } from '../modules/services/ServicesPage.jsx';
import { SettingsPage } from '../modules/settings/SettingsPage.jsx';
import { SubscriptionsPage } from '../modules/subscriptions/SubscriptionsPage.jsx';
import { SupportPage } from '../modules/support/SupportPage.jsx';
import { LandingPage } from '../modules/auth/LandingPage.jsx';
import {
  AdminDashboardPage,
  AdminPlansPage,
  AdminRequestsPage,
  AdminSubscriptionsPage,
  AdminTenantsPage,
} from '../modules/super_admin/AdminPages.jsx';
import { AdminAlertsPage } from '../modules/super_admin/AdminAlertsPage.jsx';
import { AdminTicketsPage } from '../modules/super_admin/AdminTicketsPage.jsx';
import { AdminProtectedRoute, StudioProtectedRoute } from './ProtectedRoutes.jsx';

function NotFoundPage() {
  return (
    <div className="flex min-h-dvh flex-col items-center justify-center bg-slate-50 px-4 text-center">
      <p className="text-sm font-semibold text-brand-600">404</p>
      <h1 className="mt-1 text-2xl font-bold text-slate-900">Page not found</h1>
      <Link to="/" className="btn-primary mt-5">
        Go Home
      </Link>
    </div>
  );
}

export function AppRoutes() {
  return (
    <Routes>
      <Route path="/" element={<LandingPage />} />
      <Route path="/login" element={<LoginPage />} />
      <Route path="/register" element={<RegisterPage />} />
      <Route path="/admin/login" element={<AdminLoginPage />} />

      {/* Protected STUDIO_OWNER routes */}
      <Route element={<StudioProtectedRoute />}>
        <Route element={<StudioLayout />}>
          <Route path="/dashboard" element={<DashboardPage />} />
          <Route path="/customers" element={<CustomersPage />} />
          <Route path="/services" element={<ServicesPage />} />
          <Route path="/bookings" element={<BookingsPage />} />
          <Route path="/orders" element={<OrdersPage />} />
          <Route path="/invoices" element={<InvoicesPage />} />
          <Route path="/payments" element={<PaymentsPage />} />
          <Route path="/expenses" element={<ExpensesPage />} />
          <Route path="/reports" element={<ReportsPage />} />
          <Route path="/audit-logs" element={<AuditActivityPage />} />
          <Route path="/support" element={<SupportPage />} />
          <Route path="/subscriptions" element={<SubscriptionsPage />} />
          <Route path="/settings" element={<SettingsPage />} />
        </Route>
      </Route>

      {/* Protected SUPER_ADMIN routes (separate audience) */}
      <Route element={<AdminProtectedRoute />}>
        <Route element={<AdminLayout />}>
          <Route path="/admin/dashboard" element={<AdminDashboardPage />} />
          <Route path="/admin/requests" element={<AdminRequestsPage />} />
          <Route path="/admin/alerts" element={<AdminAlertsPage />} />
          <Route path="/admin/tickets" element={<AdminTicketsPage />} />
          <Route path="/admin/tenants" element={<AdminTenantsPage />} />
          <Route path="/admin/plans" element={<AdminPlansPage />} />
          <Route path="/admin/subscriptions" element={<AdminSubscriptionsPage />} />
        </Route>
      </Route>

      <Route path="*" element={<NotFoundPage />} />
    </Routes>
  );
}
