// Test-only entry point. No production route, credentials or backend is used.
import React from 'react';
import { createRoot } from 'react-dom/client';
import { LabelingQueueView } from '../../src/components/master/LabelingQueueView';
import { RecordingVideoPlayer } from '../../src/components/spokesperson/RecordingVideoPlayer';
import { ToastProvider } from '../../src/context/ToastContext';
import { ConfirmProvider } from '../../src/context/ConfirmContext';
import styles from '../../src/components/master/LabelingQueueView.module.css';
import '../../src/app/globals.css';

localStorage.setItem('voxready_token', 'synthetic-browser-test-token');
const target = new URLSearchParams(location.search).get('target');
if (target) sessionStorage.setItem('voxready_labeling_case_target', target);
const playerOnly = new URLSearchParams(location.search).get('player');
createRoot(document.getElementById('root')!).render(
  <React.StrictMode><ToastProvider><ConfirmProvider>{playerOnly ? <main className="canvas">
    <RecordingVideoPlayer src="https://recording.test.invalid/review-demo.webm" expectedDuration={3}
      initialPosition={playerOnly === 'resume' ? 1 : 0} autoPlay={playerOnly === 'auto'} />
    <label>Campo ajeno al reproductor<input aria-label="Campo ajeno al reproductor" /></label>
    <button type="button">Acción ajena al reproductor</button>
  </main> : <main className={`canvas ${styles.labelingCanvas}`}><LabelingQueueView /></main>}</ConfirmProvider></ToastProvider></React.StrictMode>,
);
