'use client';

import React, { useRef, useState } from 'react';
import { useRouter } from 'next/navigation';
import { HomePracticeView, VoceroScreen } from '../../../components/spokesperson/HomePracticeView';
import { ScenarioCatalog } from '../../../components/spokesperson/ScenarioCatalog';
import { TechConsentView } from '../../../components/spokesperson/TechConsentView';
import { LiveSessionView } from '../../../components/spokesperson/LiveSessionView';
import { AnalyzingView } from '../../../components/spokesperson/AnalyzingView';
import { CoachReportView } from '../../../components/spokesperson/CoachReportView';
import { FullVisumReportView } from '../../../components/spokesperson/FullVisumReportView';
import { ProgressView } from '../../../components/spokesperson/ProgressView';
import { LessonView } from '../../../components/spokesperson/LessonView';
import { PrivacyDataView } from '../../../components/spokesperson/PrivacyDataView';
import { CancelExerciseModal } from '../../../components/spokesperson/CancelExerciseModal';
import { useAuth } from '../../../context/AuthContext';
import { ProtectedRoute } from '../../../components/auth/ProtectedRoute';
import { sessionFlowService, type SessionSetup } from '../../../services/sessionFlowService';
import { useToast } from '../../../context/ToastContext';
import { BookOpen, ChartNoAxesCombined, ClipboardList, House, Shield } from 'lucide-react';
import { PlatformHeader } from '../../../components/common/PlatformHeader';
import { SectionNavigation, type SectionNavigationItem } from '../../../components/common/SectionNavigation';

export default function SpokespersonPage() {
  const { user } = useAuth();
  return (
    <ProtectedRoute allowedRoles={['spokesperson']}>
      <SpokespersonContent key={`${user?.userId ?? ''}:${user?.clientId ?? ''}`} />
    </ProtectedRoute>
  );
}

