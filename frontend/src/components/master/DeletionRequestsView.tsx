'use client';

import { useConfirm } from '../../context/ConfirmContext';

import React, { useCallback, useEffect, useState } from 'react';
import { CheckCircle2, ShieldAlert, XCircle } from 'lucide-react';
import type {
  ClientInfo,
  DeletionRequestStatus,
  MasterDeletionRequest,
} from '../../types/api';
import { ApiError } from '../../services/apiClient';
import { clientService } from '../../services/clientService';
import { deletionRequestService } from '../../services/deletionRequestService';
import { useDangerToast } from '../../context/ToastContext';
import { LoadingView } from '../common/LoadingView';
import {
  DELETION_MAX_RESOLUTION_NOTE_LEN,
  DELETION_MIN_REJECTION_NOTE_LEN,
  formatDeletionScopeLabel,
  formatDeletionStatusLabel,
  formatExecutionSummary,
  validateDeletionProcessDraft,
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

export const DeletionRequestsView: React.FC = () => {
  const confirmAction = useConfirm();
  const notifyDanger = useDangerToast();
  const [items, setItems] = useState<MasterDeletionRequest[]>([]);
  const [clients, setClients] = useState<ClientInfo[]>([]);
  const [statusFilter, setStatusFilter] = useState<DeletionRequestStatus | 'all'>('pending');
  const [clientFilter, setClientFilter] = useState('');
  const [loading, setLoading] = useState(true);
  const [hasLoaded, setHasLoaded] = useState(false);
  const [loadError, setLoadError] = useState('');

  const [notesById, setNotesById] = useState<Record<string, string>>({});
  const [processingId, setProcessingId] = useState<string | null>(null);
  const [actionError, setActionError] = useState('');

  const load = useCallback(async () => {
    setLoading(true);
    setLoadError('');
    try {
      const [reqs, clientList] = await Promise.all([
        deletionRequestService.listForMaster({
          status: statusFilter,
          clientId: clientFilter || null,
          limit: 50,
        }),
        clientService.list().catch(() => [] as ClientInfo[]),
      ]);
      setItems(reqs);
      setClients(clientList);
    } catch (cause) {
      setLoadError(
        errorMessage(cause, 'No se pudo cargar la cola de solicitudes de borrado.'),
      );
    } finally {
      setLoading(false);
      setHasLoaded(true);
    }
  }, [statusFilter, clientFilter]);

  useEffect(() => {
    void Promise.resolve().then(load);
  }, [load]);

  const handleProcess = async (
    request: MasterDeletionRequest,
    decision: 'approve' | 'reject',
  ) => {
    setActionError('');
    const note = notesById[request.id] ?? '';
    const validation = validateDeletionProcessDraft({ decision, resolutionNote: note });
    if (!validation.valid || !validation.payload) {
      setActionError(validation.error);
      return;
    }

    const scopeLabel = formatDeletionScopeLabel(request.scope);
    const confirmText =
      decision === 'approve'
        ? `¿Aprobar y ejecutar ahora el borrado (${scopeLabel}) de ${request.subjectDisplayName}?\n\nEsta operación eliminará permanentemente los videos en recordings/ y labeling-evidence/, reportes JSON y transcripciones en SQL${
            request.scope === 'full_account'
              ? ', y anonimizará y deshabilitará la cuenta del usuario'
              : ''
          }.`
        : `¿Rechazar la solicitud de ${request.subjectDisplayName} con la justificación indicada?`;

    if (!await confirmAction(confirmText)) return;

    setProcessingId(request.id);
    try {
      const updated = await deletionRequestService.processForMaster(
        request.id,
        validation.payload,
      );
      notifyDanger(
        decision === 'approve'
          ? `Solicitud completada: ${formatExecutionSummary(updated.executionSummary)}.`
          : `Solicitud de ${request.subjectDisplayName} rechazada y registrada en auditoría.`,
      );
      setNotesById((prev) => {
        const next = { ...prev };
        delete next[request.id];
        return next;
      });
      await load();
    } catch (cause) {
      setActionError(errorMessage(cause, 'No se pudo procesar la solicitud de borrado.'));
    } finally {
      setProcessingId(null);
    }
  };

  if (loading && !hasLoaded) return (
    <div className="canvas-content" aria-busy="true">
      <LoadingView title="Cargando privacidad…" description="Consultando las solicitudes de borrado y sus estados." />
    </div>
  );

  return (
    <div className="canvas-content">
      <div className="master-heading">
        <div>
          <h1 style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
            <ShieldAlert size={24} aria-hidden="true" />
            Solicitudes de borrado UK GDPR
          </h1>
          <p className="legend">
            Revisa y ejecuta solicitudes de derecho al olvido (Art. 17) con eliminación auditable
            de grabaciones, evidencia QA, reportes y anonimización de cuentas.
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

      {actionError && (
        <p className="master-error" role="alert">
          {actionError}
        </p>
      )}

      <section className="card" style={{ marginBottom: '18px' }}>
        <div
          style={{
            display: 'flex',
            gap: '12px',
            flexWrap: 'wrap',
            alignItems: 'flex-end',
          }}
        >
          <label htmlFor="deletion-status-filter">
            Estado
            <select
              id="deletion-status-filter"
              className="field"
              value={statusFilter}
              onChange={(event) =>
                setStatusFilter(event.target.value as DeletionRequestStatus | 'all')
              }
            >
              <option value="pending">Pendientes</option>
              <option value="completed">Completadas</option>
              <option value="rejected">Rechazadas</option>
              <option value="all">Todas</option>
            </select>
          </label>

          <label htmlFor="deletion-client-filter">
            Empresa
            <select
              id="deletion-client-filter"
              className="field"
              value={clientFilter}
              onChange={(event) => setClientFilter(event.target.value)}
            >
              <option value="">Todas las empresas</option>
              {clients.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </select>
          </label>
        </div>
      </section>

      <section className="card" aria-labelledby="deletion-queue-title">
        <div className="master-heading">
          <h3 id="deletion-queue-title">Cola de solicitudes</h3>
          <span className="client-count">
            {items.length} {items.length === 1 ? 'solicitud' : 'solicitudes'}
          </span>
        </div>

        {loading ? (
          <LoadingView title="Actualizando solicitudes de borrado…" description="Consultando la cola de privacidad." />
        ) : loadError ? (
          <div className="master-error" role="alert">
            <p>{loadError}</p>
            <button type="button" className="btn ghost" onClick={() => void load()}>
              Reintentar
            </button>
          </div>
        ) : items.length === 0 ? (
          <p className="spokesperson-empty">
            No hay solicitudes de borrado para los filtros seleccionados.
          </p>
        ) : (
          <div className="master-table-wrap">
            <table className="master-table">
              <thead>
                <tr>
                  <th>Solicitante / Empresa</th>
                  <th>Alcance y motivo</th>
                  <th>Estado</th>
                  <th>Gestión / Auditoría</th>
                </tr>
              </thead>
              <tbody>
                {items.map((req) => {
                  const busy = processingId === req.id;
                  return (
                    <tr key={req.id}>
                      <td>
                        <strong>{req.subjectDisplayName}</strong>
                        {req.subjectEmail && (
                          <div className="legend">{req.subjectEmail}</div>
                        )}
                        <div className="legend">
                          Empresa: {req.clientName || req.clientId}
                        </div>
                        <div className="legend">
                          Solicitada: {formatDateTime(req.requestedAt)}
                        </div>
                      </td>

                      <td>
                        <strong>{formatDeletionScopeLabel(req.scope)}</strong>
                        {req.scenarioTitle && (
                          <div className="legend">Sesión: {req.scenarioTitle}</div>
                        )}
                        {req.reason ? (
                          <div className="legend">Motivo: {req.reason}</div>
                        ) : (
                          <div className="legend">Sin motivo adicional</div>
                        )}
                      </td>

                      <td>
                        <span
                          className={`client-status ${
                            req.status === 'completed'
                              ? 'active'
                              : req.status === 'rejected'
                              ? 'suspended'
                              : ''
                          }`}
                        >
                          {formatDeletionStatusLabel(req.status)}
                        </span>
                      </td>

                      <td style={{ minWidth: '280px' }}>
                        {req.status === 'pending' ? (
                          <div style={{ display: 'grid', gap: '8px' }}>
                            <input
                              type="text"
                              className="field"
                              maxLength={DELETION_MAX_RESOLUTION_NOTE_LEN}
                              disabled={busy}
                              placeholder={`Nota (opcional al aprobar; mín. ${DELETION_MIN_REJECTION_NOTE_LEN} car. al rechazar)`}
                              value={notesById[req.id] ?? ''}
                              onChange={(event) =>
                                setNotesById((prev) => ({
                                  ...prev,
                                  [req.id]: event.target.value,
                                }))
                              }
                            />
                            <div className="master-actions">
                              <button
                                type="button"
                                className="btn pri"
                                disabled={busy}
                                onClick={() => void handleProcess(req, 'approve')}
                              >
                                <CheckCircle2 size={15} aria-hidden="true" />{' '}
                                {busy ? 'Procesando…' : 'Aprobar y borrar'}
                              </button>
                              <button
                                type="button"
                                className="btn ghost"
                                disabled={busy}
                                onClick={() => void handleProcess(req, 'reject')}
                              >
                                <XCircle size={15} aria-hidden="true" /> Rechazar
                              </button>
                            </div>
                          </div>
                        ) : (
                          <div>
                            {req.resolutionNote && <div>{req.resolutionNote}</div>}
                            {req.executionSummary && (
                              <div className="legend">
                                {formatExecutionSummary(req.executionSummary)}
                              </div>
                            )}
                            <div className="legend">
                              {req.processedByName ? `Por ${req.processedByName} · ` : ''}
                              {formatDateTime(req.processedAt)}
                            </div>
                          </div>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
};
