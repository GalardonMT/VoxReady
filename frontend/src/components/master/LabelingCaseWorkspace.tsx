'use client';

import React, { useCallback, useEffect, useReducer, useRef, useState } from 'react';
import { ApiError } from '../../services/apiClient';
import { labelingService } from '../../services/labelingService';
import {
  buildLabelingReviewRequest,
  createLabelingReviewForm,
  editableMetrics,
  hasLabelingReviewChanges,
  labelingReviewReducer,
  validateLabelingReview,
  type LabelingReviewForm,
  type LabelingEditingState,
} from '../../services/labelingReviewModel';
import { formatCaseDateTime, formatDuration, labelingReasonLabel } from '../../services/labelingModel';
import { LABELING_TIME_ZONE } from '../../services/labelingQueueModel';
import { formatDelta, rubricScoreDifference } from '../../services/qualityReviewModel';
import type {
  LabelingCase,
  LabelingCaseDetail,
  LabelingLease,
  LabelingMetric,
  LabelingReview,
  LabelingRubricArea,
} from '../../types/api';
import { LabelingRecordingPlayer } from './LabelingRecordingPlayer';
import styles from './LabelingCaseWorkspace.module.css';
import { LoadingView } from '../common/LoadingView';
import { useToast } from '../../context/ToastContext';

const EMPTY_FORM: LabelingReviewForm = {
  overallComment: '', rubric: {}, metrics: {}, idempotencyKey: '',
};

const RUBRIC_DESCRIPTIONS: Record<LabelingRubricArea['areaKey'], string> = {
  expression: 'Contacto visual, postura y gestos durante la intervención.',
  voice: 'Claridad, ritmo, pausas y seguridad al hablar.',
  coherence: 'Orden de las ideas y consistencia con los mensajes clave.',
  empathy: 'Reconocimiento del impacto en las personas y calidez del mensaje.',
};

const METRIC_DESCRIPTIONS: Record<string, string> = {
  'voice.wpm': 'Cantidad de palabras pronunciadas por minuto.',
  'voice.filler_density': 'Proporción de muletillas en el discurso.',
  'voice.prolonged_pause': 'Silencios de más de 1,5 segundos.',
  'voice.hesitation_pause': 'Titubeos y pausas de entre 0,7 y 1,5 segundos.',
  'voice.phonation_ratio': 'Proporción del tiempo de grabación con voz activa.',
  'voice.asr_confidence': 'Confianza promedio del reconocimiento de voz.',
  'vision.eye_contact': 'Tiempo de mirada hacia la cámara.',
  'vision.posture': 'Estabilidad de la postura de los hombros.',
  'vision.sway_tolerance': 'Variación lateral del movimiento del torso.',
  'content.red_line_cap': 'Límite del puntaje cuando se infringe una línea roja.',
  'empathy.victim_recog': 'Prioridad que el mensaje da a las personas afectadas.',
};

interface WorkspaceProps {
  item: LabelingCase;
  onQueuesChanged: (savedCase: LabelingCase) => Promise<void>;
  onEditingStateChange?: (state: LabelingEditingState) => void;
  onScenarioDetails: () => void;
}

function nextKey(): string {
  return crypto.randomUUID();
}

function problemCode(error: unknown): string | null {
  return error instanceof ApiError ? error.problem.code ?? null : null;
}

function message(error: unknown): string {
  return error instanceof Error ? error.message : 'No fue posible completar la operación.';
}

