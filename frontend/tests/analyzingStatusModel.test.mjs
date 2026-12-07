import assert from 'node:assert/strict';
import test from 'node:test';

import {
  classifyAnalyzingError,
  classifyAnalyzingResponse,
} from '../src/services/analyzingStatusModel.ts';

test('classifyAnalyzingResponse detects completed, failed, cancelled and pending states', () => {
  assert.deepEqual(classifyAnalyzingResponse({ status: 'completed' }), { kind: 'completed' });
  assert.deepEqual(classifyAnalyzingResponse({ puntuacion_global: { score_general: 80 } }), { kind: 'completed' });
  assert.equal(classifyAnalyzingResponse({ status: 'failed', message: 'Error de audio' }).kind, 'failed');
  assert.equal(classifyAnalyzingResponse({ status: 'cancelled' }).kind, 'cancelled');
  assert.deepEqual(classifyAnalyzingResponse({ status: 'analyzing' }), { kind: 'pending' });
  assert.deepEqual(classifyAnalyzingResponse(null), { kind: 'pending' });
});

test('classifyAnalyzingError stops polling on 422 failed and 410 cancelled but keeps polling on 409 or network errors', () => {
  const failed = classifyAnalyzingError({
    problem: { status: 422, detail: 'El audio no contiene palabras inteligibles.' },
  });
  assert.equal(failed.kind, 'failed');
  assert.equal(failed.message, 'El audio no contiene palabras inteligibles.');

  const cancelled = classifyAnalyzingError({
    status: 410,
    message: 'La sesión fue cancelada y no tiene informe.',
  });
  assert.equal(cancelled.kind, 'cancelled');
  assert.equal(cancelled.message, 'La sesión fue cancelada y no tiene informe.');

  assert.deepEqual(classifyAnalyzingError({ problem: { status: 409 } }), { kind: 'pending' });
  assert.deepEqual(classifyAnalyzingError(new Error('Network error')), { kind: 'pending' });
});
