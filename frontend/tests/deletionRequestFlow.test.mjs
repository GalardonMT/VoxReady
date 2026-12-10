import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import assert from 'node:assert/strict';

import {
  DELETION_MAX_REASON_LEN,
  formatDeletionScopeLabel,
  formatDeletionStatusLabel,
  formatExecutionSummary,
  validateDeletionProcessDraft,
  validateDeletionRequestDraft,
} from '../src/services/deletionRequestRules.ts';

test('validateDeletionRequestDraft validates single_session, all_recordings, full_account and reason length', () => {
  const missingSession = validateDeletionRequestDraft({
    scope: 'single_session',
    sessionId: '',
    reason: 'Borrar',
  });
  assert.equal(missingSession.valid, false);
  assert.equal(missingSession.payload, null);

  const okSingle = validateDeletionRequestDraft({
    scope: 'single_session',
    sessionId: 'sess-123',
    reason: '  Motivo válido  ',
  });
  assert.equal(okSingle.valid, true);
  assert.deepEqual(okSingle.payload, {
    scope: 'single_session',
    sessionId: 'sess-123',
    reason: 'Motivo válido',
  });

  const okAll = validateDeletionRequestDraft({
    scope: 'all_recordings',
    sessionId: 'ignored-session',
    reason: '',
  });
  assert.equal(okAll.valid, true);
  assert.deepEqual(okAll.payload, {
    scope: 'all_recordings',
    sessionId: null,
    reason: null,
  });

  const tooLong = validateDeletionRequestDraft({
    scope: 'full_account',
    reason: 'x'.repeat(DELETION_MAX_REASON_LEN + 1),
  });
  assert.equal(tooLong.valid, false);
});

test('validateDeletionProcessDraft requires justification on reject and allows optional note on approve', () => {
  const shortReject = validateDeletionProcessDraft({
    decision: 'reject',
    resolutionNote: 'no',
  });
  assert.equal(shortReject.valid, false);

  const validReject = validateDeletionProcessDraft({
    decision: 'reject',
    resolutionNote: 'Solicitud duplicada confirmada con el usuario.',
  });
  assert.equal(validReject.valid, true);
  assert.equal(validReject.payload?.decision, 'reject');

  const validApprove = validateDeletionProcessDraft({
    decision: 'approve',
    resolutionNote: '',
  });
  assert.equal(validApprove.valid, true);
  assert.deepEqual(validApprove.payload, { decision: 'approve', resolutionNote: null });
});

test('formatters produce clear Spanish labels and summaries', () => {
  assert.equal(formatDeletionScopeLabel('single_session'), 'Una sesión específica');
  assert.equal(formatDeletionScopeLabel('all_recordings'), 'Todas mis grabaciones e historial');
  assert.equal(formatDeletionScopeLabel('full_account'), 'Cuenta completa y todos mis datos');

  assert.equal(formatDeletionStatusLabel('pending'), 'Pendiente');
  assert.equal(formatDeletionStatusLabel('completed'), 'Completada');
  assert.equal(formatDeletionStatusLabel('rejected'), 'Rechazada');

  const summaryText = formatExecutionSummary({
    sessionsErased: 3,
    recordingBlobsDeleted: 3,
    labelingEvidencePurged: 1,
    reportBlobsDeleted: 3,
    accountAnonymized: true,
  });
  assert.match(summaryText, /Sesiones borradas: 3/);
  assert.match(summaryText, /Evidencia QA: 1/);
  assert.match(summaryText, /Cuenta anonimizada/);
});

test('spokesperson and master portals wire PrivacyDataView and DeletionRequestsView', () => {
  const spokespersonPage = readFileSync(
    new URL('../src/app/(spokesperson)/spokesperson/page.tsx', import.meta.url),
    'utf8',
  );
  const masterPage = readFileSync(
    new URL('../src/app/(master)/master/page.tsx', import.meta.url),
    'utf8',
  );
  const masterNav = readFileSync(
    new URL('../src/components/master/MasterNavigation.tsx', import.meta.url),
    'utf8',
  );

  assert.match(spokespersonPage, /PrivacyDataView/);
  assert.match(spokespersonPage, /id: 'u9', label: 'Privacidad'/);
  assert.match(masterPage, /DeletionRequestsView/);
  assert.match(masterPage, /masterScreen === 'm9'/);
  assert.match(masterNav, /activeScreen === 'm9'/);
  assert.match(masterNav, />Privacidad</);
});
