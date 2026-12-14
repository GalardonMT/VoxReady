// Test-only entry point. No production route, credentials or backend is used.
import React from 'react';
import { createRoot } from 'react-dom/client';
import { LabelingQueueView } from '../../src/components/master/LabelingQueueView';
import { RecordingVideoPlayer } from '../../src/components/spokesperson/RecordingVideoPlayer';
import { ToastProvider } from '../../src/context/ToastContext';
import { ConfirmProvider } from '../../src/context/ConfirmContext';
import { I18nProvider } from '../../src/context/I18nContext';
import { MasterTopicEditorView } from '../../src/components/master/MasterTopicEditorView';
import { TopicCatalogView } from '../../src/components/master/TopicCatalogView';
import { MicrolessonManagerView } from '../../src/components/master/MicrolessonManagerView';
import { ClientManagerView } from '../../src/components/master/ClientManagerView';
import { ProgressView } from '../../src/components/spokesperson/ProgressView';
import { FullVisumReportView } from '../../src/components/spokesperson/FullVisumReportView';
import styles from '../../src/components/master/LabelingQueueView.module.css';
import '../../src/app/globals.css';

localStorage.setItem('voxready_token', 'synthetic-browser-test-token');
const target = new URLSearchParams(location.search).get('target');
if (target) sessionStorage.setItem('voxready_labeling_case_target', target);
const playerOnly = new URLSearchParams(location.search).get('player');
const topicEditor = new URLSearchParams(location.search).get('topicEditor');
const topicCatalog = new URLSearchParams(location.search).has('topicCatalog');
const microEditor = new URLSearchParams(location.search).has('microEditor');
const clientEditor = new URLSearchParams(location.search).has('clientEditor');
const progressEditor = new URLSearchParams(location.search).has('progressEditor');
const fullReportSource = new URLSearchParams(location.search).get('fullReportSource');
createRoot(document.getElementById('root')!).render(
  <React.StrictMode><ToastProvider><ConfirmProvider>{fullReportSource ? <main className="canvas"><FullVisumReportView sessionId="session-1" returnScreen={fullReportSource === 'history' ? 'u7' : 'u6'} onNavigate={(screen, extra) => { document.getElementById('root')?.setAttribute('data-navigation', `${screen}:${extra ?? ''}`); }} /></main> : clientEditor ? <I18nProvider><main className="canvas"><ClientManagerView /></main></I18nProvider> : progressEditor ? <I18nProvider><main className="canvas"><ProgressView onNavigate={() => {}} onReviewScenario={() => {}} /></main></I18nProvider> : topicCatalog ? <I18nProvider><main className="canvas"><TopicCatalogView onEdit={() => {}} /></main></I18nProvider> : microEditor ? <main className="canvas"><MicrolessonManagerView /></main> : topicEditor ? <I18nProvider><main className="canvas">
    <MasterTopicEditorView topicId={topicEditor === 'new' ? null : topicEditor} onBack={() => {}} onCreated={() => {}} />
  </main></I18nProvider> : playerOnly ? <main className="canvas">
    <RecordingVideoPlayer src="https://recording.test.invalid/review-demo.webm" expectedDuration={3}
      initialPosition={playerOnly === 'resume' ? 1 : 0} autoPlay={playerOnly === 'auto'} />
    <label>Campo ajeno al reproductor<input aria-label="Campo ajeno al reproductor" /></label>
    <button type="button">Acción ajena al reproductor</button>
  </main> : <main className={`canvas ${styles.labelingCanvas}`}><LabelingQueueView /></main>}</ConfirmProvider></ToastProvider></React.StrictMode>,
);
