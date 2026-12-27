import React from 'react';
import { BrowserRouter } from 'react-router-dom';
import { SubscriptionProvider } from './hooks/useSubscription.js';
import { AuthProvider } from './modules/auth/AuthContext.jsx';
import { AppRoutes } from './routes/AppRoutes.jsx';

export function App() {
  return (
    <BrowserRouter>
      <AuthProvider>
        <SubscriptionProvider>
          <AppRoutes />
        </SubscriptionProvider>
      </AuthProvider>
    </BrowserRouter>
  );
}

export default App;
