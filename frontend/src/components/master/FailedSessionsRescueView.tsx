'use client';

import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { RefreshCw, RotateCcw, AlertTriangle, CheckCircle2, Film, Search } from 'lucide-react';
import { sessionRescueService } from '../../services/sessionRescueService';
import {
  canReEvaluateSession,
  failureCodeLabel,
  filterFailedSessions,
  formatRescueDate,
  reconciliationNotice,
  type FailedSessionItem,
  type FailedSessionsResponse,
} from '../../services/sessionRescueModel';
import type { MasterScreen } from './MasterDashboard';

interface FailedSessionsRescueViewProps {
  onNavigate?: (screen: MasterScreen) => void;
}

function errorMessage(error: unknown, fallback: string): string {
  return error instanceof Error && error.message.trim() ? error.message.trim() : fallback;
}

export const FailedSessionsRescueView: React.FC<FailedSessionsRescueViewProps> = () => {
  const [data, setData] = useState<FailedSessionsResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<{ kind: 'success' | 'error'; text: string } | null>(null);
  const [filterMode, setFilterMode] = useState<'all' | 'retryable' | 'non_retryable'>('all');
  const [search, setSearch] = useState('');
  const [busySessionId, setBusySessionId] = useState<string | null>(null);

  const loadSessions = useCallback(async (signal?: AbortSignal, isManualRefresh = false) => {
    if (isManualRefresh) {
      setRefreshing(true);
    } else {
      setLoading(true);
    }
    try {
      const response = await sessionRescueService.listFailedSessions({ reconcile: true, limit: 100 }, signal);
      setData(response);
      setError(null);
    } catch (loadError) {
      if (signal?.aborted) return;
      setError(errorMessage(loadError, 'No fue posible cargar las sesiones fallidas.'));
    } finally {
      if (!signal?.aborted) {
        setLoading(false);
        setRefreshing(false);
      }
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void loadSessions(controller.signal, false);
    return () => controller.abort();
  }, [loadSessions]);

  const handleReEvaluate = async (item: FailedSessionItem) => {
    if (!canReEvaluateSession(item) || busySessionId) return;
    const confirmed = window.confirm(
      `¿Solicitar la re-evaluación multimodal de la sesión de ${item.spokespersonName} (${item.scenarioTitle})?`,
    );
    if (!confirmed) return;

    setBusySessionId(item.sessionId);
    setFeedback(null);
    try {
      const result = await sessionRescueService.reEvaluateSession(item.sessionId);
      setFeedback({
        kind: 'success',
        text: `Re-evaluación iniciada para ${item.spokespersonName} (intento #${result.attemptNo}). La sesión pasó a estado en análisis.`,
      });
      // Quitar la sesión de la lista local inmediatamente y refrescar contadores sin re-reconciliar
      setData((prev) => {
        if (!prev) return prev;
        const remaining = prev.items.filter((row) => row.sessionId !== item.sessionId);
        return {
          ...prev,
          items: remaining,
          total: Math.max(0, prev.total - 1),
          retryableCount: Math.max(0, prev.retryableCount - 1),
        };
      });
    } catch (retryError) {
      setFeedback({
        kind: 'error',
        text: errorMessage(retryError, 'No se pudo iniciar la re-evaluación de la sesión.'),
      });
    } finally {
      setBusySessionId(null);
    }
  };

  const filteredItems = useMemo(
    () => filterFailedSessions(data?.items || [], search, filterMode),
    [data?.items, search, filterMode],
  );

  const syncNotice = useMemo(() => reconciliationNotice(data?.reconciliation), [data?.reconciliation]);

  return (
    <div className="canvas-content">
      <div
        style={{
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'flex-start',
          gap: '16px',
          flexWrap: 'wrap',
          marginBottom: '20px',
        }}
      >
        <div>
          <h2 style={{ margin: '0 0 4px', fontSize: '20px' }}>Rescate y re-evaluación de sesiones</h2>
          <p className="legend" style={{ margin: 0 }}>
            Al ingresar, el sistema revisa automáticamente sesiones vencidas en análisis o creación y agrupa aquí las grabaciones fallidas.
          </p>
        </div>
        <button
          type="button"
          className="btn"
          disabled={loading || refreshing}
          onClick={() => void loadSessions(undefined, true)}
          style={{ display: 'inline-flex', alignItems: 'center', gap: '8px' }}
        >
          <RefreshCw size={15} aria-hidden="true" />
          <span>{refreshing ? 'Actualizando…' : 'Actualizar y reconciliar'}</span>
        </button>
      </div>

      {syncNotice && (
        <div
          className="card"
          role="status"
          style={{
            marginBottom: '16px',
            padding: '12px 16px',
            borderLeft: '4px solid var(--accent2)',
            background: 'var(--soft)',
            display: 'flex',
            alignItems: 'center',
            gap: '10px',
            fontSize: '13.5px',
          }}
        >
          <CheckCircle2 size={18} style={{ color: 'var(--accent2)', flexShrink: 0 }} aria-hidden="true" />
          <span>{syncNotice}</span>
        </div>
      )}

      {feedback && (
        <div
          className="card"
          role={feedback.kind === 'error' ? 'alert' : 'status'}
          style={{
            marginBottom: '16px',
            padding: '12px 16px',
            borderLeft: `4px solid ${feedback.kind === 'success' ? 'var(--success)' : 'var(--danger)'}`,
            fontSize: '13.5px',
          }}
        >
          {feedback.text}
        </div>
      )}

      <div
        style={{
          display: 'grid',
          gridTemplateColumns: 'repeat(auto-fit, minmax(190px, 1fr))',
          gap: '14px',
          marginBottom: '20px',
        }}
      >
        <div className="card" style={{ padding: '16px' }}>
          <div className="legend">Sesiones fallidas</div>
          <div style={{ fontSize: '26px', fontWeight: 700, marginTop: '4px' }}>
            {loading ? '—' : (data?.total ?? 0)}
          </div>
        </div>
        <div className="card" style={{ padding: '16px' }}>
          <div className="legend">Elegibles para re-evaluación</div>
          <div style={{ fontSize: '26px', fontWeight: 700, marginTop: '4px', color: 'var(--success)' }}>
            {loading ? '—' : (data?.retryableCount ?? 0)}
          </div>
        </div>
        <div className="card" style={{ padding: '16px' }}>
          <div className="legend">No recuperables (sin video / audio inválido)</div>
          <div style={{ fontSize: '26px', fontWeight: 700, marginTop: '4px', color: 'var(--muted)' }}>
            {loading ? '—' : (data?.nonRetryableCount ?? 0)}
          </div>
        </div>
      </div>

      <div className="card" style={{ padding: '18px' }}>
        <div
          style={{
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'center',
            gap: '12px',
            flexWrap: 'wrap',
            marginBottom: '16px',
          }}
        >
          <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
            {(
              [
                ['all', `Todas (${data?.total ?? 0})`],
                ['retryable', `Re-evaluables (${data?.retryableCount ?? 0})`],
                ['non_retryable', `No recuperables (${data?.nonRetryableCount ?? 0})`],
              ] as const
            ).map(([key, label]) => (
              <button
                key={key}
                type="button"
                className={`pill ${filterMode === key ? 'on' : ''}`}
                onClick={() => setFilterMode(key)}
              >
                {label}
              </button>
            ))}
          </div>

          <div style={{ position: 'relative', minWidth: '240px', flex: '0 1 320px' }}>
            <Search
              size={15}
              aria-hidden="true"
              style={{
                position: 'absolute',
                left: '10px',
                top: '50%',
                transform: 'translateY(-50%)',
                color: 'var(--muted)',
              }}
            />
            <input
              type="search"
              value={search}
              onChange={(event) => setSearch(event.target.value)}
              placeholder="Buscar por empresa, vocero o escenario…"
              style={{ width: '100%', paddingLeft: '32px' }}
              aria-label="Buscar sesiones fallidas"
            />
          </div>
        </div>

        {error && (
          <div
            role="alert"
            style={{
              padding: '16px',
              borderRadius: '8px',
              background: 'rgba(239, 68, 68, 0.08)',
              color: 'var(--danger)',
              display: 'flex',
              alignItems: 'center',
              gap: '10px',
            }}
          >
            <AlertTriangle size={18} aria-hidden="true" />
            <span>{error}</span>
          </div>
        )}

        {!error && loading && (
          <p className="legend" style={{ padding: '24px 0', textAlign: 'center' }}>
            Verificando sesiones vencidas y cargando grabaciones fallidas…
          </p>
        )}

        {!error && !loading && filteredItems.length === 0 && (
          <p className="legend" style={{ padding: '24px 0', textAlign: 'center' }}>
            {data && data.total > 0
              ? 'No hay sesiones que coincidan con el filtro aplicado.'
              : 'No hay sesiones fallidas pendientes de rescate.'}
          </p>
        )}

        {!error && !loading && filteredItems.length > 0 && (
          <div style={{ overflowX: 'auto' }}>
            <table className="table" style={{ width: '100%', borderCollapse: 'collapse' }}>
              <thead>
                <tr>
                  <th style={{ textAlign: 'left', padding: '10px 8px' }}>Empresa / Vocero</th>
                  <th style={{ textAlign: 'left', padding: '10px 8px' }}>Escenario</th>
                  <th style={{ textAlign: 'left', padding: '10px 8px' }}>Motivo del fallo</th>
                  <th style={{ textAlign: 'left', padding: '10px 8px' }}>Grabación</th>
                  <th style={{ textAlign: 'center', padding: '10px 8px' }}>Intentos</th>
                  <th style={{ textAlign: 'left', padding: '10px 8px' }}>Fecha fallo</th>
                  <th style={{ textAlign: 'right', padding: '10px 8px' }}>Acción</th>
                </tr>
              </thead>
              <tbody>
                {filteredItems.map((item) => {
                  const eligible = canReEvaluateSession(item);
                  const isBusy = busySessionId === item.sessionId;
                  return (
                    <tr key={item.internalId} style={{ borderTop: '1px solid var(--line)' }}>
                      <td style={{ padding: '12px 8px' }}>
                        <div style={{ fontWeight: 600 }}>{item.spokespersonName}</div>
                        <div className="legend" style={{ fontSize: '12px' }}>
                          {item.clientName}
                        </div>
                      </td>
                      <td style={{ padding: '12px 8px' }}>
                        <div>{item.scenarioTitle}</div>
                        <code style={{ fontSize: '11px', color: 'var(--muted)' }}>{item.sessionId}</code>
                      </td>
                      <td style={{ padding: '12px 8px', maxWidth: '300px' }}>
                        <div style={{ fontWeight: 600, fontSize: '13px' }}>
                          {failureCodeLabel(item.failureCode)}
                        </div>
                        {item.failureReason && (
                          <div
                            className="legend"
                            style={{
                              fontSize: '12px',
                              marginTop: '2px',
                              overflow: 'hidden',
                              textOverflow: 'ellipsis',
                              display: '-webkit-box',
                              WebkitLineClamp: 2,
                              WebkitBoxOrient: 'vertical',
                            }}
                            title={item.failureReason}
                          >
                            {item.failureReason}
                          </div>
                        )}
                      </td>
                      <td style={{ padding: '12px 8px', whiteSpace: 'nowrap' }}>
                        {item.hasRecording ? (
                          <span
                            style={{
                              display: 'inline-flex',
                              alignItems: 'center',
                              gap: '6px',
                              color: 'var(--success)',
                              fontWeight: 600,
                              fontSize: '12.5px',
                            }}
                          >
                            <Film size={14} aria-hidden="true" />
                            Disponible
                          </span>
                        ) : (
                          <span className="legend" style={{ fontSize: '12.5px' }}>
                            Sin grabación
                          </span>
                        )}
                      </td>
                      <td style={{ padding: '12px 8px', textAlign: 'center' }}>{item.attemptNo}</td>
                      <td style={{ padding: '12px 8px', whiteSpace: 'nowrap', fontSize: '12.5px' }}>
                        {formatRescueDate(item.finishedAt || item.updatedAt)}
                      </td>
                      <td style={{ padding: '12px 8px', textAlign: 'right', whiteSpace: 'nowrap' }}>
                        <button
                          type="button"
                          className="btn pri"
                          disabled={!eligible || Boolean(busySessionId)}
                          title={
                            eligible
                              ? 'Enviar nuevamente al pipeline de análisis multimodal'
                              : !item.hasRecording
                                ? 'No existe grabación disponible en Blob Storage'
                                : 'Fallo no recuperable (grabación sin audio o inválida)'
                          }
                          onClick={() => void handleReEvaluate(item)}
                          style={{
                            display: 'inline-flex',
                            alignItems: 'center',
                            gap: '6px',
                            opacity: eligible ? 1 : 0.55,
                          }}
                        >
                          <RotateCcw size={14} aria-hidden="true" />
                          <span>{isBusy ? 'Enviando…' : 'Re-evaluar'}</span>
                        </button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
};
