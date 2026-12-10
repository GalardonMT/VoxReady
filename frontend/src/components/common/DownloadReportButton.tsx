'use client';

import { useState } from 'react';
import { apiFetchBlob } from '../../services/apiClient';

export function DownloadReportButton({ sessionId }: { sessionId: string }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  async function download() {
    setBusy(true);
    setError('');
    try {
      const blob = await apiFetchBlob(`/api/sessions/${encodeURIComponent(sessionId)}/report/pdf`, {
        cache: 'no-store', headers: { Accept: 'application/pdf' },
      });
      const url = URL.createObjectURL(blob);
      try {
        const link = document.createElement('a');
        link.href = url;
        link.download = `reporte-voxready-${sessionId.replace(/[^a-zA-Z0-9_-]/g, '_').slice(0, 100)}.pdf`;
        document.body.appendChild(link);
        link.click();
        link.remove();
      } finally {
        // Allow the browser to start the download before releasing the object URL.
        window.setTimeout(() => URL.revokeObjectURL(url), 1000);
      }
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
