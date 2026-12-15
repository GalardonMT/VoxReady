'use client';

import React, { useCallback, useState } from 'react';
import { ProtectedRoute } from '../../../components/auth/ProtectedRoute';
import { ActivityUsageView } from '../../../components/client-admin/ActivityUsageView';
import {
  ClientAdminHeader,
  type ClientAdminScreen,
} from '../../../components/client-admin/ClientAdminHeader';
import { ClientDashboard } from '../../../components/client-admin/ClientDashboard';
import { ClientScenariosView } from '../../../components/client-admin/ClientScenariosView';
import { SpokespersonListView } from '../../../components/client-admin/SpokespersonListView';
import { useWorkspaceHistory } from '../../../hooks/useWorkspaceHistory';

const CLIENT_ADMIN_SCREENS: ClientAdminScreen[] = ['a1', 'a2', 'a4', 'a5'];

function readInitialAdminScreen(): ClientAdminScreen {
  if (typeof window === 'undefined') return 'a1';
  const requested = new URLSearchParams(window.location.search).get('screen');
  if (requested && CLIENT_ADMIN_SCREENS.includes(requested as ClientAdminScreen)) {
    return requested as ClientAdminScreen;
  }
  return 'a1';
}

export default function AdminPage() {
  return (
    <ProtectedRoute allowedRoles={['client_admin']}>
      <AdminContent />
    </ProtectedRoute>
  );
}

function AdminContent() {
  const [adminScreen, setAdminScreen] = useState<ClientAdminScreen>(readInitialAdminScreen);

  const buildAdminUrl = useCallback((screen: ClientAdminScreen) => {
    const url = new URL(window.location.href);
    url.searchParams.set('screen', screen);
    return `${url.pathname}${url.search}`;
  }, []);

  const { pushScreen } = useWorkspaceHistory<ClientAdminScreen>({
    workspace: 'admin',
    homeScreen: 'a1',
    currentScreen: adminScreen,
    buildUrl: buildAdminUrl,
    onRestore: (screen) => {
      const next = CLIENT_ADMIN_SCREENS.includes(screen) ? screen : 'a1';
      setAdminScreen(next);
      window.scrollTo({ top: 0, behavior: 'smooth' });
    },
  });

  const handleAdminNavigate = (screen: ClientAdminScreen) => {
    pushScreen(screen);
    setAdminScreen(screen);
    window.scrollTo({ top: 0, behavior: 'smooth' });
  };

  return (
    <div className="platform-container">
      <ClientAdminHeader activeScreen={adminScreen} onNavigate={handleAdminNavigate} />

      <main className="canvas">
        {adminScreen === 'a1' && <ClientDashboard />}
        {adminScreen === 'a2' && <SpokespersonListView />}
        {adminScreen === 'a4' && <ClientScenariosView />}
        {adminScreen === 'a5' && <ActivityUsageView />}
      </main>
    </div>
  );
}
