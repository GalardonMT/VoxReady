'use client';

import React, { FormEvent, useCallback, useEffect, useRef, useState } from 'react';
import { ArrowLeft, History, Play, ShieldCheck, Trash2 } from 'lucide-react';
import type {
  ClientInfo,
  MasterRetentionPolicyResponse,
  RetentionAuditEventItem,
  RetentionKeepMode,
  RetentionSweepSummary,
} from '../../types/api';
import { ApiError } from '../../services/apiClient';
import { retentionPolicyService } from '../../services/retentionPolicyService';
import {
  RETENTION_MAX_TERM_DAYS,
  RETENTION_MIN_TERM_DAYS,
  RETENTION_TERM_PRESETS,
  formatKeepModeLabel,
  hasRetentionDraftChanged,
  validateRetentionDraft,
} from '../../services/retentionPolicyRules';

function errorMessage(cause: unknown, fallback: string): string {
  if (cause instanceof ApiError && cause.problem.status === 403) {
    return 'Tu usuario no tiene permisos para administrar políticas de retención.';
  }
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

export const ClientRetentionPolicyView: React.FC<{
  client: ClientInfo;
  onBack: () => void;
}> = ({ client, onBack }) => {
  const [policyData, setPolicyData] = useState<MasterRetentionPolicyResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState('');
  const [keep, setKeep] = useState<RetentionKeepMode>('full_recording');
  const [termDaysInput, setTermDaysInput] = useState<string>('30');
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState('');
  const [notice, setNotice] = useState('');
  const [sweepRunning, setSweepRunning] = useState(false);
  const [sweepError, setSweepError] = useState('');
  const [sweepResult, setSweepResult] = useState<RetentionSweepSummary | null>(null);
  const [auditEvents, setAuditEvents] = useState<RetentionAuditEventItem[]>([]);
  const [auditLoading, setAuditLoading] = useState(false);
  const requestId = useRef(0);

  const loadAudit = useCallback(async () => {
    setAuditLoading(true);
    try {
      const res = await retentionPolicyService.listRuns(client.id, 15);
      setAuditEvents(res.items || []);
    } catch {
      // No bloquear la vista principal si falla la lectura secundaria del historial de purgas.
    } finally {
      setAuditLoading(false);
    }
  }, [client.id]);

  const syncDraft = (data: MasterRetentionPolicyResponse) => {
    setKeep(data.current.keep);
    setTermDaysInput(
      data.current.keep === 'full_recording'
        ? String(data.current.termDays ?? 30)
        : '30',
    );
  };

  const load = useCallback(async () => {
    const request = ++requestId.current;
    setLoading(true);
    setLoadError('');
    try {
      const data = await retentionPolicyService.getForClient(client.id);
      if (request === requestId.current) {
        setPolicyData(data);
        syncDraft(data);
      }
    } catch (cause) {
      if (request === requestId.current) {
        setLoadError(
          errorMessage(cause, 'No se pudo cargar la política de retención de la empresa.'),
        );
      }
    } finally {
      if (request === requestId.current) {
        setLoading(false);
      }
    }
  }, [client.id]);

  useEffect(() => {
    let active = true;
    void Promise.resolve().then(() => {
      if (active) {
        void load();
        void loadAudit();
      }
    });
    return () => {
      active = false;
      requestId.current += 1;
    };
  }, [load, loadAudit]);

  const handleRunSweep = async (dryRun: boolean) => {
    setSweepError('');
    if (!dryRun) {
      const confirmed = window.confirm(
        `¿Ejecutar la purga real de grabaciones vencidas o "solo métricas" para ${client.name}?\n\nSe eliminarán permanentemente los videos elegibles en Azure Blob Storage (sin borrar métricas ni transcripciones, y protegiendo microlecciones y casos de etiquetado pendientes).`,
      );
      if (!confirmed) return;
    }

    setSweepRunning(true);
    try {
      const result = await retentionPolicyService.runSweep({
        dryRun,
        clientId: client.id,
        batchSize: 50,
      });
      setSweepResult(result);
      if (!dryRun) {
        await loadAudit();
      }
    } catch (cause) {
      setSweepError(
        errorMessage(
          cause,
          dryRun
            ? 'No se pudo ejecutar la simulación de purga.'
            : 'No se pudo ejecutar la purga de grabaciones.',
        ),
      );
    } finally {
      setSweepRunning(false);
    }
  };

  const formatAuditLabel = (eventType: string): string => {
    if (eventType === 'retention_media_purged') return 'Video de sesión purgado';
    if (eventType === 'retention_evidence_purged') return 'Evidencia de etiquetado purgada';
    if (eventType === 'retention_job_completed') return 'Barrido de retención completado';
    return eventType;
  };

  const validation = validateRetentionDraft(
    keep,
    keep === 'full_recording' ? termDaysInput : null,
  );
  const current = policyData?.current ?? null;
  const isDirty =
    current !== null &&
    validation.valid &&
    validation.payload !== null &&
    hasRetentionDraftChanged(current, validation.payload.keep, validation.payload.termDays);

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setSaveError('');
    setNotice('');

    if (!validation.valid || !validation.payload || !current) {
      setSaveError(validation.error || 'Revisa los valores de la política antes de guardar.');
      return;
    }

    const summary = formatKeepModeLabel(
      validation.payload.keep,
      validation.payload.termDays,
    );
    const confirmationText =
      validation.payload.keep === 'metrics_only'
        ? `¿Guardar la nueva política "${summary}" para ${client.name}?\n\nEsto emitirá una nueva versión auditable, exigirá re-consentimiento en sesiones en espera y bloqueará de inmediato la reproducción de video en reportes.`
        : `¿Guardar la nueva política "${summary}" para ${client.name}?\n\nEsto emitirá una nueva versión auditable para las próximas sesiones y aplicará el límite más restrictivo sobre grabaciones anteriores.`;

    if (!window.confirm(confirmationText)) return;

    setSaving(true);
    try {
      const updated = await retentionPolicyService.updateForClient(
        client.id,
        validation.payload,
      );
      setPolicyData(updated);
      syncDraft(updated);
      setNotice(
        updated.changed === false
          ? `La empresa ya tenía activa la versión ${updated.current.version} con estos mismos parámetros.`
          : `Política actualizada correctamente: versión ${updated.current.version} vigente desde ahora.`,
      );
    } catch (cause) {
      setSaveError(errorMessage(cause, 'No se pudo actualizar la política de retención.'));
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="canvas-content client-detail-page">
      <nav aria-label="Volver a clientes">
        <button type="button" className="client-back" onClick={onBack}>
          <ArrowLeft size={16} aria-hidden="true" /> Volver a clientes
        </button>
      </nav>

      <div className="client-detail-heading">
        <div>
          <p className="client-eyebrow">
            GESTIÓN DE CLIENTES <span>/</span> {client.name}
          </p>
          <h2>Política de retención UK GDPR · {client.name}</h2>
          <p>
            Define qué evidencias se conservan y durante cuántos días, manteniendo un historial
            versionado y auditable.
          </p>
        </div>
        <div className="client-heading-icon">
          <ShieldCheck size={24} aria-hidden="true" />
        </div>
      </div>

      {notice && (
        <p className="master-success" role="status" aria-live="polite">
          {notice}
        </p>
      )}

      {loading ? (
        <div className="card client-detail-card" role="status">
          Cargando política de retención…
        </div>
      ) : loadError ? (
        <div className="card client-detail-card master-error" role="alert">
          <p>{loadError}</p>
          <button type="button" className="btn ghost" onClick={() => void load()}>
            Reintentar
          </button>
        </div>
      ) : (
        policyData &&
        current && (
          <>
            <section className="card client-detail-card" aria-labelledby="retention-current-title">
              <div className="client-section-heading">
                <span className="client-section-icon">
                  <ShieldCheck size={19} aria-hidden="true" />
                </span>
                <div>
                  <h3 id="retention-current-title">Configuración vigente</h3>
                  <p>
                    Versión activa: <strong>{current.version}</strong>
                    {current.isDefault
                      ? ' (valor por defecto de plataforma; aún sin versión guardada para esta empresa)'
                      : ` · vigente desde ${formatDateTime(current.effectiveFrom)}`}
                  </p>
                </div>
                <span className="client-count">
                  {formatKeepModeLabel(current.keep, current.termDays)}
                </span>
              </div>

              <form onSubmit={handleSubmit} noValidate>
                {saveError && (
                  <p className="master-error" role="alert">
                    {saveError}
                  </p>
                )}

                <fieldset className="master-fieldset" disabled={saving}>
                  <div style={{ display: 'grid', gap: '12px', marginBottom: '16px' }}>
                    <label
                      style={{
                        display: 'flex',
                        gap: '10px',
                        alignItems: 'flex-start',
                        padding: '12px 14px',
                        borderRadius: '10px',
                        border:
                          keep === 'full_recording'
                            ? '1px solid var(--accent)'
                            : '1px solid var(--line)',
                        cursor: 'pointer',
                      }}
                    >
                      <input
                        type="radio"
                        name="retention-keep"
                        value="full_recording"
                        checked={keep === 'full_recording'}
                        onChange={() => {
                          setKeep('full_recording');
                          setSaveError('');
                          setNotice('');
                        }}
                      />
                      <span>
                        <strong>Conservar grabación completa</strong>
                        <span className="legend" style={{ display: 'block', marginTop: '2px' }}>
                          Permite reproducir el video en el reporte del vocero hasta que venza el
                          plazo configurado ({RETENTION_MIN_TERM_DAYS}–{RETENTION_MAX_TERM_DAYS} días).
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
                          keep === 'metrics_only'
                            ? '1px solid var(--accent)'
                            : '1px solid var(--line)',
                        cursor: 'pointer',
                      }}
                    >
                      <input
                        type="radio"
                        name="retention-keep"
                        value="metrics_only"
                        checked={keep === 'metrics_only'}
                        onChange={() => {
                          setKeep('metrics_only');
                          setSaveError('');
                          setNotice('');
                        }}
                      />
                      <span>
                        <strong>Solo métricas y transcripción</strong>
                        <span className="legend" style={{ display: 'block', marginTop: '2px' }}>
                          No conserva acceso permanente al video. Bloquea de inmediato la
                          reproducción de grabaciones en reportes bajo el principio de minimización
                          de datos.
                        </span>
                      </span>
                    </label>
                  </div>

                  {keep === 'full_recording' && (
                    <div style={{ marginBottom: '16px' }}>
                      <label htmlFor="retention-term-days">
                        Plazo de retención (días) *
                        <input
                          id="retention-term-days"
                          name="termDays"
                          className="field"
                          type="number"
                          inputMode="numeric"
                          min={RETENTION_MIN_TERM_DAYS}
                          max={RETENTION_MAX_TERM_DAYS}
                          step={1}
                          value={termDaysInput}
                          onChange={(event) => {
                            setTermDaysInput(event.target.value);
                            setSaveError('');
                            setNotice('');
                          }}
                          style={{ maxWidth: '200px', marginTop: '6px' }}
                        />
                      </label>

                      <div
                        style={{
                          display: 'flex',
                          flexWrap: 'wrap',
                          gap: '8px',
                          marginTop: '10px',
                        }}
                      >
                        {RETENTION_TERM_PRESETS.map((days) => (
                          <button
                            key={days}
                            type="button"
                            className={`btn ${termDaysInput === String(days) ? 'pri' : 'ghost'}`}
                            onClick={() => {
                              setTermDaysInput(String(days));
                              setSaveError('');
                              setNotice('');
                            }}
                          >
                            {days} días
                          </button>
                        ))}
                      </div>

                      {!validation.valid && validation.error && (
                        <p
                          role="alert"
                          style={{ color: '#ef4444', fontSize: '12.5px', marginTop: '8px' }}
                        >
                          {validation.error}
                        </p>
                      )}
                    </div>
                  )}

                  <div className="master-actions">
                    <button
                      type="button"
                      className="btn ghost"
                      disabled={saving}
                      onClick={() => {
                        syncDraft(policyData);
                        setSaveError('');
                        setNotice('');
                      }}
                    >
                      Restablecer
                    </button>
                    <button
                      type="submit"
                      className="btn pri"
                      disabled={saving || !validation.valid || !isDirty}
                    >
                      {saving ? 'Guardando versión…' : 'Publicar nueva versión'}
                    </button>
                  </div>
                </fieldset>
              </form>
            </section>

            <section className="card client-detail-card" aria-labelledby="retention-history-title">
              <div className="client-section-heading">
                <span className="client-section-icon">
                  <History size={19} aria-hidden="true" />
                </span>
                <div>
                  <h3 id="retention-history-title">Historial auditable de versiones</h3>
                  <p>
                    Cada cambio desactiva la versión previa y crea un registro inmutable en
                    auditoría.
                  </p>
                </div>
                <span className="client-count">
                  {policyData.history.length}{' '}
                  {policyData.history.length === 1 ? 'versión' : 'versiones'}
                </span>
              </div>

              {policyData.history.length === 0 ? (
                <p className="spokesperson-empty">
                  Aún no hay versiones personalizadas guardadas para esta empresa. Actualmente se
                  aplica el valor por defecto ({current.version} ·{' '}
                  {formatKeepModeLabel(current.keep, current.termDays)}).
                </p>
              ) : (
                <div className="master-table-wrap">
                  <table className="master-table client-detail-table">
                    <thead>
                      <tr>
                        <th>Versión</th>
                        <th>Política</th>
                        <th>Vigencia</th>
                        <th>Registrada por</th>
                        <th>Estado</th>
                      </tr>
                    </thead>
                    <tbody>
                      {policyData.history.map((item) => (
                        <tr key={item.id}>
                          <td>
                            <strong>{item.version}</strong>
                          </td>
                          <td>{formatKeepModeLabel(item.keep, item.termDays)}</td>
                          <td>{formatDateTime(item.effectiveFrom)}</td>
                          <td>{item.createdByName || item.createdByEmail || 'Maestro'}</td>
                          <td>
                            <span
                              className={`client-status ${item.isCurrent ? 'active' : 'suspended'}`}
                            >
                              {item.isCurrent ? 'Vigente' : 'Histórica'}
                            </span>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </section>

            <section className="card client-detail-card" aria-labelledby="retention-purge-title">
              <div className="client-section-heading">
                <span className="client-section-icon">
                  <Trash2 size={19} aria-hidden="true" />
                </span>
                <div>
                  <h3 id="retention-purge-title">Purga automática de videos y auditoría</h3>
                  <p>
                    Elimina únicamente los archivos de video vencidos o bajo política de solo
                    métricas, preservando métricas, transcripciones, microlecciones y casos de
                    etiquetado pendientes.
                  </p>
                </div>
              </div>

              {sweepError && (
                <p className="master-error" role="alert">
                  {sweepError}
                </p>
              )}

              <div className="master-actions" style={{ marginBottom: '16px' }}>
                <button
                  type="button"
                  className="btn"
                  disabled={sweepRunning}
                  onClick={() => void handleRunSweep(true)}
                >
                  <Play size={15} aria-hidden="true" />{' '}
                  {sweepRunning ? 'Evaluando…' : 'Simular purga (Dry-run)'}
                </button>
                <button
                  type="button"
                  className="btn pri"
                  disabled={sweepRunning}
                  onClick={() => void handleRunSweep(false)}
                >
                  <Trash2 size={15} aria-hidden="true" />{' '}
                  {sweepRunning ? 'Ejecutando…' : 'Ejecutar purga de videos'}
                </button>
              </div>

              {sweepResult && (
                <div
                  role="status"
                  style={{
                    padding: '12px 14px',
                    borderRadius: '10px',
                    border: '1px solid var(--line)',
                    background: 'var(--soft)',
                    marginBottom: '16px',
                    fontSize: '13px',
                  }}
                >
                  <strong>
                    {sweepResult.dryRun
                      ? 'Resultado de simulación (sin borrados):'
                      : 'Resultado de purga ejecutada:'}
                  </strong>{' '}
                  estado <code>{sweepResult.status}</code> · sesiones evaluadas:{' '}
                  <strong>{sweepResult.sessionsScanned}</strong> · videos elegibles:{' '}
                  <strong>{sweepResult.sessionsEligible}</strong>
                  {!sweepResult.dryRun && (
                    <>
                      {' '}
                      · sesiones purgadas: <strong>{sweepResult.sessionsPurged}</strong> · blobs
                      eliminados: <strong>{sweepResult.blobsDeleted}</strong>
                    </>
                  )}{' '}
                  · evidencias QA elegibles:{' '}
                  <strong>{sweepResult.labelingEvidenceEligible}</strong>
                  {!sweepResult.dryRun && (
                    <>
                      {' '}
                      (purgadas: <strong>{sweepResult.labelingEvidencePurged}</strong>)
                    </>
                  )}{' '}
                  · casos QA pendientes protegidos:{' '}
                  <strong>{sweepResult.labelingPendingPreserved}</strong>
                  {sweepResult.errors.length > 0 && (
                    <span style={{ color: '#ef4444' }}>
                      {' '}
                      · errores: {sweepResult.errors.length}
                    </span>
                  )}
                </div>
              )}

              <h4 style={{ margin: '0 0 8px' }}>Auditoría reciente de purgas</h4>
              {auditLoading ? (
                <p className="legend" role="status">
                  Cargando eventos de auditoría…
                </p>
              ) : auditEvents.length === 0 ? (
                <p className="spokesperson-empty">
                  Aún no hay purgas de video registradas para esta empresa.
                </p>
              ) : (
                <div className="master-table-wrap">
                  <table className="master-table client-detail-table">
                    <thead>
                      <tr>
                        <th>Fecha</th>
                        <th>Evento</th>
                        <th>Detalle</th>
                        <th>Origen</th>
                      </tr>
                    </thead>
                    <tbody>
                      {auditEvents.map((ev) => (
                        <tr key={ev.id}>
                          <td>{formatDateTime(ev.occurredAt)}</td>
                          <td>
                            <strong>{formatAuditLabel(ev.eventType)}</strong>
                          </td>
                          <td>
                            {ev.eventType === 'retention_job_completed'
                              ? `Purgadas: ${String(ev.detail.sessionsPurged ?? 0)} · Blobs: ${String(ev.detail.blobsDeleted ?? 0)} · Evidencia QA: ${String(ev.detail.labelingEvidencePurged ?? 0)}`
                              : `Motivo: ${String(ev.detail.reason ?? '—')}`}
                          </td>
                          <td>{ev.actorName || ev.actorEmail || 'Job automático'}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </section>
          </>
        )
      )}
    </div>
  );
};
