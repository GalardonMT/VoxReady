import test from 'node:test';
import assert from 'node:assert/strict';
import { captureBodySamples, bodyCapturePlan, captureWait, BODY_SPEECH_TEXT } from '../src/services/bodyCapture.ts';

function runtime(overrides = {}) {
  let time = 0;
  const progress = [];
  return { progress, options: { signal: new AbortController().signal,
    now: () => time, wait: async ms => { time += Math.max(0, ms); }, isHidden: () => false,
    frame: async () => 'jpeg-in-memory', onProgress: item => progress.push(item), ...overrides } };
}
for (const [purpose, count, total] of [['calibration', 70, 35], ['recheck', 50, 25]]) {
  test(`${purpose} captures actual half-second slots with separate comfortable and spoken phases`, async () => {
    const { options, progress } = runtime();
    const samples = await captureBodySamples({ ...options, purpose });
    assert.equal(samples.length, count);
    assert.deepEqual(samples.map(item => item.timestampMs), Array.from({ length: count }, (_, i) => i * 500));
    assert.ok(samples.slice(0, 20).every(item => item.phase === 'comfortable'));
    assert.ok(samples.slice(20).every(item => item.phase === 'speaking'));
    assert.equal(progress[0].remaining, 10);
    assert.equal(progress[20].remaining, total - 10);
    assert.deepEqual(bodyCapturePlan(purpose), { comfortableSeconds: 10, totalSeconds: total });
  });
}
test('capture fails before accepting a late or hidden frame', async () => {
  let calls = 0;
  const late = runtime({ frame: async () => { calls++; }, now: () => 0, wait: async () => {}, isHidden: () => true });
  await assert.rejects(captureBodySamples({ ...late.options, purpose: 'recheck' }), /pestaña visible/);
  assert.equal(calls, 0);
  let time = 0;
  const delayed = runtime({ now: () => time, wait: async ms => { time += Math.max(0, ms) + 200; } });
  await assert.rejects(captureBodySamples({ ...delayed.options, purpose: 'recheck' }), /ritmo/);
});
test('abort while reading a frame prevents further capture and progress', async () => {
  const controller = new AbortController(); let calls = 0;
  const { options, progress } = runtime({ signal: controller.signal, frame: async () => { calls++; controller.abort(); return 'jpeg'; } });
  await assert.rejects(captureBodySamples({ ...options, purpose: 'recheck' }), { name: 'AbortError' });
  assert.equal(calls, 1); assert.equal(progress.length, 1);
});
test('capture wait can be cancelled without leaving a timer', async () => {
  const controller = new AbortController();
  const waiting = captureWait(10000, controller.signal); controller.abort();
  await assert.rejects(waiting, { name: 'AbortError' });
});
test('spoken prompt has a short readable length and no required physical gestures', () => {
  assert.ok(BODY_SPEECH_TEXT.split(/\s+/).length >= 30 && BODY_SPEECH_TEXT.split(/\s+/).length <= 40);
  assert.match(BODY_SPEECH_TEXT, /escuchar las ideas de todos/);
});
