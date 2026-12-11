import test from 'node:test';
import assert from 'node:assert/strict';
import { getPostureReport } from '../src/services/postureReportModel.ts';

function continuity(score = 70) {
  return { referenceId: 'fixed-reference', referenceRevision: 2, policyFingerprint: 'policy-a',
    userExcludedZones: ['torso'], global: { bodyScore: score, status: 'partial', excludedZones: ['shoulders', 'torso'], zones: {
      head: { score, status: 'valid' }, shoulders: { score: null, status: 'unavailable', reason: 'out_of_frame' },
      torso: { score: null, status: 'unavailable', reason: 'user_excluded' },
    } } };
}
test('personal report distinguishes user exclusion from unavailable detection', () => {
  const model = getPostureReport({ bodyContinuity: continuity() });
  assert.equal(model.score, 70);
  assert.deepEqual(model.zones.map(zone => zone.status), ['evaluated', 'unavailable', 'excluded']);
  assert.equal(model.zones[1].label, 'Hombros');
  assert.match(model.zones[1].reason, /claridad/);
  assert.match(model.zones[2].reason, /Elegiste excluir/);
  assert.equal(model.referenceId, 'fixed-reference');
  assert.equal(model.policyFingerprint, 'policy-a');
});
test('actual zero is displayed as evaluated; null is not replaced by 0 or a demo score', () => {
  assert.equal(getPostureReport({ bodyContinuity: continuity(0) }).score, 0);
  const result = continuity(null); result.global.status = 'unavailable'; result.global.zones.head.status = 'unavailable';
  const model = getPostureReport({ bodyContinuity: result });
  assert.equal(model.score, null);
  assert.equal(model.status, 'unavailable');
  assert.equal(model.zones[0].score, null);
});
test('all unobserved zones do not produce a global score from an inconsistent payload', () => {
  const result = continuity(100); result.global.zones.head = { status: 'unavailable', score: null };
  assert.equal(getPostureReport({ bodyContinuity: result }).score, null);
});
test('root and nested continuity share the presentation; a legacy report stays legacy', () => {
  assert.deepEqual(getPostureReport({ metrics: { vision: { bodyContinuity: continuity() } } }), getPostureReport({ bodyContinuity: continuity() }));
  assert.equal(getPostureReport({ metrics: { vision: { shoulderStabilityScore: 91 } } }), null);
});
test('unmeasurable zones are not labeled as voluntarily excluded without explicit user exclusion', () => {
  const result = continuity(); delete result.userExcludedZones;
  assert.equal(getPostureReport({ bodyContinuity: result }).zones[2].status, 'unavailable');
});
test('opting out has a plain explanation and no invented posture score', () => {
  const result = continuity(null); result.global.reason = 'user_skipped'; result.global.status = 'unavailable';
  const model = getPostureReport({ bodyContinuity: result });
  assert.match(model.summary, /sin evaluación corporal/);
  assert.equal(model.score, null);
});
