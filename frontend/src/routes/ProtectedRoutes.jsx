import React from 'react';
import { Navigate, Outlet, useLocation } from 'react-router-dom';
import { LoadingScreen } from '../components/Feedback.jsx';
import { useAuth } from '../modules/auth/AuthContext.jsx';

export function StudioProtectedRoute() {
  const { hydrating, isStudioAuthenticated } = useAuth();
  const location = useLocation();

  if (hydrating) {
    return <LoadingScreen message="Verifying studio session..." />;
  }
  if (!isStudioAuthenticated) {
    return <Navigate to="/login" state={{ from: location }} replace />;
  }
  return <Outlet />;
}

export function AdminProtectedRoute() {
  const { hydrating, isAdminAuthenticated } = useAuth();
  const location = useLocation();

  if (hydrating) {
    return <LoadingScreen message="Verifying admin session..." />;
  }
  if (!isAdminAuthenticated) {
    return <Navigate to="/admin/login" state={{ from: location }} replace />;
  }
  return <Outlet />;
}

export function HomeRedirect() {
  const { hydrating, isStudioAuthenticated, isAdminAuthenticated } = useAuth();
  if (hydrating) return <LoadingScreen />;
  if (isAdminAuthenticated) return <Navigate to="/admin/dashboard" replace />;
  if (isStudioAuthenticated) return <Navigate to="/dashboard" replace />;
  return <Navigate to="/login" replace />;
}
