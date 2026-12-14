import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import vm from 'node:vm';
import ts from 'typescript';
import * as postureModel from '../src/services/postureReportModel.ts';

const require = createRequire(import.meta.url);
const source = readFileSync(new URL('../src/services/sessionService.ts', import.meta.url), 'utf8');
const compiled = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.CommonJS } }).outputText;
function service(raw) {
  const compiledModule = { exports: {} };
  vm.runInNewContext(`(function(require,module,exports){${compiled}\n})`, { console })(name =>
    name === './apiClient' ? { apiFetch: async () => raw, isAccessError: () => false }
      : name === './postureReportModel' ? postureModel
        : name === './retentionPolicyRules' ? { describeRecordingAvailability: () => ({ available: false }), recordingUnavailableMessage: () => '' }
          : require(name), compiledModule, compiledModule.exports);
  return compiledModule.exports.sessionService;
}
const body = { global: { status: 'unavailable', bodyScore: null, zones: {} }, userExcludedZones: [] };
test('coach adapter preserves explicit nulls despite conflicting legacy aliases', async () => {
  const report = await service({ status: 'completed', sessionId: 'one', overallScore: null, bodyContinuity: body,
    puntuacion_global: { score_general: 100, score_comunicacion_no_verbal: 90 },
    areaScores: [{ area: 'expression', value: null }, { area: 'voice', value: 0 }],
    metrics: { vision: { shoulderStabilityScore: 91 } }, narrative: { strengths: [], improvements: [], crossSignal: '' } }).getCoachReport('one');
  assert.equal(report.globalScore, null);
  assert.equal(report.areas[0].score, null);
  assert.equal(report.areas[1].score, 0);
  assert.match(report.areas[0].criteria, /Postura: no evaluable/);
  assert.equal(report.goodAspects.length, 0);
  assert.equal(report.improveAspects.length, 0);
  assert.equal(report.crossSignalQuote, '');
  assert.equal(report.date, '');
  assert.equal(report.bodyContinuity, body);
});
test('missing results stay absent and observed zeros survive in full report', async () => {
  const report = await service({ status: 'completed', sessionId: 'one', overallScore: 0,
    areaScores: [{ area: 'expression', value: 0 }, { area: 'empathy', value: null }] }).getFullVisumReport('one');
  assert.equal(report.overallScore, 0);
  assert.equal(report.areaScores[0].value, 0);
  assert.equal(report.areaScores[1].value, null);
  assert.equal(report.narrative.strengths.length, 0);
});
test('a completed sparse report never creates sample scores or sample strengths', async () => {
  const report = await service({ status: 'completed', sessionId: 'one' }).getCoachReport('one');
  assert.equal(report.globalScore, null);
  assert.ok(report.areas.every(area => area.score === null));
  assert.ok(report.areas.every(area => !area.criteria.includes('91%')));
  assert.equal(report.goodAspects.length, 0);
});
test('full report prefers personal absence over incompatible legacy posture aliases', async () => {
  const report = await service({ status: 'completed', sessionId: 'one', bodyContinuity: body,
    metrics: { vision: { shoulderStabilityScore: 91, bodySwayStd: .01 } },
    metricsSummary: { shoulderStabilityScore: 88 },
    dialogueTurns: [{ turnIndex: 1, visionMetrics: { shoulderStabilityScore: 85, bodyContinuity: { bodyScore: null } } }],
  }).getFullVisumReport('one');
  assert.equal(report.metrics.vision.shoulderStabilityScore, null);
  assert.equal(report.metrics.vision.bodySwayStd, null);
  assert.equal(report.metricsSummary.shoulderStabilityScore, null);
  assert.equal(report.dialogueTurns[0].visionMetrics.shoulderStabilityScore, null);
});