export function LabelingCaseWorkspace({ item, onQueuesChanged, onEditingStateChange, onScenarioDetails }: WorkspaceProps) {
  const showToast = useToast();
  const [detail, setDetail] = useState<LabelingCaseDetail | null>(null);
  const [reviews, setReviews] = useState<LabelingReview[]>([]);
  const [currentReview, setCurrentReview] = useState<LabelingReview | null>(null);
  const [lease, setLease] = useState<LabelingLease | null>(null);
  const leaseRef = useRef<LabelingLease | null>(null);
  const renewingRef = useRef(false);
  const lastActivityRef = useRef(0);
  const [form, dispatch] = useReducer(labelingReviewReducer, EMPTY_FORM);
  const baselineRef = useRef<LabelingReviewForm>(EMPTY_FORM);
  const editingRef = useRef<LabelingEditingState>({ dirty: false, busy: false });
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [readOnly, setReadOnly] = useState(true);
  const [operationError, setOperationError] = useState<string | null>(null);
  const [conflict, setConflict] = useState<string | null>(null);
  const [now, setNow] = useState(0);

  const reportEditing = useCallback((patch: Partial<LabelingEditingState>) => {
    editingRef.current = { ...editingRef.current, ...patch };
    onEditingStateChange?.(editingRef.current);
  }, [onEditingStateChange]);

  const replaceForm = useCallback((next: LabelingReviewForm) => {
    baselineRef.current = next;
    dispatch({ type: 'replace', form: next });
    reportEditing({ dirty: false });
  }, [reportEditing]);

  const storeLease = (value: LabelingLease | null) => {
    leaseRef.current = value;
    setLease(value);
    if (value) {
      const currentTime = Date.now();
      setNow(currentTime);
      if (!lastActivityRef.current) lastActivityRef.current = currentTime;
    }
  };

  useEffect(() => {
    let ignore = false;
    const controller = new AbortController();

    async function load() {
      try {
        const [loadedDetail, loadedReviews] = await Promise.all([
          labelingService.getDetail(item.caseId, controller.signal),
          labelingService.listReviews(item.caseId, controller.signal),
        ]);
        if (ignore) return;
        const activeReview = loadedReviews.find(review => review.isCurrent) ?? null;
        setDetail(loadedDetail);
        setReviews(loadedReviews);
        setCurrentReview(activeReview);
        replaceForm(createLabelingReviewForm(loadedDetail, activeReview, nextKey()));
        if (loadedDetail.status === 'pending' && loadedDetail.sourceStatus !== 'ambiguous') {
          try {
            const claimed = await labelingService.acquireLease(item.caseId);
            if (!ignore) {
              storeLease(claimed);
              setReadOnly(false);
            } else {
              // A late claim must be released using its own generation/token.
              void labelingService.releaseLease(item.caseId, claimed).catch(() => undefined);
            }
          } catch (claimError) {
            if (!ignore) {
              setReadOnly(true);
              setOperationError(problemCode(claimError) === 'LEASE_CONFLICT'
                ? 'Otro experto está revisando este caso. Puedes consultarlo en modo lectura.'
                : message(claimError));
            }
          }
        } else {
          setReadOnly(true);
        }
      } catch (loadError) {
        if (!ignore) setOperationError(message(loadError));
      } finally {
        if (!ignore) setLoading(false);
      }
    }

    void load();
    return () => {
      ignore = true;
      controller.abort();
      const activeLease = leaseRef.current;
      leaseRef.current = null;
      if (activeLease) void labelingService.releaseLease(item.caseId, activeLease).catch(() => undefined);
    };
  }, [item.caseId, replaceForm]);

  useEffect(() => {
    const timer = window.setInterval(() => {
      const currentTime = Date.now();
      setNow(currentTime);
      const activeLease = leaseRef.current;
      const recentlyActive = currentTime - lastActivityRef.current < 5 * 60 * 1000;
      const nearExpiry = activeLease
        ? Date.parse(activeLease.expiresAt) - currentTime < 5 * 60 * 1000
        : false;
      if (!activeLease || document.visibilityState !== 'visible' || !recentlyActive || !nearExpiry || renewingRef.current) return;
      renewingRef.current = true;
      labelingService.renewLease(item.caseId, activeLease)
        .then(renewed => {
          storeLease(renewed);
          setOperationError(null);
        })
        .catch(renewError => {
          setReadOnly(true);
          setConflict(problemCode(renewError) ?? 'LEASE_RENEWAL_FAILED');
          setOperationError('La reserva expiró o fue reemplazada. Tus cambios se conservaron localmente.');
        })
        .finally(() => { renewingRef.current = false; });
    }, 30_000);
    return () => window.clearInterval(timer);
  }, [item.caseId]);

  const markActivity = () => { lastActivityRef.current = Date.now(); };

  const change = (type: 'rubricValue' | 'rubricComment' | 'metricValue' | 'metricComment', key: string, value: string) => {
    const action = { type, key, value, nextIdempotencyKey: nextKey() };
    reportEditing({ dirty: hasLabelingReviewChanges(labelingReviewReducer(form, action), baselineRef.current) });
    dispatch(action);
    setErrors({});
  };

  const beginNewReview = async () => {
    if (editingRef.current.busy) return;
    reportEditing({ busy: true });
    setOperationError(null);
    setConflict(null);
    try {
      const claimed = await labelingService.acquireLease(item.caseId);
      storeLease(claimed);
      setReadOnly(false);
      showToast('Nueva revisión iniciada. La revisión confirmada permanece intacta hasta guardar.', 'success');
    } catch (claimError) {
      setReadOnly(true);
      setOperationError(problemCode(claimError) === 'LEASE_CONFLICT'
        ? 'Otro experto posee la reserva. El caso permanece en modo lectura.'
        : message(claimError));
    } finally {
      reportEditing({ busy: false });
    }
  };

  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!detail || !lease || readOnly) return;
    const validation = validateLabelingReview(detail, form);
    setErrors(validation);
    if (Object.keys(validation).length) return;
    const request = buildLabelingReviewRequest(
      detail,
      form,
      lease,
      currentReview?.reviewId ?? null,
    );
    setSubmitting(true);
    reportEditing({ busy: true });
    setOperationError(null);
    setConflict(null);
    try {
      const saved = await labelingService.submitReview(item.caseId, request);
      storeLease(null);
      setCurrentReview(saved);
      setReviews(previous => [saved, ...previous.filter(review => review.reviewId !== saved.reviewId)]);
      const summary = {
        reviewId: saved.reviewId, reviewNo: saved.reviewNo,
        reviewerCode: saved.reviewerCode, submittedAt: saved.submittedAt,
      };
      const confirmed = { ...detail, status: 'reviewed' as const, contentRevision: saved.contentRevision, currentReview: summary, latestReview: summary };
      setDetail(previous => previous ? {
        ...previous,
        status: 'reviewed',
        contentRevision: saved.contentRevision,
        currentReview: summary,
        latestReview: summary,
      } : previous);
      replaceForm(createLabelingReviewForm(detail, saved, nextKey()));
      setReadOnly(true);
      showToast(`Revisión #${saved.reviewNo} confirmada. El caso pasó a Revisadas.`, 'success');
      void onQueuesChanged(confirmed);
    } catch (submitError) {
      const code = problemCode(submitError);
      if (submitError instanceof ApiError && submitError.problem.status === 409) {
        setConflict(code ?? 'CONFLICT');
        setOperationError('El caso cambió o la reserva dejó de ser válida. Tus cambios no se descartaron.');
      } else {
        setOperationError(message(submitError));
      }
    } finally {
      setSubmitting(false);
      reportEditing({ busy: false });
    }
  };

  const copyDraft = async () => {
    if (!detail || !lease) return;
    const draft = {
      caseId: item.caseId,
      expectedContentRevision: lease.contentRevision,
      overallComment: form.overallComment,
      rubric: form.rubric,
      metrics: form.metrics,
    };
    try {
      await navigator.clipboard.writeText(JSON.stringify(draft, null, 2));
      showToast('Borrador copiado al portapapeles. No incluye el token de reserva.', 'neutral');
    } catch {
      setOperationError('No fue posible copiar el borrador.');
    }
  };

  const discardAndReload = async () => {
    if (editingRef.current.busy) return;
    reportEditing({ busy: true });
    const oldLease = leaseRef.current;
    storeLease(null);
    if (oldLease) await labelingService.releaseLease(item.caseId, oldLease).catch(() => undefined);
    setLoading(true);
    setConflict(null);
    setOperationError(null);
    try {
      const [loadedDetail, loadedReviews] = await Promise.all([
        labelingService.getDetail(item.caseId),
        labelingService.listReviews(item.caseId),
      ]);
      const activeReview = loadedReviews.find(review => review.isCurrent) ?? null;
      setDetail(loadedDetail);
      setReviews(loadedReviews);
      setCurrentReview(activeReview);
      replaceForm(createLabelingReviewForm(loadedDetail, activeReview, nextKey()));
      setReadOnly(true);
      if (loadedDetail.status === 'pending') {
        const claimed = await labelingService.acquireLease(item.caseId);
        storeLease(claimed);
        setReadOnly(false);
      }
    } catch (reloadError) {
      setOperationError(message(reloadError));
    } finally {
      setLoading(false);
      reportEditing({ busy: false });
    }
  };

  if (loading) {
    return <LoadingView title="Cargando caso…" description="Preparando la grabación y los puntajes para revisar." />;
  }
  if (!detail) {
    return <div role="alert" style={{ padding: '16px', color: 'var(--accent2)' }}>
      <p>{operationError ?? 'No fue posible cargar el caso.'}</p>
      <button type="button" className="btn ghost" onClick={() => void discardAndReload()}>Reintentar caso</button>
    </div>;
  }

  const leaseSeconds = lease ? Math.max(0, Math.ceil((Date.parse(lease.expiresAt) - now) / 1000)) : 0;
  const minutes = Math.floor(leaseSeconds / 60);
  const seconds = leaseSeconds % 60;
  const groupedMetrics = detail.metricGroups.map(group => ({
    ...group,
    metrics: group.metrics.filter(metric => editableMetrics(detail).some(itemMetric => itemMetric.metricKey === metric.metricKey)),
  })).filter(group => group.metrics.length > 0);

  return (
    <div className={styles.workspace} onPointerDownCapture={markActivity} onKeyDownCapture={markActivity} onInputCapture={markActivity}>
      <header className={styles.caseHeader}>
        <div className={styles.caseHeading}>
          <span className={styles.eyebrow}>Revisión de calidad</span>
          <h1>Caso #{detail.caseNumber}</h1>
          <p className={styles.caseContext}>{detail.scenario.title}</p>
          <p className={styles.scenarioId}>ID del escenario: <strong>{detail.scenario.id}</strong></p>
          <div className={styles.caseMeta}>
            <span>Vocero <strong>{detail.speakerName || 'Nombre no disponible'}</strong></span>
            <span>Empresa: <strong>{detail.client.displayName}</strong></span>
            <span>Duración: <strong>{formatDuration(detail.session.durationSeconds)}</strong></span>
          </div>
          <p className={styles.speakerId}>ID del vocero: <strong>{detail.speakerId}</strong></p>
        </div>
        <div className={styles.caseHeaderAside}>
          <span className={styles.caseReason}>{labelingReasonLabel(detail)}</span>
          <button type="button" className={styles.scenarioDetailsButton} onClick={onScenarioDetails}>
            Ver detalle del escenario
          </button>
        </div>
      </header>

      <div className={styles.statusRow}>
        <span className={styles.leaseStatus} data-read-only={readOnly}>
          {readOnly ? 'Modo lectura' : `Reserva activa · ${minutes}:${String(seconds).padStart(2, '0')}`}
        </span>
        <span className={styles.sessionDate}>Sesión · {formatCaseDateTime(detail.session.finishedAt, 'es-CL', LABELING_TIME_ZONE)}</span>
      </div>

      {operationError && <div role="alert" className={`${styles.notice} ${styles.errorText}`}>{operationError}</div>}
      {conflict && (
        <div className={styles.conflict}>
          <div style={{ fontSize: '11px', marginBottom: '8px' }}>Conflicto: {conflict}. Conserva una copia o descarta y recarga el estado vigente.</div>
          <div className={styles.actions}>
            <button type="button" className="btn ghost" onClick={() => void copyDraft()}>Copiar borrador</button>
            <button type="button" className="btn ghost" onClick={() => void discardAndReload()}>Descartar y recargar</button>
          </div>
        </div>
      )}

      <form onSubmit={submit} noValidate>
        <div className={styles.comparisonGrid} role="group" aria-label="Grabación y calibración">
          <section className={styles.recordingPanel} aria-labelledby={`recording-heading-${item.caseId}`}>
            <h2 className={styles.panelTitle} id={`recording-heading-${item.caseId}`}>Grabación de la sesión</h2>
            <p className={styles.panelDescription}>Observa la grabación mientras revisas los puntajes.</p>
            <div className={styles.recordingSurface}>
              <LabelingRecordingPlayer
                caseId={detail.caseId}
                availability={detail.recording.availability}
                persistedDuration={detail.recording.durationSeconds}
              />
            </div>
          </section>
          <section className={styles.rubricPanel} aria-labelledby={`rubric-heading-${item.caseId}`}>
            <h2 className={styles.panelTitle} id={`rubric-heading-${item.caseId}`}>Evaluación y calibración</h2>
            <p className={styles.panelDescription}>Compara los puntajes de la IA y registra el criterio experto.</p>
            <div className={styles.rubricFields}>
            {detail.rubric.areas.filter(area => area.editable).map(area => {
              const field = form.rubric[area.areaId];
              return (
                <ScoreField
                  key={area.areaId}
                  id={`rubric-${area.areaId}`}
                  label={area.label}
                  description={RUBRIC_DESCRIPTIONS[area.areaKey]}
                  aiValue={area.aiValue}
                  showRubricDifference
                  value={field?.value ?? ''}
                  comment={field?.comment ?? ''}
                  disabled={readOnly || submitting}
                  error={errors[`rubric.${area.areaId}`]}
                  commentError={errors[`rubric.${area.areaId}.comment`]}
                  min={0}
                  max={100}
                  step={0.1}
                  onValue={value => change('rubricValue', area.areaId, value)}
                  onComment={value => change('rubricComment', area.areaId, value)}
                />
              );
            })}
            </div>
          </section>
        </div>

        <h2 className={styles.sectionTitle}>Métricas observadas</h2>
        {groupedMetrics.length === 0 ? (
          <div className={styles.emptyMetrics}>No hay métricas editables para este caso.</div>
        ) : groupedMetrics.map(group => (
          <section key={group.categoryKey} className={styles.metricGroup}>
            <h3 className={styles.groupTitle}>{group.label}</h3>
            <div className={styles.metricGrid}>
              {group.metrics.map(metric => (
                <MetricField
                  key={metric.metricKey}
                  metric={metric}
                  value={form.metrics[metric.metricKey]?.value ?? ''}
                  comment={form.metrics[metric.metricKey]?.comment ?? ''}
                  disabled={readOnly || submitting}
                  error={errors[`metric.${metric.metricKey}`]}
                  commentError={errors[`metric.${metric.metricKey}.comment`]}
                  onValue={value => change('metricValue', metric.metricKey, value)}
                  onComment={value => change('metricComment', metric.metricKey, value)}
                />
              ))}
            </div>
          </section>
        ))}

        <label className={styles.commentsLabel} htmlFor={`overall-${item.caseId}`}>Observaciones del experto para reentrenamiento</label>
        <textarea
          id={`overall-${item.caseId}`}
          className={styles.commentsArea}
          value={form.overallComment}
          disabled={readOnly || submitting}
          onChange={event => {
            const action = { type: 'overallComment' as const, value: event.target.value, nextIdempotencyKey: nextKey() };
            reportEditing({ dirty: hasLabelingReviewChanges(labelingReviewReducer(form, action), baselineRef.current) });
            dispatch(action);
          }}
          maxLength={4000}
        />
        {errors.overallComment && <div role="alert" style={{ color: 'crimson', fontSize: '11px', marginBottom: '10px' }}>{errors.overallComment}</div>}

        <div className={styles.actions}>
          {!readOnly && (
            <button type="submit" className="btn pri" disabled={submitting || !lease}>
              {submitting ? 'Guardando…' : '✓ Confirmar / Guardar corrección'}
            </button>
          )}
          {readOnly && currentReview && !conflict && (
            <button type="button" className="btn pri" onClick={() => void beginNewReview()}>Nueva revisión</button>
          )}
        </div>
      </form>

      {reviews.length > 0 && (
        <section className={styles.history}>
          <h2 className={styles.sectionTitle}>Historial de revisiones</h2>
          {reviews.map(review => (
            <div key={review.reviewId} className={styles.historyRow}>
              <span>Revisión #{review.reviewNo} · {review.reviewerCode}{review.isCurrent ? ' · vigente' : ''}</span>
              <span style={{ color: 'var(--muted)' }}>{formatCaseDateTime(review.submittedAt, 'es-CL', LABELING_TIME_ZONE)}</span>
            </div>
          ))}
        </section>
      )}
    </div>
  );
}