function SpokespersonContent() {
  const router = useRouter();
  const { user, logout } = useAuth();
  const showToast = useToast();
  const cancelPending = useRef(false);

  const [voceroScreen, setVoceroScreen] = useState<VoceroScreen>('u1');
  const [selectedLesson, setSelectedLesson] = useState<string>('');
  const [lessonReturnScreen, setLessonReturnScreen] = useState<VoceroScreen>('u1');
  const [practiceEntry, setPracticeEntry] = useState<{
    scenarioId: string; scheduleId?: string; userId: string; clientId: string | null;
  } | null>(null);
  const [activeSessionId, setActiveSessionId] = useState<string>('session-crisis-001');
  const [activeScenarioId, setActiveScenarioId] = useState<string>('crisis-voceria-01');

  // Estado para interceptar salidas accidentales durante la ejercitación
  const [pendingNav, setPendingNav] = useState<{
    type: 'screen' | 'logout';
    screen?: VoceroScreen;
    extra?: string;
  } | null>(null);

  const [selectedSession, setSelectedSession] = useState<{
    setup: SessionSetup;
    userId: string;
    clientId: string | null;
  } | null>(null);

  const activeSession =
    selectedSession &&
    selectedSession.userId === user?.userId &&
    selectedSession.clientId === user?.clientId
      ? selectedSession.setup
      : null;

  if (!user) return null; // guaranteed by ProtectedRoute
  const entry = practiceEntry?.userId === user.userId && practiceEntry.clientId === user.clientId ? practiceEntry : null;

  const handleVoceroNavigate = (screen: VoceroScreen, extra?: string) => {
    if (screen === 'lesson') {
      if (voceroScreen !== 'lesson') setLessonReturnScreen(voceroScreen);
      setSelectedLesson(extra ?? '');
    }
    if (screen === 'u2') setPracticeEntry(extra
      ? { scenarioId: extra, userId: user.userId, clientId: user.clientId } : null);
    if (extra && (screen === 'u8' || screen === 'u6')) {
      setActiveSessionId(extra);
    }
    if (screen === 'u3') {
      if (extra) setActiveScenarioId(extra);
      if (!selectedSession) {
        const newSession = typeof crypto !== 'undefined' && crypto.randomUUID ? crypto.randomUUID() : `session-${Date.now()}`;
        setActiveSessionId(newSession);
      }
    }
    setVoceroScreen(screen);
    window.scrollTo({ top: 0, behavior: 'smooth' });
  };

  const cancelCurrentSession = async (): Promise<boolean> => {
    if (cancelPending.current) return false;
    const sessionId = activeSession?.sessionId;
    if (!sessionId) {
      showToast('No se encontró la sesión que se quiere cancelar.', 'error');
      return false;
    }
    cancelPending.current = true;
    try {
      await sessionFlowService.cancelSession(sessionId);
      setSelectedSession(null);
      return true;
    } catch (cause) {
      showToast(cause instanceof Error ? cause.message : 'No se pudo cancelar la sesión.', 'error');
      return false;
    } finally {
      cancelPending.current = false;
    }
  };

  const handleCancelPractice = async (): Promise<boolean> => {
    if (!(await cancelCurrentSession())) return false;
    handleVoceroNavigate('u2');
    return true;
  };

  // Interceptar navegación desde cabecera mientras exista una sesión abierta.
  const handleHeaderNavigate = (screen: VoceroScreen, extra?: string) => {
    if (voceroScreen === 'u3' || voceroScreen === 'u4') {
      setPendingNav({ type: 'screen', screen, extra });
      return;
    }
    handleVoceroNavigate(screen, extra);
  };

  const handleHeaderLogout = () => {
    if (voceroScreen === 'u3' || voceroScreen === 'u4') {
      setPendingNav({ type: 'logout' });
      return;
    }
    logout();
    router.push('/login');
  };

  // Registrar la cancelación antes de abandonar la pantalla.
  const handleConfirmPendingNav = async () => {
    const nav = pendingNav;
    if (!nav || !(await cancelCurrentSession())) return;
    setPendingNav(null);

    if (nav?.type === 'logout') {
      logout();
      router.push('/login');
    } else if (nav?.type === 'screen' && nav.screen) {
      handleVoceroNavigate(nav.screen, nav.extra);
    }
  };

  const handleSessionSelected = (setup: SessionSetup) => {
    setSelectedSession({ setup, userId: user.userId, clientId: user.clientId });
    setActiveSessionId(setup.sessionId);
    setActiveScenarioId(setup.scenarioId);
    setVoceroScreen('u3');
    window.scrollTo({ top: 0, behavior: 'smooth' });
  };

  const voceroNavItems: SectionNavigationItem<VoceroScreen>[] = [
    { id: 'u1', label: 'Inicio', icon: House },
    { id: 'u2', label: 'Catálogo', icon: ClipboardList },
    { id: 'u7', label: 'Mi Progreso', icon: ChartNoAxesCombined },
    { id: 'lesson', label: 'Microlecciones', icon: BookOpen },
    { id: 'u9', label: 'Privacidad', icon: Shield }
  ];

  return (
    <div className="platform-container">
      <PlatformHeader
        navigationLabel="Navegación del vocero"
        navigation={<SectionNavigation items={voceroNavItems} activeScreen={voceroScreen} onNavigate={handleHeaderNavigate} />}
        user={user}
        roleLabel="Vocero"
        onHome={() => handleHeaderNavigate('u1')}
        onLogout={handleHeaderLogout}
      />

      <main className="canvas">
        {voceroScreen === 'u1' && <HomePracticeView key={`${user.userId}:${user.clientId}`} onNavigate={handleVoceroNavigate} />}
        {voceroScreen === 'u2' && (
          <ScenarioCatalog
            key={`${user.userId}:${user.clientId}:${entry?.scenarioId ?? ''}:${entry?.scheduleId ?? ''}`}
            initialScenarioId={entry?.scenarioId}
            scheduleId={entry?.scheduleId}
            onNavigate={handleVoceroNavigate}
            onSelected={handleSessionSelected}
          />
        )}
        {voceroScreen === 'u3' && (
          <TechConsentView
            setup={activeSession ?? undefined}
            onNavigate={handleVoceroNavigate}
            onCancel={handleCancelPractice}
            onBegin={() => {
              if (activeSession) {
                setSelectedSession({
                  setup: { ...activeSession, status: 'consented' },
                  userId: user.userId,
                  clientId: user.clientId
                });
              }
              setVoceroScreen('u4');
            }}
          />
        )}
        {voceroScreen === 'u4' && (
          <LiveSessionView
            onNavigate={handleVoceroNavigate}
            sessionId={activeSessionId}
            scenarioId={activeScenarioId}
            setup={activeSession ?? undefined}
            onSessionComplete={(sId) => setActiveSessionId(sId)}
            onCancel={handleCancelPractice}
          />
        )}
        {voceroScreen === 'u5' && (
          <AnalyzingView
            onNavigate={handleVoceroNavigate}
            sessionId={activeSessionId}
          />
        )}
        {voceroScreen === 'u6' && (
          <CoachReportView
            key={activeSessionId}
            onNavigate={handleVoceroNavigate}
            sessionId={activeSessionId}
          />
        )}
        {voceroScreen === 'u8' && (
          <FullVisumReportView
            key={activeSessionId}
            onNavigate={handleVoceroNavigate}
            sessionId={activeSessionId}
          />
        )}
        {voceroScreen === 'u7' && (
          <ProgressView
            onNavigate={handleVoceroNavigate}
            onReviewScenario={(item) => {
              if (item.status !== 'scheduled' || !item.scenario?.available) return;
              setPracticeEntry({ scenarioId: item.scenario.id, scheduleId: item.id, userId: user.userId, clientId: user.clientId });
              setVoceroScreen('u2');
              window.scrollTo({ top: 0, behavior: 'smooth' });
            }}
          />
        )}
        {voceroScreen === 'lesson' && (
          <LessonView key={selectedLesson || 'catalog'} lessonReference={selectedLesson || undefined} onBack={() => handleVoceroNavigate(lessonReturnScreen)}
            onPracticeScenario={(scenarioId) => handleVoceroNavigate('u2', scenarioId)} />
        )}
        {voceroScreen === 'u9' && (
          <PrivacyDataView key={`${user.userId}:${user.clientId}`} />
        )}
      </main>

      {/* Modal de confirmación al intentar salir o cambiar de pestaña durante la ejercitación */}
      <CancelExerciseModal
        isOpen={pendingNav !== null}
        reason="nav_leave"
        title={voceroScreen === 'u3' ? '¿Salir y cancelar la práctica?' : undefined}
        description={voceroScreen === 'u3' ? 'La sesión ya fue creada. Si sales ahora, quedará registrada como cancelada.' : undefined}
        onContinue={() => setPendingNav(null)}
        onConfirmCancel={handleConfirmPendingNav}
      />
    </div>
  );
}
