'use client';

import { useConfirm } from '../../context/ConfirmContext';

import React, { FormEvent, useCallback, useEffect, useState } from 'react';
import { Shield, Trash2 } from 'lucide-react';
import type {
  DeletionRequestScope,
  SessionHistoryItem,
  SpokespersonDeletionRequest,
} from '../../types/api';
import { ApiError } from '../../services/apiClient';
import { deletionRequestService } from '../../services/deletionRequestService';
import { sessionService } from '../../services/sessionService';
import { useSuccessToast } from '../../context/ToastContext';
import { LoadingView } from '../common/LoadingView';
import {
  DELETION_MAX_REASON_LEN,
  formatDeletionScopeLabel,
  formatDeletionStatusLabel,
  formatExecutionSummary,
  validateDeletionRequestDraft,
} from '../../services/deletionRequestRules';

function errorMessage(cause: unknown, fallback: string): string {
  if (cause instanceof ApiError && cause.problem.detail) {
    return cause.problem.detail;
  }
  return cause instanceof Error && cause.message ? cause.message : fallback;
}

function formatDateTime(iso: string | null): string {
  if (!iso) return '—';
  const parsed = new Date(iso);
  if (Number.isNaN(parsed.getTime())) return iso;
  return parsed.toLocaleString('es-CL', {
    day: 'numeric',
    month: 'short',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  });
}

