import test from 'node:test';
import assert from 'node:assert/strict';
import {
  BASELINE_POSTURE_GROUPS,
  BASELINE_STATIC_SECONDS,
  BASELINE_TOTAL_SECONDS,
  describeReportBaselineMode,
  formatBaselineZoneLabel,
  getBaselineRecordingStage,
  resolveExcludedZonesFromGroups,
} from '../src/services/bodyBaselineModel.ts';

test('recording stage transitions cleanly from comfortable pose to speaking answer', () => {
  const start = getBaselineRecordingStage(0);
  assert.equal(start.phase, 'static');
  assert.equal(start.canFinishEarly, false);
  assert.equal(start.remainingPhaseSec, BASELINE_STATIC_SECONDS);

  const speakingEarly = getBaselineRecordingStage(8);
  assert.equal(speakingEarly.phase, 'speaking');
  assert.equal(speakingEarly.canFinishEarly, false);

  const speakingReadyToFinish = getBaselineRecordingStage(18);
  assert.equal(speakingReadyToFinish.phase, 'speaking');
  assert.equal(speakingReadyToFinish.canFinishEarly, true);

  const end = getBaselineRecordingStage(BASELINE_TOTAL_SECONDS + 5);
  assert.equal(end.remainingTotalSec, 0);
  assert.equal(end.progressPct, 100);
});

test('describeReportBaselineMode distinguishes personal baseline, skipped, and standard', () => {
  const personal = describeReportBaselineMode({
    mode: 'personal_baseline',
    status: 'ready',
    visibleZones: ['head', 'shoulders', 'torso'],
    excludedZones: ['hands'],
    personalizedPostureScore: 88.5,
    observations: ['Postura estable.'],
    excludedNotice: 'Manos excluidas sin penalización.',
  });
  assert.equal(personal.isPersonal, true);
  assert.deepEqual(personal.visibleZones, [
    'Cabeza y mirada',
    'Hombros y apertura',
    'Tronco y postura',
  ]);
  assert.deepEqual(personal.excludedZones, ['Manos y gestos']);
  assert.equal(formatBaselineZoneLabel('shoulders'), 'Hombros y apertura');

  const skipped = describeReportBaselineMode({ mode: 'standard', status: 'skipped' });
  assert.equal(skipped.isPersonal, false);
  assert.match(skipped.summaryText, /Omitiste la calibración/i);

  const standard = describeReportBaselineMode(null);
  assert.equal(standard.isPersonal, false);
  assert.match(standard.badgeLabel, /estándar/i);
});

test('resolveExcludedZonesFromGroups maps step-2 posture cards to canonical backend zones', () => {
  assert.equal(BASELINE_POSTURE_GROUPS.length, 3);
  assert.deepEqual(resolveExcludedZonesFromGroups([]), []);
  assert.deepEqual(resolveExcludedZonesFromGroups(['hands']), ['hands']);
  assert.deepEqual(resolveExcludedZonesFromGroups(['shoulders_torso']), ['shoulders', 'torso']);
  assert.deepEqual(
    resolveExcludedZonesFromGroups(['hands', 'shoulders_torso']),
    ['shoulders', 'torso', 'hands'],
  );
  assert.deepEqual(
    resolveExcludedZonesFromGroups(['head', 'shoulders_torso', 'hands']),
    ['head', 'shoulders', 'torso', 'hands'],
  );
});
