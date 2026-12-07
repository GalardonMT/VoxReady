import assert from 'node:assert/strict';
import test from 'node:test';

import {
  canReEvaluateSession,
  failureCodeLabel,
  filterFailedSessions,
  reconciliationNotice,
} from '../src/services/sessionRescueModel.ts';

test('failureCodeLabel translates known technical codes and falls back cleanly', () => {
  assert.equal(failureCodeLabel('worker_timeout'), 'Tiempo de espera agotado');
  assert.equal(failureCodeLabel('upload_unfinalized'), 'Subida sin cierre (/finish)');
  assert.equal(failureCodeLabel('invalid_media'), 'Grabación inválida o sin audio');
  assert.equal(failureCodeLabel(null), 'Error de análisis');
  assert.equal(failureCodeLabel('custom_code'), 'custom_code');
});

test('canReEvaluateSession requires both an existing recording and retryable flag', () => {
  assert.equal(canReEvaluateSession({ hasRecording: true, isRetryable: true }), true);
  assert.equal(canReEvaluateSession({ hasRecording: false, isRetryable: true }), false);
  assert.equal(canReEvaluateSession({ hasRecording: true, isRetryable: false }), false);
});

test('filterFailedSessions supports mode filtering and case-insensitive search', () => {
  const items = [
    {
      sessionId: 'sess-1',
      internalId: 'id-1',
      clientId: 'c1',
      clientName: 'Acme Corp',
      spokespersonId: 'u1',
      spokespersonName: 'Ana Torres',
      spokespersonEmail: 'ana@acme.com',
      scenarioId: 's1',
      scenarioTitle: 'Crisis alimentaria',
      createdAt: null,
      finishedAt: null,
      updatedAt: null,
      recordingBlobPath: 'recordings/sess-1.webm',
      hasRecording: true,
      lastJobId: 'j1',
      failureCode: 'worker_timeout',
      failureReason: 'Timeout',
      isRetryable: true,
      attemptNo: 1,
    },
    {
      sessionId: 'sess-2',
      internalId: 'id-2',
      clientId: 'c2',
      clientName: 'Beta SA',
      spokespersonId: 'u2',
      spokespersonName: 'Carlos Ruiz',
      spokespersonEmail: 'carlos@beta.com',
      scenarioId: 's2',
      scenarioTitle: 'Fuga de datos',
      createdAt: null,
      finishedAt: null,
      updatedAt: null,
      recordingBlobPath: 'recordings/sess-2.webm',
      hasRecording: true,
      lastJobId: 'j2',
      failureCode: 'invalid_media',
      failureReason: 'Sin palabras',
      isRetryable: false,
      attemptNo: 1,
    },
  ];

  assert.equal(filterFailedSessions(items, '', 'all').length, 2);
  assert.deepEqual(
    filterFailedSessions(items, '', 'retryable').map((i) => i.sessionId),
    ['sess-1'],
  );
  assert.deepEqual(
    filterFailedSessions(items, '', 'non_retryable').map((i) => i.sessionId),
    ['sess-2'],
  );
  assert.deepEqual(
    filterFailedSessions(items, 'fuga', 'all').map((i) => i.sessionId),
    ['sess-2'],
  );
});

test('reconciliationNotice builds a summary only when states actually changed', () => {
  assert.equal(reconciliationNotice(null), null);
  assert.equal(
    reconciliationNotice({
      skipped: false,
      scanned: 0,
      repairedToCompleted: 0,
      markedFailed: 0,
      markedCancelled: 0,
      errored: 0,
    }),
    null,
  );
  const msg = reconciliationNotice({
    skipped: false,
    scanned: 5,
    repairedToCompleted: 1,
    markedFailed: 2,
    markedCancelled: 2,
    errored: 0,
  });
  assert.match(msg || '', /2 sesiones pasadas a fallida/);
  assert.match(msg || '', /2 sesiones cerradas como cancelada/);
  assert.match(msg || '', /1 sesión reparada a completada/);
});
