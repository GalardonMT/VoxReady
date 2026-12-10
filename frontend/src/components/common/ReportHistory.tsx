'use client';

import { useEffect, useState } from 'react';
import { apiFetch } from '../../services/apiClient';
import { DownloadReportButton } from './DownloadReportButton';
import { Pagination } from './Pagination';

interface ReportPage {
  items: Array<{ sessionId: string; scenarioTitle: string; completedAt: string | null; reportGeneratedAt: string | null; overallScore: number | null }>;
  page: number;
  total: number;
  totalPages: number;
}

export function ReportHistory({ clientId, spokespersonId }: { clientId: string; spokespersonId: string }) {
  const [page, setPage] = useState(1);
  const [data, setData] = useState<ReportPage | null>(null);
  const [error, setError] = useState('');
  const [retry, setRetry] = useState(0);

  useEffect(() => {
    let active = true;
    Promise.resolve().then(() => {
      if (!active) return null;
      setData(null);
      setError('');
      return apiFetch<ReportPage>(`/api/clients/${encodeURIComponent(clientId)}/spokespersons/${encodeURIComponent(spokespersonId)}/reports?page=${page}`, { cache: 'no-store' });
    })
      .then(result => { if (active && result) setData(result); })
      .catch(cause => { if (active) setError(cause instanceof Error ? cause.message : 'No se pudieron cargar los informes.'); });
    return () => { active = false; };
  }, [clientId, spokespersonId, page, retry]);

  return <section className="card" style={{ marginBottom: '18px', overflowX: 'auto' }} aria-label="Historial de informes">
    <div className="label">HISTORIAL DE INFORMES</div>
    {error ? <div role="alert"><p>{error}</p><button type="button" className="btn" onClick={() => setRetry(value => value + 1)}>Reintentar</button></div>
      : !data ? <p role="status">Cargando informes…</p>
        : data.items.length === 0 ? <p className="legend">Aún no hay informes disponibles.</p>
          : <><table className="wf"><thead><tr><th>Escenario</th><th>Fecha</th><th>Puntaje</th><th>Informe</th></tr></thead>
            <tbody>{data.items.map(session => {
              const date = session.completedAt || session.reportGeneratedAt;
              return <tr key={session.sessionId}><td>{session.scenarioTitle}</td>
                <td>{date ? new Date(date).toLocaleDateString('es-CL') : '—'}</td>
                <td>{session.overallScore ?? '—'}</td><td><DownloadReportButton sessionId={session.sessionId} /></td></tr>;
            })}</tbody></table>
            <Pagination page={data.page} totalPages={data.totalPages} totalItems={data.total} itemLabel="informes" onPageChange={setPage} />
          </>}
  </section>;
}
