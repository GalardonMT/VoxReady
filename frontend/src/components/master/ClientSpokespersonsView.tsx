'use client';

import React, { useCallback, useEffect, useRef, useState } from 'react';
import { ArrowLeft, ArrowRight, UsersRound } from 'lucide-react';
import type { ClientInfo, ClientSpokesperson } from '../../types/api';
import type { ProgressResponse } from '../../services/progressService';
import { clientService } from '../../services/clientService';
import { useI18n } from '../../context/I18nContext';
import { ProgressSummary } from '../spokesperson/ProgressView';
import { LoadingView } from '../common/LoadingView';
import { ReportHistory } from '../common/ReportHistory';

function errorMessage(cause: unknown, fallback: string): string {
  return cause instanceof Error && cause.message ? cause.message : fallback;
}

export function SpokespersonDetail({ clientId, spokesperson }: {
  clientId: string;
  spokesperson: ClientSpokesperson;
}) {
  const { t } = useI18n();
  const d = t.clientSpokespersons;
  const [progress, setProgress] = useState<ProgressResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const requestId = useRef(0);

  const load = useCallback(async () => {
    const request = ++requestId.current;
    setLoading(true);
    setProgress(null);
    setError('');
    try {
      const result = await clientService.spokespersonProgress(clientId, spokesperson.id);
      if (request === requestId.current) setProgress(result);
    } catch (cause) {
      if (request === requestId.current) setError(errorMessage(cause, d.progressError));
    } finally {
      if (request === requestId.current) setLoading(false);
    }
  }, [clientId, spokesperson.id, d.progressError]);

  useEffect(() => {
    let active = true;
    void Promise.resolve().then(() => { if (active) void load(); });
    return () => { active = false; requestId.current += 1; };
  }, [load]);

  const displayName = spokesperson.displayName || spokesperson.email;

  return <section aria-labelledby="client-spokesperson-detail-title">
    <div className="master-heading"><div>
      <h3 id="client-spokesperson-detail-title">{d.detail} {displayName}</h3>
      <p className="legend">{spokesperson.email}</p>
    </div></div>
    <ReportHistory key={`${clientId}:${spokesperson.id}`} clientId={clientId} spokespersonId={spokesperson.id} spokespersonName={spokesperson.displayName} />
    {loading ? <LoadingView title={d.loadingProgress} description="Consultando las sesiones y evaluaciones del vocero." />
      : error ? <div className="card master-error" role="alert"><p>{error}</p><button type="button" className="btn ghost" onClick={() => void load()}>{d.retry}</button></div>
        : progress && <>
          <div className="card stat" style={{ marginBottom: '18px' }}>
            <div className="k">{d.completedSessions}</div>
            <div className="v">{progress.sessionsCount}</div>
          </div>
          <ProgressSummary progress={progress} loading={false} error="" onRetry={load} emptyMessage={d.emptyProgress} heading={d.progressHeading} />
        </>}
  </section>;
}

export const ClientSpokespersonsView: React.FC<{
  client: ClientInfo;
  onBack: () => void;
}> = ({ client, onBack }) => {
  const { t } = useI18n();
  const d = t.clientSpokespersons;
  const [spokespersons, setSpokespersons] = useState<ClientSpokesperson[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const requestId = useRef(0);

  const load = useCallback(async () => {
    const request = ++requestId.current;
    setLoading(true);
    setSpokespersons([]);
    setSelectedId(null);
    setError('');
    try {
      const items = await clientService.clientSpokespersons(client.id);
      if (request === requestId.current) setSpokespersons(items);
    } catch (cause) {
      if (request === requestId.current) setError(errorMessage(cause, d.listError));
    } finally {
      if (request === requestId.current) setLoading(false);
    }
  }, [client.id, d.listError]);

  useEffect(() => {
    let active = true;
    void Promise.resolve().then(() => { if (active) void load(); });
    return () => { active = false; requestId.current += 1; };
  }, [load]);

  const selected = spokespersons.find(person => person.id === selectedId);

  return <div className="canvas-content client-detail-page">
    <nav aria-label={d.clientNavigation}><button type="button" className="client-back" onClick={onBack}><ArrowLeft size={16} aria-hidden="true" /> {d.back}</button></nav>
    <div className="client-detail-heading"><div><p className="client-eyebrow">GESTIÓN DE CLIENTES <span>/</span> {client.name}</p>
      <h2>{d.title} {client.name}</h2><p>Consulta las personas asociadas y su progreso.</p></div>
      <div className="client-heading-icon"><UsersRound size={24} aria-hidden="true" /></div></div>
    <section className="card client-detail-card" aria-labelledby="client-spokesperson-list-title">
      <div className="client-section-heading"><span className="client-section-icon"><UsersRound size={19} aria-hidden="true" /></span><div><h3 id="client-spokesperson-list-title">{d.list}</h3><p>Selecciona un vocero para revisar su actividad.</p></div>{!loading && !error && <span className="client-count">{spokespersons.length} {spokespersons.length === 1 ? 'vocero' : 'voceros'}</span>}</div>
      {loading ? <LoadingView title={d.loadingList} description="Buscando los voceros asociados a esta empresa." />
        : error ? <div className="master-error" role="alert"><p>{error}</p><button type="button" className="btn ghost" onClick={() => void load()}>{d.retry}</button></div>
          : spokespersons.length === 0 ? <p className="spokesperson-empty">{d.emptyList}</p>
            : <div className="master-table-wrap"><table className="master-table client-detail-table client-people-table">
              <thead><tr><th>{d.name}</th><th>{d.email}</th><th>{d.action}</th></tr></thead>
              <tbody>{spokespersons.map(person => <tr key={person.id} className={person.id === selectedId ? 'is-selected' : undefined}>
                <td><div className="client-person"><span className="client-avatar" aria-hidden="true">{(person.displayName || person.email).trim().charAt(0).toLocaleUpperCase()}</span><strong>{person.displayName || person.email}</strong></div></td><td>{person.email}</td>
                <td><button type="button" className="client-inline-action" aria-pressed={person.id === selectedId} onClick={() => setSelectedId(person.id)}>{d.viewProgress} <ArrowRight size={15} aria-hidden="true" /></button></td>
              </tr>)}</tbody>
            </table></div>}
    </section>
    {!loading && !error && spokespersons.length > 0 && (
      selected ? <SpokespersonDetail key={selected.id} clientId={client.id} spokesperson={selected} />
        : <p className="client-selection-hint" role="status">{d.select}</p>
    )}
  </div>;
};
