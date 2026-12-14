import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import vm from 'node:vm';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import ts from 'typescript';
import { es } from '../src/locales/es.ts';
import * as progressModel from '../src/services/progressModel.ts';

const require = createRequire(import.meta.url);
const empty = () => null;
function load(name, mocks = {}) {
  const source = readFileSync(new URL(`../src/components/spokesperson/${name}.tsx`, import.meta.url), 'utf8');
  const compiled = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX, esModuleInterop: true } }).outputText;
  const module = { exports: {} };
  const imports = {
    react: React,
    '../../context/I18nContext': { useI18n: () => ({ t: es }) },
    '../../services/sessionService': { sessionService: {} },
    '../../services/progressService': {},
    '../../services/microlessonService': {},
    '../../services/sessionFlowService': {},
    '../../services/progressModel': progressModel,
    '../../services/postureReportModel': { getPostureReport: report => report.bodyContinuity || null },
    '../../services/retentionPolicyRules': { describeRecordingAvailability: () => ({ available: false, message: 'Grabación no disponible' }) },
    './PostureReportCard': { PostureReportCard: ({ posture }) => React.createElement('section', { 'aria-label': 'Tu postura' }, posture ? 'Referencia personal' : 'Método anterior') },
    '../common/DownloadReportButton': { DownloadReportButton: empty },
    './RecordingVideoPlayer': { RecordingVideoPlayer: empty },
    './SpokespersonLoadingView': { SpokespersonLoadingView: empty },
    ...mocks,
  };
  vm.runInNewContext(`(function(require,module,exports){${compiled}\n})`, {})(name => imports[name] ?? require(name), module, module.exports);
  return module.exports;
}
function coachMarkup(report) {
  let index = 0;
  const states = [false, report, false, '', 0, '', false, ''];
  const { CoachReportView } = load('CoachReportView', { react: { ...React, useState() { return [states[index++], () => {}]; }, useEffect() {} } });
  return renderToStaticMarkup(React.createElement(CoachReportView, { sessionId: 'example', onNavigate() {} }));
}
test('coach preserves unavailable scores and empty narrative without demonstration values', () => {
  const html = coachMarkup({ sessionId: 'example', scenarioName: 'Práctica', globalScore: null,
    goodAspects: [], improveAspects: [], crossSignalQuote: '', areas: Array.from({ length: 4 }, () => ({ score: null })), bodyContinuity: {} });
  assert.match(html, /No evaluable/);
  assert.match(html, /No hay fortalezas registradas/);
  assert.match(html, /Referencia personal/);
  assert.doesNotMatch(html, /Estabilidad: 91|128 WPM|Sobresaliente|NaN|null%|undefined/);
  assert.doesNotMatch(html, /Tu contacto visual|postura corporal reforzó/);
});
test('coach shows an observed zero as zero rather than replacing it', () => {
  const html = coachMarkup({ sessionId: 'example', scenarioName: 'Práctica', globalScore: 0,
    goodAspects: [], improveAspects: [], areas: Array.from({ length: 4 }, () => ({ score: 0 })) });
  assert.match(html, />0<\/div>/);
  assert.match(html, /0 \/ 100/);
  assert.doesNotMatch(html, /No evaluable/);
});

function progressMarkup(contexts) {
  const { ProgressSummary } = load('ProgressView');
  const progress = { lastN: 2, sessionsCount: 2,
    trendSessions: contexts.map((context, i) => ({ sessionId: String(i), label: `S${i}`, scenarioTitle: 'Práctica', completedAt: '2026-12-11T12:00:00Z', overallScore: 80, ...context })),
    areas: [{ areaKey: 'expression', current: 80, change: 10, values: [70, 80] }], recentSessions: [] };
  return renderToStaticMarkup(React.createElement(ProgressSummary, { progress, loading: false, error: '', onRetry: async () => {} }));
}
for (const contexts of [[{}, {}], [{ scoringMethod: 'legacy' }, { scoringMethod: 'personal', scoringComparisonKey: 'a' }], [{ scoringMethod: 'personal', scoringComparisonKey: 'a' }, { scoringMethod: 'personal', scoringComparisonKey: 'b' }]]) {
  test(`progress does not connect or rate changes across incomparable sessions: ${JSON.stringify(contexts)}`, () => {
    const html = progressMarkup(contexts);
    assert.doesNotMatch(html, /<polyline|▲ \+10/);
    assert.match(html, /no tienen una evaluación directamente comparable/);
    assert.match(html, /<circle/);
  });
}
test('progress connects personal sessions only with matching comparison identity', () => {
  const html = progressMarkup([{ scoringMethod: 'personal', scoringComparisonKey: 'a' }, { scoringMethod: 'personal', scoringComparisonKey: 'a' }]);
  assert.match(html, /<polyline/);
  assert.match(html, /▲ \+10/);
});