export const PrivacyDataView: React.FC = () => {
  const confirmAction = useConfirm();
  const notifySuccess = useSuccessToast();
  const [requests, setRequests] = useState<SpokespersonDeletionRequest[]>([]);
  const [sessions, setSessions] = useState<SessionHistoryItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [hasLoaded, setHasLoaded] = useState(false);
  const [loadError, setLoadError] = useState('');

  const [scope, setScope] = useState<DeletionRequestScope>('all_recordings');
  const [selectedSessionId, setSelectedSessionId] = useState('');
  const [reason, setReason] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [formError, setFormError] = useState('');

  const load = useCallback(async () => {
    setLoading(true);
    setLoadError('');
    try {
      const [reqList, completedSessions] = await Promise.all([
        deletionRequestService.listMine(),
        sessionService.getUserSessions('completed').catch(() => [] as SessionHistoryItem[]),
      ]);
      setRequests(reqList);
      setSessions(completedSessions);
    } catch (cause) {
      setLoadError(
        errorMessage(cause, 'No se pudo cargar tu historial de solicitudes de privacidad.'),
      );
    } finally {
      setLoading(false);
      setHasLoaded(true);
    }
  }, []);

  useEffect(() => {
    void Promise.resolve().then(load);
  }, [load]);

  const validation = validateDeletionRequestDraft({
    scope,
    sessionId: scope === 'single_session' ? selectedSessionId : null,
    reason,
  });

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setFormError('');

    if (!validation.valid || !validation.payload) {
      setFormError(validation.error || 'Revisa los datos antes de enviar la solicitud.');
      return;
    }

    const scopeLabel = formatDeletionScopeLabel(validation.payload.scope);
    const confirmMsg =
      validation.payload.scope === 'full_account'
        ? `¿Enviar solicitud de "${scopeLabel}"?\n\nCuando sea aprobada por el equipo de privacidad, se eliminarán todas tus grabaciones, reportes y transcripciones y tu cuenta será anonimizada y deshabilitada de forma irreversible.`
        : `¿Enviar solicitud de borrado (${scopeLabel})?\n\nCuando sea aprobada, los videos, reportes y transcripciones comprendidos se eliminarán de forma permanente.`;

    if (!await confirmAction(confirmMsg)) return;

    setSubmitting(true);
    try {
      await deletionRequestService.createMine(validation.payload);
      setReason('');
      setSelectedSessionId('');
      notifySuccess(
        'Solicitud registrada correctamente. Puedes seguir su estado en el historial inferior.',
      );
      await load();
    } catch (cause) {
      setFormError(errorMessage(cause, 'No se pudo registrar tu solicitud de borrado.'));
    } finally {
      setSubmitting(false);
    }
  };

  if (loading && !hasLoaded) return (
    <div className="canvas-content" aria-busy="true">
      <LoadingView title="Cargando privacidad…" description="Consultando tus solicitudes y sesiones disponibles." />
    </div>
  );

  return (
    <div className="canvas-content" style={{ maxWidth: '960px', margin: '0 auto' }}>
      <div
        className="master-heading"
        style={{ marginBottom: '20px', alignItems: 'flex-start' }}
      >
        <div>
          <h2 style={{ display: 'flex', alignItems: 'center', gap: '8px', margin: 0 }}>
            <Shield size={22} aria-hidden="true" />
            Privacidad y mis datos (UK GDPR)
          </h2>
          <p className="legend" style={{ marginTop: '6px' }}>
            Ejerce tu derecho de supresión (Art. 17 UK GDPR) solicitando la eliminación de una
            sesión específica, todas tus grabaciones o tu cuenta completa.
          </p>
        </div>
        <button
          type="button"
          className="btn ghost"
          disabled={loading}
          onClick={() => void load()}
        >
          {loading ? 'Actualizando…' : 'Actualizar'}
        </button>
      </div>


      <section className="card" style={{ padding: '20px', marginBottom: '20px' }}>
        <h3 style={{ marginTop: 0, marginBottom: '6px' }}>Nueva solicitud de borrado</h3>
        <p className="legend" style={{ marginTop: 0, marginBottom: '16px' }}>
          Las solicitudes quedan registradas en auditoría y son revisadas por el equipo de
          privacidad antes de ejecutar el borrado permanente.
        </p>

        {formError && (
          <p className="master-error" role="alert">
            {formError}
          </p>
        )}

        <form onSubmit={handleSubmit} noValidate>
          <fieldset className="master-fieldset" disabled={submitting}>
            <div style={{ display: 'grid', gap: '10px', marginBottom: '16px' }}>
              <label
                style={{
                  display: 'flex',
                  gap: '10px',
                  alignItems: 'flex-start',
                  padding: '12px 14px',
                  borderRadius: '10px',
                  border:
                    scope === 'single_session'
                      ? '1px solid var(--accent)'
                      : '1px solid var(--line)',
                  cursor: 'pointer',
                }}
              >
                <input
                  type="radio"
                  name="deletion-scope"
                  value="single_session"
                  checked={scope === 'single_session'}
                  onChange={() => {
                    setScope('single_session');
                    setFormError('');
                  }}
                />
                <span>
                  <strong>Una sesión específica</strong>
                  <span className="legend" style={{ display: 'block', marginTop: '2px' }}>
                    Elimina el video, evidencia QA, transcripción y reporte de una práctica
                    puntual manteniendo el resto de tu historial.
                  </span>
                </span>
              </label>

              <label
                style={{
                  display: 'flex',
                  gap: '10px',
                  alignItems: 'flex-start',
                  padding: '12px 14px',
                  borderRadius: '10px',
                  border:
                    scope === 'all_recordings'
                      ? '1px solid var(--accent)'
                      : '1px solid var(--line)',
                  cursor: 'pointer',
                }}
              >
                <input
                  type="radio"
                  name="deletion-scope"
                  value="all_recordings"
                  checked={scope === 'all_recordings'}
                  onChange={() => {
                    setScope('all_recordings');
                    setFormError('');
                  }}
                />
                <span>
                  <strong>Todas mis grabaciones e historial</strong>
                  <span className="legend" style={{ display: 'block', marginTop: '2px' }}>
                    Elimina todas tus sesiones, videos, transcripciones y reportes, conservando tu
                    cuenta activa para futuras prácticas.
                  </span>
                </span>
              </label>

              <label
                style={{
                  display: 'flex',
                  gap: '10px',
                  alignItems: 'flex-start',
                  padding: '12px 14px',
                  borderRadius: '10px',
                  border:
                    scope === 'full_account'
                      ? '1px solid #ef4444'
                      : '1px solid var(--line)',
                  cursor: 'pointer',
                }}
              >
                <input
                  type="radio"
                  name="deletion-scope"
                  value="full_account"
                  checked={scope === 'full_account'}
                  onChange={() => {
                    setScope('full_account');
                    setFormError('');
                  }}
                />
                <span>
                  <strong>Cuenta completa y todos mis datos</strong>
                  <span className="legend" style={{ display: 'block', marginTop: '2px' }}>
                    Derecho al olvido total: elimina todas tus sesiones/videos/reportes, cancela
                    prácticas agendadas y anonimiza y deshabilita permanentemente tu cuenta.
                  </span>
                </span>
              </label>
            </div>

            {scope === 'single_session' && (
              <div style={{ marginBottom: '16px' }}>
                <label htmlFor="deletion-session-select">
                  Sesión a eliminar *
                  <select
                    id="deletion-session-select"
                    className="field"
                    value={selectedSessionId}
                    onChange={(event) => {
                      setSelectedSessionId(event.target.value);
                      setFormError('');
                    }}
                    style={{ marginTop: '6px' }}
                  >
                    <option value="">Selecciona una sesión completada…</option>
                    {sessions.map((sess) => (
                      <option key={sess.sessionId} value={sess.sessionId}>
                        {sess.scenarioTitle || 'Simulación de vocería'} ·{' '}
                        {formatDateTime(sess.practicedAt || sess.createdAt || null)}
                      </option>
                    ))}
                  </select>
                </label>
                {!loading && sessions.length === 0 && (
                  <p className="legend" style={{ marginTop: '6px' }}>
                    No tienes sesiones completadas disponibles para seleccionar.
                  </p>
                )}
              </div>
            )}

            <div style={{ marginBottom: '16px' }}>
              <label htmlFor="deletion-reason">
                Motivo (opcional, máx. {DELETION_MAX_REASON_LEN} caracteres)
                <textarea
                  id="deletion-reason"
                  className="field"
                  rows={3}
                  maxLength={DELETION_MAX_REASON_LEN}
                  placeholder="Ejemplo: ya concluí el programa de vocería y deseo eliminar mis grabaciones biométricas."
                  value={reason}
                  onChange={(event) => setReason(event.target.value)}
                  style={{ marginTop: '6px' }}
                />
              </label>
            </div>

            <div className="master-actions">
              <button
                type="submit"
                className="btn pri"
                disabled={submitting || !validation.valid}
              >
                <Trash2 size={15} aria-hidden="true" />{' '}
                {submitting ? 'Enviando solicitud…' : 'Enviar solicitud de borrado'}
              </button>
            </div>
          </fieldset>
        </form>
      </section>

      <section className="card" style={{ padding: '20px' }}>
        <h3 style={{ marginTop: 0, marginBottom: '12px' }}>Mis solicitudes registradas</h3>

        {loading ? (
          <LoadingView title="Actualizando solicitudes…" description="Consultando el estado de tus solicitudes de privacidad." />
        ) : loadError ? (
          <div className="master-error" role="alert">
            <p>{loadError}</p>
            <button type="button" className="btn ghost" onClick={() => void load()}>
              Reintentar
            </button>
          </div>
        ) : requests.length === 0 ? (
          <p className="legend">No has enviado solicitudes de borrado hasta ahora.</p>
        ) : (
          <div className="master-table-wrap">
            <table className="master-table">
              <thead>
                <tr>
                  <th>Fecha</th>
                  <th>Alcance</th>
                  <th>Estado</th>
                  <th>Resolución / Resumen</th>
                </tr>
              </thead>
              <tbody>
                {requests.map((item) => (
                  <tr key={item.id}>
                    <td>{formatDateTime(item.requestedAt)}</td>
                    <td>
                      <strong>{formatDeletionScopeLabel(item.scope)}</strong>
                      {item.scenarioTitle && (
                        <div className="legend">{item.scenarioTitle}</div>
                      )}
                      {item.reason && <div className="legend">Motivo: {item.reason}</div>}
                    </td>
                    <td>
                      <span
                        className={`client-status ${
                          item.status === 'completed'
                            ? 'active'
                            : item.status === 'rejected'
                            ? 'suspended'
                            : ''
                        }`}
                      >
                        {formatDeletionStatusLabel(item.status)}
                      </span>
                    </td>
                    <td>
                      {item.status === 'pending' ? (
                        <span className="legend">En espera de revisión de privacidad</span>
                      ) : (
                        <>
                          {item.resolutionNote && <div>{item.resolutionNote}</div>}
                          {item.executionSummary && (
                            <div className="legend">
                              {formatExecutionSummary(item.executionSummary)}
                            </div>
                          )}
                          {item.processedAt && (
                            <div className="legend">
                              Procesada: {formatDateTime(item.processedAt)}
                            </div>
                          )}
                        </>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
};
