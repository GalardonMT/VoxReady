import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import assert from 'node:assert/strict';

import {
  RETENTION_MAX_TERM_DAYS,
  RETENTION_MIN_TERM_DAYS,
  describeRecordingAvailability,
  formatKeepModeLabel,
  hasRetentionDraftChanged,
  validateRetentionDraft,
} from '../src/services/retentionPolicyRules.ts';

test('validateRetentionDraft enforces integer bounds 1..365 for full_recording and null for metrics_only', () => {
  const okMin = validateRetentionDraft('full_recording', String(RETENTION_MIN_TERM_DAYS));
  assert.equal(okMin.valid, true);
  assert.deepEqual(okMin.payload, { keep: 'full_recording', termDays: 1 });

  const okMax = validateRetentionDraft('full_recording', RETENTION_MAX_TERM_DAYS);
  assert.equal(okMax.valid, true);
  assert.deepEqual(okMax.payload, { keep: 'full_recording', termDays: 365 });

  for (const invalid of ['', '0', '-10', '366', '15.5', 'abc', null]) {
    const res = validateRetentionDraft('full_recording', invalid);
    assert.equal(res.valid, false, `Expected invalid for ${String(invalid)}`);
    assert.equal(res.payload, null);
    assert.ok(res.error.length > 0);
  }

  const metricsOnly = validateRetentionDraft('metrics_only', '999');
  assert.equal(metricsOnly.valid, true);
  assert.deepEqual(metricsOnly.payload, { keep: 'metrics_only', termDays: null });
});

test('hasRetentionDraftChanged detects default persistence, mode switches, and term changes', () => {
  assert.equal(
    hasRetentionDraftChanged({ keep: 'full_recording', termDays: 30, isDefault: true }, 'full_recording', 30),
    true,
  );
  assert.equal(
    hasRetentionDraftChanged({ keep: 'full_recording', termDays: 30, isDefault: false }, 'full_recording', 30),
    false,
  );
  assert.equal(
    hasRetentionDraftChanged({ keep: 'full_recording', termDays: 30, isDefault: false }, 'full_recording', 14),
    true,
  );
  assert.equal(
    hasRetentionDraftChanged({ keep: 'full_recording', termDays: 30, isDefault: false }, 'metrics_only', null),
    true,
  );
  assert.equal(
    hasRetentionDraftChanged({ keep: 'metrics_only', termDays: null, isDefault: false }, 'metrics_only', null),
    false,
  );
});

test('describeRecordingAvailability returns clean Spanish messages for retention blocks and expiration dates', () => {
  const metricsBlocked = describeRecordingAvailability({
    recordingUrl: null,
    recordingAvailable: false,
    recordingUnavailableReason: 'metrics_only',
  });
  assert.equal(metricsBlocked.available, false);
  assert.equal(metricsBlocked.reason, 'metrics_only');
  assert.match(metricsBlocked.message, /métricas y transcripción/i);

  const expired = describeRecordingAvailability({
    recordingUrl: null,
    recordingAvailable: false,
    recordingUnavailableReason: 'expired',
    recordingExpiresAt: '2026-11-01T00:00:00Z',
  });
  assert.equal(expired.available, false);
  assert.equal(expired.reason, 'expired');
  assert.match(expired.message, /expiró/i);
  assert.equal(expired.expiresLabel, null);

  const deleted = describeRecordingAvailability({
    recordingUrl: null,
    recordingAvailable: false,
    recordingUnavailableReason: 'deleted',
  });
  assert.equal(deleted.available, false);
  assert.equal(deleted.reason, 'deleted');
  assert.match(deleted.message, /eliminado/i);

  const available = describeRecordingAvailability({
    recordingUrl: 'https://example.invalid/video.webm?sig=1',
    recordingAvailable: true,
    recordingUnavailableReason: null,
    recordingExpiresAt: '2026-12-30T12:00:00Z',
  });
  assert.equal(available.available, true);
  assert.equal(available.reason, null);
  assert.match(available.expiresLabel || '', /Disponible hasta el/);

  assert.equal(formatKeepModeLabel('metrics_only', null), 'Solo métricas y transcripción (sin video)');
  assert.equal(formatKeepModeLabel('full_recording', 1), 'Grabación completa (1 día)');
  assert.equal(formatKeepModeLabel('full_recording', 30), 'Grabación completa (30 días)');
});

test('report views and master client manager wire retention availability and editor', () => {
  const coachReport = readFileSync(
    new URL('../src/components/spokesperson/CoachReportView.tsx', import.meta.url),
    'utf8',
  );
  const visumReport = readFileSync(
    new URL('../src/components/spokesperson/FullVisumReportView.tsx', import.meta.url),
    'utf8',
  );
  const clientManager = readFileSync(
    new URL('../src/components/master/ClientManagerView.tsx', import.meta.url),
    'utf8',
  );
  const retentionView = readFileSync(
    new URL('../src/components/master/ClientRetentionPolicyView.tsx', import.meta.url),
    'utf8',
  );

  assert.match(coachReport, /describeRecordingAvailability/);
  assert.match(coachReport, /recordingState\.available/);
  assert.match(visumReport, /describeRecordingAvailability/);
  assert.match(visumReport, /recordingState\.available/);
  assert.match(clientManager, /ClientRetentionPolicyView/);
  assert.match(clientManager, /Política de retención/);
  assert.match(retentionView, /Simular purga \(Dry-run\)/);
  assert.match(retentionView, /Ejecutar purga de videos/);
  assert.match(retentionView, /retentionPolicyService\.runSweep/);
  assert.match(retentionView, /retentionPolicyService\.listRuns/);
});