interface ScoreFieldProps {
  id: string;
  label: string;
  description?: string;
  aiValue: number | null;
  showRubricDifference?: boolean;
  value: string;
  comment: string;
  disabled: boolean;
  error?: string;
  commentError?: string;
  min?: number;
  max?: number;
  step: number;
  onValue: (value: string) => void;
  onComment: (value: string) => void;
}

function ScoreField(props: ScoreFieldProps) {
  const difference = props.showRubricDifference
    ? rubricScoreDifference(props.aiValue, props.value)
    : null;
  return (
    <div className={styles.scoreField}>
      <div className={styles.scoreRow}>
        <label htmlFor={props.id} className={styles.fieldLabel}>{props.label}</label>
        {props.description && <p id={`${props.id}-description`} className={styles.fieldDescription}>{props.description}</p>}
        <span className={styles.aiValue}>IA: {props.aiValue ?? '—'} →</span>
        <input
          id={props.id}
          type="number"
          min={props.min}
          max={props.max}
          step={props.step}
          value={props.value}
          disabled={props.disabled}
          onChange={event => props.onValue(event.target.value)}
          aria-invalid={Boolean(props.error)}
          aria-describedby={props.description ? `${props.id}-description` : undefined}
          className={styles.scoreInput}
        />
      </div>
      {difference && (
        <div role="status" aria-live="polite" className={styles.fieldDifference}>
          <span>Diferencia humano − IA: <strong>{formatDelta(difference.deltaPoints)}</strong></span>
          <span>Desviación: <strong>{new Intl.NumberFormat('es-CL', { maximumFractionDigits: 2 }).format(difference.deviationPercent)} %</strong> de la escala</span>
        </div>
      )}
      {props.error && <div role="alert" className={styles.errorText}>{props.error}</div>}
      <input
        aria-label={`Justificación para ${props.label}`}
        type="text"
        value={props.comment}
        disabled={props.disabled}
        onChange={event => props.onComment(event.target.value)}
        placeholder="Justificación si cambia"
        maxLength={2000}
        className={styles.justification}
      />
      {props.commentError && <div role="alert" className={styles.errorText}>{props.commentError}</div>}
    </div>
  );
}

function MetricField({ metric, ...props }: {
  metric: LabelingMetric;
  value: string;
  comment: string;
  disabled: boolean;
  error?: string;
  commentError?: string;
  onValue: (value: string) => void;
  onComment: (value: string) => void;
}) {
  return (
    <ScoreField
      {...props}
      id={`metric-${metric.metricKey.replace(/[^a-z0-9_-]/gi, '-')}`}
      label={`${metric.label} (${metric.unit})`}
      description={METRIC_DESCRIPTIONS[metric.metricKey] ?? `Mide ${metric.label.toLowerCase()} durante la práctica.`}
      aiValue={metric.aiValue}
      min={metric.observation?.technicalMin ?? undefined}
      max={metric.observation?.technicalMax ?? undefined}
      step={metric.observation?.valueType === 'integer' ? 1 : 10 ** -metric.precision}
    />
  );
}
