// Isolated browser entry point for the real preparation component and API client.
import React, { useState } from 'react';
import { createRoot } from 'react-dom/client';
import { BodyCalibrationView } from '../../src/components/spokesperson/BodyCalibrationView';
import '../../src/app/globals.css';

localStorage.setItem('voxready_token', 'synthetic-body-browser-token');
function Fixture() {
  const [screen, setScreen] = useState('body');
  return <main className="canvas">
    {screen === 'body' ? <BodyCalibrationView setup={{
      sessionId: '11111111-1111-4111-8111-111111111111', scenarioId: 'reviewed-scenario', status: 'consented',
      questions: [], retentionPolicy: { version: '1.0', keep: 'full_recording', termDays: 30 },
      bodyCalibration: { contractVersion: 'body-reference-v1', required: true, enabled: true, noticeVersion: 'body-calibration-v1' },
    }} onBegin={() => setScreen('live')} onCancel={() => setScreen('catalog')} onReviewConsent={() => setScreen('consent')} /> : <h1>{screen === 'live' ? 'Entrevista iniciada' : screen === 'consent' ? 'Revisar consentimiento' : 'Catálogo'}</h1>}
  </main>;
}
createRoot(document.getElementById('root')!).render(<React.StrictMode><Fixture /></React.StrictMode>);
