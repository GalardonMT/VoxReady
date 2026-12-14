// Isolated browser entry point for the real spokesperson report views.
import React from 'react';
import { createRoot } from 'react-dom/client';
import { I18nProvider } from '../../src/context/I18nContext';
import { CoachReportView } from '../../src/components/spokesperson/CoachReportView';
import { FullVisumReportView } from '../../src/components/spokesperson/FullVisumReportView';
import '../../src/app/globals.css';

localStorage.setItem('voxready_token', 'synthetic-report-browser-token');
const view = new URLSearchParams(location.search).get('view');
createRoot(document.getElementById('root')!).render(
  <I18nProvider><main className="canvas">
    {view === 'coach'
      ? <CoachReportView sessionId="synthetic-report" onNavigate={() => {}} />
      : <FullVisumReportView sessionId="synthetic-report" onNavigate={() => {}} />}
  </main></I18nProvider>
);
