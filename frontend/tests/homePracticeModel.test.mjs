import { test } from 'node:test';
import assert from 'node:assert/strict';
import { recentDistinctScenarios, truncateScenarioDescription, weakestArea } from '../src/services/homePracticeModel.ts';

const session = (scenarioId, createdAt) => ({
  sessionId: `${scenarioId}-${createdAt}`,
  scenarioId,
  scenarioTitle: scenarioId,
  createdAt,
  status: 'completed',
  overallScore: 80,
  hasReport: true,
});

test('recent scenario descriptions show up to 250 characters before the ellipsis', () => {
  assert.equal(truncateScenarioDescription('a'.repeat(250)), 'a'.repeat(250));
  assert.equal(truncateScenarioDescription('a'.repeat(251)), `${'a'.repeat(250)}...`);
});

test('home shows the two most recently practiced distinct scenarios', () => {
  const history = [
    session('a', '2026-11-01T10:00:00Z'),
    session('b', '2026-11-02T10:00:00Z'),
    session('a', '2026-11-04T10:00:00Z'),
    session('a', '2026-11-03T10:00:00Z'),
    session('c', '2026-10-01T10:00:00Z'),
  ];
  assert.deepEqual(recentDistinctScenarios(history).map(item => item.scenarioId), ['a', 'b']);
  assert.equal(recentDistinctScenarios(history)[0].createdAt, '2026-11-04T10:00:00Z');
  assert.equal(history[0].scenarioId, 'a');
});

test('home handles no practices, one scenario and invalid dates', () => {
  assert.deepEqual(recentDistinctScenarios([]), []);
  assert.deepEqual(recentDistinctScenarios([
    session('a', 'invalid'),
    session('a', '2026-11-03T10:00:00Z'),
  ]).map(item => item.scenarioId), ['a']);
});

test('completion time takes priority over session creation time', () => {
  const earlierStartLaterFinish = {
    ...session('a', '2026-11-01T10:00:00Z'),
    practicedAt: '2026-11-04T10:00:00Z',
  };
  const laterStartEarlierFinish = {
    ...session('b', '2026-11-03T10:00:00Z'),
    practicedAt: '2026-11-03T11:00:00Z',
  };
  assert.deepEqual(
    recentDistinctScenarios([laterStartEarlierFinish, earlierStartLaterFinish]).map(item => item.scenarioId),
    ['a', 'b'],
  );
});

test('area to improve uses the lowest real score', () => {
  assert.equal(weakestArea([
    { areaKey: 'voice', current: 70, change: null, values: [] },
    { areaKey: 'empathy', current: 40, change: null, values: [] },
    { areaKey: 'coherence', current: null, change: null, values: [] },
  ])?.areaKey, 'empathy');
  assert.equal(weakestArea([{ areaKey: 'voice', current: null, change: null, values: [] }]), null);
});
