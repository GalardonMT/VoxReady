import test from 'node:test';
import assert from 'node:assert/strict';
import { bodyEvaluationFeedback } from '../src/services/bodyPreparationFeedback.ts';

test('partial quality names available and unavailable zones without a performance score', () => {
  const feedback = bodyEvaluationFeedback({ status: 'partial', evaluationReceipt: 'receipt', measures: {
    'head.offsetX': { status: 'observed', reason: null },
    'shoulders.rollDeg': { status: 'observed', reason: null },
    'torso.rollDeg': { status: 'unavailable', reason: 'out_of_frame' },
  } });
  assert.match(feedback, /Podemos evaluar cabeza y hombros/);
  assert.match(feedback, /tronco quedará sin evaluar/);
  assert.doesNotMatch(feedback, /%|puntaje|nota/);
});
for (const [reason, message] of [['framing_not_comparable', /El encuadre cambió/], ['incompatible_extractor', /actualizar tu referencia/]]) {
  test(`${reason} gives a specific recovery instruction`, () => {
    assert.match(bodyEvaluationFeedback({ status: 'unavailable', evaluationReceipt: null,
      measures: { 'head.offsetX': { status: 'unavailable', reason } } }), message);
  });
}
test('no usable measures permits adjusting, retrying or opting out', () => {
  assert.match(bodyEvaluationFeedback({ status: 'unavailable', evaluationReceipt: null }), /repite o continúa sin evaluación/);
});
