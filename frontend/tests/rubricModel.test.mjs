import { test } from 'node:test';
import assert from 'node:assert/strict';
import { rubricDraftPayload, rubricFingerprint, validateRubric } from '../src/services/rubricModel.ts';

const areas = () => ['expression', 'voice', 'coherence', 'empathy'].map(areaKey => ({
  id: areaKey, areaKey, name: areaKey, channel: 'Canal', criteria: 'Criterios', weight: 25,
  descriptors: { high: 'Sólido', medium: 'Parcial', low: 'Brechas' },
}));

test('a complete four-area rubric is valid', () => {
  assert.deepEqual(validateRubric(areas()), []);
});

test('invalid totals, steps and missing descriptors block saving and publishing', () => {
  const input = areas();
  input[0].weight = 22;
  input[1].descriptors.medium = '   ';
  const errors = validateRubric(input);
  assert.equal(errors.length, 3);
  input[0].weight = 65;
  assert.ok(validateRubric(input).some(error => error.includes('60%')));
  assert.ok(validateRubric([input[0], input[0], input[2], input[3]]).some(error => error.includes('cuatro áreas')));
});

test('concurrency tokens survive edits and server-owned metadata is excluded', () => {
  const version = { id: 'draft-id', sourceVersionId: 'published-id', revision: 4, status: 'draft' };
  const payload = rubricDraftPayload(version, areas());
  assert.equal(payload.draftId, 'draft-id');
  assert.equal(payload.revision, 4);
  assert.equal(payload.sourceVersionId, 'published-id');
  assert.deepEqual(Object.keys(payload.areas[0]).sort(), ['areaKey', 'descriptors', 'weight']);
  assert.equal(rubricDraftPayload({ ...version, status: 'published', revision: 0 }, areas()).draftId, null);
});

test('dirty detection ignores ordering but detects a changed level or weight', () => {
  const first = areas();
  assert.equal(rubricFingerprint(first), rubricFingerprint([...first].reverse()));
  const edited = structuredClone(first);
  edited[3].descriptors.low = 'Otra conducta';
  assert.notEqual(rubricFingerprint(first), rubricFingerprint(edited));
  edited[0].weight = 30;
  assert.notEqual(rubricFingerprint(first), rubricFingerprint(edited));
});
