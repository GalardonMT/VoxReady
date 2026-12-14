'use client';

import { useState } from 'react';
import { apiFetch } from '../../services/apiClient';
import type { FullVisumReport } from '../../types/api';
import type { ReportIdentity } from '../../services/reportFilename';

export function DownloadReportButton({ sessionId, ...identity }: { sessionId: string } & ReportIdentity) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  async function download() {
    setBusy(true);
    setError('');
    try {
      const report = await apiFetch<FullVisumReport>(`/api/sessions/${encodeURIComponent(sessionId)}/report`, { cache: 'no-store' });
      if (report.status !== 'completed') throw new Error('El informe todavía no está disponible.');
      const { downloadHtmlReport } = await import('../../services/downloadHtmlReport');
      await downloadHtmlReport({
        ...report,
        spokespersonName: report.spokespersonName || identity.spokespersonName,
        sessionStartedAt: report.sessionStartedAt || identity.sessionStartedAt,
        sessionCompletedAt: report.sessionCompletedAt || identity.sessionCompletedAt,
      }, sessionId);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'No se pudo descargar el informe.');
    } finally {
      setBusy(false);
    }
  }

  return <span style={{ display: 'inline-flex', flexDirection: 'column', gap: '4px' }}>
    <button type="button" className="btn" disabled={busy} onClick={() => void download()}>
      {busy ? 'Preparando PDF…' : 'Descargar PDF'}
    </button>
    {error && <span role="alert">{error}</span>}
  </span>;
}
