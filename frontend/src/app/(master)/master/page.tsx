'use client';

import { useConfirm } from '../../../context/ConfirmContext';

import React, { useState } from 'react';
import { useRouter } from 'next/navigation';
import { MasterDashboard, MasterScreen } from '../../../components/master/MasterDashboard';
import { RubricEditorView } from '../../../components/master/RubricEditorView';
import { LabelingQueueView } from '../../../components/master/LabelingQueueView';
import { TopicCatalogView } from '../../../components/master/TopicCatalogView';
import { MasterTopicEditorView } from '../../../components/master/MasterTopicEditorView';
import { MicrolessonManagerView } from '../../../components/master/MicrolessonManagerView';
import { MetricsEditorView } from '../../../components/master/MetricsEditorView';
import { UsersManagerView } from '../../../components/master/UsersManagerView';
import { DeletionRequestsView } from '../../../components/master/DeletionRequestsView';
import { useI18n } from '../../../context/I18nContext';
import { useAuth } from '../../../context/AuthContext';
import { ProtectedRoute } from '../../../components/auth/ProtectedRoute';
import { PlatformHeader } from '../../../components/common/PlatformHeader';
import { MasterNavigation } from '../../../components/master/MasterNavigation';
import labelingStyles from '../../../components/master/LabelingQueueView.module.css';
import { useWorkspaceHistory } from '../../../hooks/useWorkspaceHistory';

interface MasterHistoryMeta {
  selectedTopicId?: string | null;
}

export default function MasterPage() {
  return (
    <ProtectedRoute allowedRoles={['master_config']}>
      <MasterContent />
    </ProtectedRoute>
  );
}

function MasterContent() {
  const confirmAction = useConfirm();
  const router = useRouter();
  const { user, logout } = useAuth();
  const [masterScreen, setMasterScreen] = useState<MasterScreen>('m1');
  const [metricsVisited, setMetricsVisited] = useState(false);
  const [rubricDirty, setRubricDirty] = useState(false);
  const [selectedTopicId, setSelectedTopicId] = useState<string | null>(null);
  const { t } = useI18n();
  const labelingUiEnabled = process.env.NEXT_PUBLIC_LABELING_UI_ENABLED !== 'false';

  const applyMasterScreen = (screen: MasterScreen, topicId?: string | null) => {
    if (screen !== 'm2') setRubricDirty(false);
    if (screen === 'm7') setMetricsVisited(true);
    if (topicId !== undefined) setSelectedTopicId(topicId);
    setMasterScreen(screen);
    window.scrollTo({ top: 0, behavior: 'smooth' });
  };

  const { pushScreen } = useWorkspaceHistory<MasterScreen, MasterHistoryMeta>({
    workspace: 'master',
    homeScreen: 'm1',
    currentScreen: masterScreen,
    currentMeta: { selectedTopicId },
    onBeforePop: (targetScreen, targetMeta) => {
      if (masterScreen === 'm2' && targetScreen !== 'm2' && rubricDirty) {
        void confirmAction('Hay cambios de rúbrica sin guardar. ¿Salir del editor?').then((confirmed) => {
          if (confirmed) {
            pushScreen(targetScreen, targetMeta);
            applyMasterScreen(targetScreen, targetMeta?.selectedTopicId);
          }
        });
        return false;
      }
      return true;
    },
    onRestore: (screen, meta) => {
      applyMasterScreen(screen, meta?.selectedTopicId);
    },
  });

  if (!user) return null; // guaranteed by ProtectedRoute

  const handleMasterNavigate = async (screen: MasterScreen, topicId?: string | null) => {
    if (masterScreen === 'm2' && screen !== 'm2' && rubricDirty &&
        !await confirmAction('Hay cambios de rúbrica sin guardar. ¿Salir del editor?')) return;
    const nextTopicId = topicId !== undefined ? topicId : selectedTopicId;
    pushScreen(screen, { selectedTopicId: nextTopicId });
    applyMasterScreen(screen, topicId);
  };

  return (
    <div className="platform-container">
      <PlatformHeader
        badge="Configurador maestro"
        navigationLabel="Navegación del configurador maestro"
        navigation={<MasterNavigation activeScreen={masterScreen} labelingEnabled={labelingUiEnabled} onNavigate={handleMasterNavigate} />}
        user={user}
        roleLabel={t.roles[user.role]}
        onHome={() => handleMasterNavigate('m1')}
        onLogout={async () => {
          if (rubricDirty && !await confirmAction('Hay cambios de rúbrica sin guardar. ¿Cerrar sesión?')) return;
          logout();
          router.push('/login');
        }}
      />

      <main className={labelingUiEnabled && masterScreen === 'm3' ? `canvas ${labelingStyles.labelingCanvas}` : 'canvas'}>
        {masterScreen === 'm1' && <MasterDashboard onNavigate={handleMasterNavigate} labelingEnabled={labelingUiEnabled} />}
        {masterScreen === 'm2' && <RubricEditorView onNavigate={handleMasterNavigate} onDirtyChange={setRubricDirty} />}
        {metricsVisited && <div hidden={masterScreen !== 'm7'}><MetricsEditorView onNavigate={handleMasterNavigate} /></div>}
        {labelingUiEnabled && masterScreen === 'm3' && <LabelingQueueView onNavigate={handleMasterNavigate} />}
        {masterScreen === 'm4' && <TopicCatalogView onEdit={id => { void handleMasterNavigate('m5', id); }} />}
        {masterScreen === 'm5' && <MasterTopicEditorView key={`${user.userId}:${selectedTopicId || 'new'}`} topicId={selectedTopicId}
          onCreated={setSelectedTopicId} onBack={() => handleMasterNavigate('m4')} />}
        {masterScreen === 'm6' && <MicrolessonManagerView />}
        {masterScreen === 'm8' && <UsersManagerView />}
        {masterScreen === 'm9' && <DeletionRequestsView />}
      </main>
    </div>
  );
}
