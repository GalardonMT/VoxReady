import { test } from 'node:test';
import assert from 'node:assert/strict';
import { reportFilename, reportSessionDate } from '../src/services/reportFilename.ts';

test('uses the spokesperson and session date in Chile, never the report generation date', () => {
  assert.equal(reportFilename({ spokespersonName: 'María Pérez', sessionStartedAt: '2026-12-14T01:30:00Z',
    sessionCompletedAt: '2026-12-15T12:00:00Z', generatedAt: '2026-12-16T12:00:00Z' }, 'id'),
  'reporte-voxready-2026-12-13-María-Pérez.pdf');
  assert.equal(reportSessionDate({ sessionStartedAt: '2026-12-14T01:30:00' }), '2026-12-13');
  assert.equal(reportSessionDate({ sessionStartedAt: '2026-12-14' }), '2026-12-14');
  assert.equal(reportSessionDate({ sessionStartedAt: '2026-07-14T03:30:00Z' }), '2026-07-13');
});

test('uses completion if start is unavailable and explicitly labels missing dates', () => {
  assert.equal(reportFilename({ spokespersonName: 'Ana Torres', sessionStartedAt: 'invalid',
    sessionCompletedAt: '2026-12-14T12:30:00Z' }, 'id'), 'reporte-voxready-2026-12-14-Ana-Torres.pdf');
  assert.equal(reportFilename({}, 'test-session'), 'reporte-voxready-sin-fecha-vocero-test-session.pdf');
});

test('preserves accented names and removes unsafe filename characters', () => {
  const filename = reportFilename({ spokespersonName: '../  José / Muñoz : <test>\u202e\n', sessionStartedAt: '2026-12-14' }, 'id');
  assert.equal(filename, 'reporte-voxready-2026-12-14-José-Muñoz-test.pdf');
  assert.ok(reportFilename({ spokespersonName: 'Á'.repeat(300) }, 'id').length < 150);
});
