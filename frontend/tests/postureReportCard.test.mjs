import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import vm from 'node:vm';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import ts from 'typescript';

const require = createRequire(import.meta.url);
function component(filename, imports = {}) {
  const source = readFileSync(new URL(`../src/components/spokesperson/${filename}.tsx`, import.meta.url), 'utf8');
  const compiled = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX, esModuleInterop: true } }).outputText;
  const module = { exports: {} };
  vm.runInNewContext(`(function(require,module,exports){${compiled}\n})`)(name => {
    if (name.endsWith('.module.css')) return new Proxy({}, { get: (_, key) => key });
    return imports[name] ?? require(name);
  }, module, module.exports);
  return module.exports[filename];
}
const PostureReportCard = component('PostureReportCard');
const partial = {
  score: 0, status: 'partial', summary: 'Se compararon los cambios sostenidos con tu referencia personal.',
  comparisonNote: 'El resultado corresponde a las zonas que pudieron evaluarse.',
  referenceId: 'private-reference-id', referenceRevision: 27, policyFingerprint: 'private-policy-hash',
  zones: [
    { key: 'head', label: 'Cabeza', status: 'evaluated', score: 0, reason: 'Se pudo comparar durante la entrevista.' },
    { key: 'shoulders', label: 'Hombros', status: 'excluded', score: null, reason: 'Elegiste dejar esta zona fuera de la evaluación.' },
    { key: 'torso', label: 'Tronco', status: 'unavailable', score: null, reason: 'No hubo información suficiente para evaluar esta zona.' },
  ],
};
const renderCard = posture => renderToStaticMarkup(React.createElement(PostureReportCard, { posture }));

test('posture card distinguishes evaluated zero, voluntary exclusion and unavailable zones', () => {
  const html = renderCard(partial);
  assert.match(html, /aria-label="Postura corporal"/);
  assert.match(html, /0 \/ 100/);
  assert.match(html, /Evaluada/);
  assert.match(html, /Excluida por ti/);
  assert.match(html, /No se pudo evaluar/);
  assert.match(html, /no reducen tu puntaje/);
  assert.doesNotMatch(html, /private-reference-id|private-policy-hash|27/);
});
test('missing body result is shown without a number or a critical score badge', () => {
  const html = renderCard({ ...partial, score: null, status: 'unavailable', zones: partial.zones.map(zone => ({ ...zone, score: null, status: 'unavailable' })) });
  assert.match(html, /No evaluable/);
  assert.match(html, /no se puntuaron/);
  assert.doesNotMatch(html, /Comparada con tu propia referencia/);
  assert.doesNotMatch(html, /\/ 100|Crítico|91%|85%/);
});
test('historical method is identified without inventing a personal posture score', () => {
  const html = renderCard(null);
  assert.match(html, /Método anterior/);
  assert.match(html, /no utiliza tu referencia corporal personal/);
  assert.doesNotMatch(html, /\/ 100|Evaluada|Excluida por ti/);
});

function renderFull(report, activeTab = 'metrics', posture = null) {
  const state = [report, false, 0, false, '', false, '', activeTab]; let index = 0;
  const FullVisumReportView = component('FullVisumReportView', {
    react: { ...React, useState: () => [state[index++], () => {}], useEffect: () => {} },
    '../../services/sessionService': { sessionService: {} },
    '../../services/postureReportModel': { getPostureReport: () => posture },
    './PostureReportCard': { PostureReportCard },
    './RecordingVideoPlayer': { RecordingVideoPlayer: () => null },
    './SpokespersonLoadingView': { SpokespersonLoadingView: () => null },
  });
  return renderToStaticMarkup(React.createElement(FullVisumReportView, { onNavigate() {}, sessionId: 's-report' }));
}
const report = { sessionId: 's-report', status: 'completed', overallScore: null, areaScores: [{ area: 'expression', value: null }], narrative: { strengths: [], improvements: [], crossSignal: '' }, metrics: { vision: { eyeContactPct: null, shoulderStabilityScore: null, handsVisiblePct: null, bodySwayStd: null } } };
test('full report preserves null scores and does not render example vision or audio values', () => {
  const html = renderFull(report, 'metrics', { ...partial, score: null });
  assert.match(html, /No evaluable/);
  assert.doesNotMatch(html, /85%|91%|0\.0040|130 WPM|60%|120<\/div>/);
  assert.doesNotMatch(html, /Balanceo Lateral/);
});
test('full report keeps real zero and does not invent a posture strength', () => {
  const html = renderFull({ ...report, overallScore: 0, areaScores: [{ area: 'expression', value: 0 }] }, 'visum', partial);
  assert.match(html, />0<\/div>/);
  assert.match(html, /0 \/ 100/);
  assert.doesNotMatch(html, /Demostró aplomo inicial|compostura ante las preguntas/);
});
test('turn with missing posture, gaze and hands stays explicitly unevaluable', () => {
  const html = renderFull({ ...report, dialogueTurns: [{ turnIndex: 1, baseSequenceNo: 1, turnKind: 'base', questionText: 'Pregunta', transcript: 'Respuesta', visionMetrics: { shoulderStabilityScore: null, eyeContactPct: null, handsVisiblePct: null, framesAnalyzed: 0 } }] }, 'transcript', partial);
  assert.match(html, /Postura:/);
  assert.match(html, /No evaluable/);
  assert.doesNotMatch(html, /85%|91%/);
});
