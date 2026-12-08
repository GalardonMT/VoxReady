import { test } from 'node:test';
import assert from 'node:assert/strict';
import { defaultLabelingFilters, labelingDateError, labelingListUrl, labelingResultRange, loadLabelingPage } from '../src/services/labelingQueueModel.ts';
import { hasLabelingReviewChanges } from '../src/services/labelingReviewModel.ts';

test('old queries stay compatible and new query values are encoded, omitting empty filters', () => {
  assert.equal(labelingListUrl('pending'), '/api/master/labeling-cases?status=pending&limit=10');
  const url = new URL(labelingListUrl('reviewed', { ...defaultLabelingFilters(), q: ' #22 & a/b ', page: 2, queueReason: 'critical', from: '2026-12-01', to: '2026-12-07', sort: 'score_asc' }), 'https://test.invalid');
  assert.equal(url.searchParams.get('q'), '#22 & a/b');
  assert.equal(url.searchParams.get('sort'), 'score_asc');
  assert.equal(url.searchParams.get('page'), '2');
  assert.equal(url.searchParams.get('queueReason'), 'critical');
  assert.equal(url.searchParams.get('from'), '2026-12-01');
  assert.equal(url.searchParams.get('to'), '2026-12-07');
  assert(!labelingListUrl('pending', defaultLabelingFilters()).includes('queueReason'));
  assert(labelingListUrl('pending', { limit: 1 }).endsWith('limit=1'));
});

test('calendar validation handles inverted, impossible, open and same-day ranges', () => {
  assert.equal(labelingDateError('', ''), null);
  assert.equal(labelingDateError('2026-12-01', ''), null);
  assert.equal(labelingDateError('', '2026-12-01'), null);
  assert.equal(labelingDateError('2026-12-01', '2026-12-01'), null);
  for (const [from, to] of [['2026-12-07', '2026-12-01'], ['2026-02-30', ''], ['', '2026-1-01'], ['', '9999-12-31']]) {
    assert(labelingDateError(from, to));
  }
});

const response = (page, total, items = []) => ({ page, total, items, limit: 10, totalPages: Math.ceil(total / 10), unfilteredTotal: total });

test('recover a disappeared last page once and return the current valid page', async () => {
  const calls = [];
  const result = await loadLabelingPage(async page => { calls.push(page); return response(page, 17); }, 3, new AbortController().signal);
  assert.deepEqual(calls, [3, 2]);
  assert.equal(result.page, 2);
});

test('zero results recover page one and a continuously moving queue stops retrying', async () => {
  const calls = [];
  const result = await loadLabelingPage(async page => { calls.push(page); return response(page, 0); }, 3, new AbortController().signal);
  assert.deepEqual(calls, [3, 1]);
  assert.equal(result.total, 0);
  let count = 0;
  await assert.rejects(loadLabelingPage(async page => response(page, ++count === 1 ? 17 : 0), 3, new AbortController().signal), /La cola cambió/);
  assert.equal(count, 2);
});

test('aborting during the first request prevents recovery and publishing that result', async () => {
  const controller = new AbortController();
  let calls = 0;
  await assert.rejects(loadLabelingPage(async page => { calls++; controller.abort(); return response(page, 0); }, 3, controller.signal), { name: 'AbortError' });
  assert.equal(calls, 1);
});

test('range labels use actual metadata and correctly handle an empty queue', () => {
  assert.equal(labelingResultRange(response(2, 23, Array(10))), '11–20 de 23');
  assert.equal(labelingResultRange(response(3, 23, Array(3))), '21–23 de 23');
  assert.equal(labelingResultRange(response(1, 0)), '0 casos');
});

test('dirty state ignores idempotency, tracks every field and clears when edits are undone', () => {
  const base = { overallComment: '', idempotencyKey: 'first', rubric: { a: { value: '75', comment: '' } }, metrics: { b: { value: '1', comment: '' } } };
  assert(!hasLabelingReviewChanges({ ...base, idempotencyKey: 'new' }, base));
  assert(hasLabelingReviewChanges({ ...base, overallComment: 'Edición' }, base));
  for (const group of ['rubric', 'metrics']) {
    const key = Object.keys(base[group])[0];
    for (const field of ['value', 'comment']) {
      const edited = structuredClone(base);
      edited[group][key][field] = 'Cambio';
      assert(hasLabelingReviewChanges(edited, base));
      edited[group][key][field] = base[group][key][field];
      assert(!hasLabelingReviewChanges(edited, base));
    }
  }
});
