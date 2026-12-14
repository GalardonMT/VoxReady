'use client';

import { useConfirm } from '../../context/ConfirmContext';

import React, { useCallback, useEffect, useRef, useState } from 'react';
import { labelingService, type LabelingQueuePage } from '../../services/labelingService';
import {
  defaultLabelingFilters, labelingDateError, labelingResultRange, loadLabelingPage,
  LABELING_TIME_ZONE, type LabelingQueueFilters,
} from '../../services/labelingQueueModel';
import type { LabelingEditingState } from '../../services/labelingReviewModel';
import type { LabelingCase, LabelingCaseSort, LabelingCaseStatus, LabelingQueueReason } from '../../types/api';
import type { MasterScreen } from './MasterDashboard';
import { LabelingCaseWorkspace } from './LabelingCaseWorkspace';
import { LabelingCaseCard } from './LabelingCaseCard';
import { LabelingScenarioDialog } from './LabelingScenarioDialog';
import { LABELING_CASE_TARGET_KEY } from '../../services/qualityReviewModel';
import styles from './LabelingQueueView.module.css';
import { LoadingView } from '../common/LoadingView';

interface LabelingQueueViewProps {
  onNavigate?: (screen: MasterScreen) => void;
}

type QueueQuery = LabelingQueueFilters & { revision: number };
type FilterDraft = Pick<LabelingQueueFilters, 'q' | 'from' | 'to'>;
const newQuery = (): QueueQuery => ({ ...defaultLabelingFilters(), revision: 0 });

function readableError(error: unknown): string {
  return error instanceof Error ? error.message : 'No fue posible cargar la cola de etiquetado.';
}

export const LabelingQueueView: React.FC<LabelingQueueViewProps> = () => {
  const confirmAction = useConfirm();
  const [status, setStatus] = useState<LabelingCaseStatus>('pending');
  const [queries, setQueries] = useState<Record<LabelingCaseStatus, QueueQuery>>(() => ({ pending: newQuery(), reviewed: newQuery() }));
  const [drafts, setDrafts] = useState<Record<LabelingCaseStatus, FilterDraft>>({
    pending: { q: '', from: '', to: '' }, reviewed: { q: '', from: '', to: '' },
  });
  const [result, setResult] = useState<{ key: string; data: LabelingQueuePage | null; error: string | null }>({ key: '', data: null, error: null });
  const [counts, setCounts] = useState<Record<LabelingCaseStatus, number | null>>({ pending: null, reviewed: null });
  const [countRevision, setCountRevision] = useState(0);
  const [activeCase, setActiveCase] = useState<LabelingCase | null>(null);
  const [scenarioCase, setScenarioCase] = useState<LabelingCase | null>(null);
  const activeCaseRef = useRef<LabelingCase | null>(null);
  const [editing, setEditing] = useState<LabelingEditingState>({ dirty: false, busy: false });
  const targetRef = useRef<string | null | undefined>(undefined);
  const [targetError, setTargetError] = useState<string | null>(null);
  const [targetRetry, setTargetRetry] = useState(0);

  const query = queries[status];
  const draft = drafts[status];
  const requestKey = `${status}:${JSON.stringify(query)}`;
  const loading = result.key !== requestKey;
  const page = !loading && !result.error ? result.data : null;
  const error = !loading ? result.error : null;
  const dateError = labelingDateError(draft.from, draft.to);
  const searchWaiting = draft.q.trim() !== query.q;
  const showResults = !!page && !dateError && !searchWaiting;
  const activeFilterCount = [draft.from, draft.to, query.queueReason, query.sort !== 'date_desc' ? query.sort : ''].filter(Boolean).length;

  const openCase = useCallback((item: LabelingCase) => {
    activeCaseRef.current = item;
    setActiveCase(item);
  }, []);

  // A quality-panel target is a detail lookup, independent of queue pages.
  useEffect(() => {
    let ignore = false;
    const controller = new AbortController();
    if (targetRef.current === undefined) {
      targetRef.current = sessionStorage.getItem(LABELING_CASE_TARGET_KEY);
    }
    const target = targetRef.current;
    if (!target) return;
    void labelingService.getDetail(target, controller.signal).then(item => {
      if (ignore || controller.signal.aborted || activeCaseRef.current) return;
      openCase(item);
      setStatus(item.status);
      setTargetError(null);
      sessionStorage.removeItem(LABELING_CASE_TARGET_KEY);
    }).catch(loadError => {
      if (!ignore && !controller.signal.aborted && !activeCaseRef.current) setTargetError(readableError(loadError));
    });
    return () => { ignore = true; controller.abort(); };
  }, [targetRetry, openCase]);

  useEffect(() => {
    let ignore = false;
    const controller = new AbortController();
    void loadLabelingPage(
      number => labelingService.list(status, controller.signal, { ...query, page: number }),
      query.page, controller.signal,
    ).then(data => {
      if (ignore || controller.signal.aborted) return;
      setResult({ key: requestKey, data, error: null });
      setCounts(previous => ({ ...previous, [status]: data.unfilteredTotal }));
      if (!activeCaseRef.current && !targetRef.current && data.items[0]) openCase(data.items[0]);
    }).catch(loadError => {
      if (!ignore && !controller.signal.aborted) {
        setResult({ key: requestKey, data: null, error: readableError(loadError) });
      }
    });
    return () => { ignore = true; controller.abort(); };
  }, [status, query, requestKey, openCase]);

  // Read only one item for the inactive tab's unfiltered count; never open it.
  useEffect(() => {
    let ignore = false;
    const controller = new AbortController();
    const other = status === 'pending' ? 'reviewed' : 'pending';
    void labelingService.list(other, controller.signal, { limit: 1 }).then(data => {
      if (!ignore && !controller.signal.aborted) setCounts(previous => ({ ...previous, [other]: data.unfilteredTotal }));
    }).catch(() => { /* Keep the last known count; a missing count is shown as —. */ });
    return () => { ignore = true; controller.abort(); };
  }, [status, countRevision]);

  const applyFilters = useCallback((tab: LabelingCaseStatus, filters: Partial<LabelingQueueFilters>) => {
    setQueries(previous => ({ ...previous, [tab]: { ...previous[tab], ...filters, page: 1 } }));
  }, []);

  useEffect(() => {
    if (!searchWaiting) return;
    const timer = window.setTimeout(() => applyFilters(status, { q: draft.q.trim() }), 300);
    return () => window.clearTimeout(timer);
  }, [status, draft.q, searchWaiting, applyFilters]);

  const refresh = async (savedCase?: LabelingCase) => {
    if (savedCase && activeCaseRef.current?.caseId === savedCase.caseId) openCase(savedCase);
    // A save can finish after the user switched tabs. Invalidate both queries
    // without resetting either tab's filters or page through an old closure.
    setQueries(previous => ({
      pending: { ...previous.pending, revision: previous.pending.revision + 1,
        page: !savedCase && status === 'pending' && page ? page.page : previous.pending.page },
      reviewed: { ...previous.reviewed, revision: previous.reviewed.revision + 1,
        page: !savedCase && status === 'reviewed' && page ? page.page : previous.reviewed.page },
    }));
    setCountRevision(value => value + 1);
  };

  const selectCase = async (item: LabelingCase) => {
    if (item.caseId === activeCase?.caseId || editing.busy) return;
    if (editing.dirty && !await confirmAction('Hay cambios sin guardar. Confirmar los descarta y abre el otro caso; Cancelar conserva tu edición.')) return;
    setEditing({ dirty: false, busy: false });
    setTargetError(null);
    sessionStorage.removeItem(LABELING_CASE_TARGET_KEY);
    openCase(item);
  };

  const changeDate = (field: 'from' | 'to', value: string) => {
    const next = { ...draft, [field]: value };
    setDrafts(previous => ({ ...previous, [status]: next }));
    if (!labelingDateError(next.from, next.to)) {
      applyFilters(status, { from: next.from, to: next.to });
    }
  };

  const clearFilters = () => {
    setDrafts(previous => ({ ...previous, [status]: { q: '', from: '', to: '' } }));
    applyFilters(status, defaultLabelingFilters());
  };

  const outsideResults = showResults && activeCase && !page?.items.some(item => item.caseId === activeCase.caseId);

  if (loading && result.key === '') return <div className="canvas-content">
    <LoadingView title="Cargando cola de etiquetados…" description="Buscando los casos pendientes y revisados." />
  </div>;

  return (
    <div className="canvas-content">
      <div className={styles.layout}>
        <aside className={styles.sidebar} aria-label="Casos de etiquetado">
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '8px' }}>
            <div className="label" style={{ margin: 0 }}>Casos en cola</div>
            <span className="tagm" style={{ background: 'var(--soft)', color: 'var(--accent2)', fontWeight: 700, fontSize: '11px' }}>
              {counts[status] ?? '—'} {status === 'pending' ? 'pendientes' : 'revisados'}
            </span>
          </div>

          <div className={styles.tabs} role="group" aria-label="Estado de los casos">
            {(['pending', 'reviewed'] as const).map(option => (
              <button
                key={option}
                type="button"
                aria-pressed={status === option}
                className={status === option ? 'btn pri' : 'btn ghost'}
                onClick={() => setStatus(option)}
                style={{ flex: 1, padding: '6px 8px', fontSize: '11px' }}
              >
                {option === 'pending' ? 'Pendientes' : 'Revisadas'} ({counts[option] ?? '—'})
              </button>
            ))}
          </div>

          <form className={styles.filters} aria-label="Buscar y filtrar casos" onSubmit={event => {
            event.preventDefault();
            applyFilters(status, { q: draft.q.trim() });
          }}>
            <label>Buscar caso, vocero, empresa o escenario
              <input type="search" value={draft.q} maxLength={120} placeholder="#22, vocero, empresa o escenario"
                onKeyDown={event => {
                  if (event.key === 'Enter') { event.preventDefault(); applyFilters(status, { q: draft.q.trim() }); }
                }}
                onChange={event => setDrafts(previous => ({ ...previous, [status]: { ...previous[status], q: event.target.value } }))} />
            </label>
            <details className={styles.extraFilters}>
              <summary className={styles.filterToggle}>
                <span className={styles.toggleClosed}>Mostrar filtros</span>
                <span className={styles.toggleOpen}>Ocultar filtros</span>
                {activeFilterCount > 0 && <span className={styles.filterCount}>{activeFilterCount} {activeFilterCount === 1 ? 'activo' : 'activos'}</span>}
              </summary>
              <div className={styles.filterBody}>
                <div className={styles.dates}>
                  <label>Desde<input type="date" value={draft.from} aria-invalid={!!dateError} aria-describedby="labeling-calendar-help"
                    onChange={event => changeDate('from', event.target.value)} /></label>
                  <label>Hasta<input type="date" value={draft.to} aria-invalid={!!dateError} aria-describedby="labeling-calendar-help"
                    onChange={event => changeDate('to', event.target.value)} /></label>
                </div>
                <small id="labeling-calendar-help">{status === 'pending' ? 'Fecha de sesión' : 'Fecha de revisión'} · Chile ({LABELING_TIME_ZONE})</small>
                {dateError && <p className={styles.error} role="alert">{dateError}</p>}
                <label>Motivo<select value={query.queueReason} onChange={event => applyFilters(status, { queueReason: event.target.value as LabelingQueueReason | '' })}>
                  <option value="">Todos los motivos</option><option value="critical">Puntaje crítico</option>
                  <option value="borderline">Puntaje límite</option><option value="disparity">Diferencia entre áreas</option>
                  <option value="routine">Muestreo de control</option>
                </select></label>
                <label>Ordenar por<select value={query.sort} onChange={event => applyFilters(status, { sort: event.target.value as LabelingCaseSort })}>
                  <option value="date_desc">Más recientes primero</option><option value="date_asc">Más antiguos primero</option>
                  <option value="score_asc">Puntaje IA: menor a mayor</option><option value="score_desc">Puntaje IA: mayor a menor</option>
                  <option value="speaker_asc">Vocero: código A–Z</option><option value="speaker_desc">Vocero: código Z–A</option>
                </select></label>
                <button type="button" className="btn ghost" onClick={clearFilters}>Limpiar filtros</button>
              </div>
            </details>
          </form>

          {error && (
            <div className="box" role="alert" style={{ padding: '12px', marginBottom: '10px', borderColor: 'var(--accent2)' }}>
              <div style={{ fontSize: '12px', color: 'var(--accent2)', marginBottom: '8px' }}>{error}</div>
              <button type="button" className="btn ghost" onClick={() => void refresh()} disabled={loading}>
                Reintentar
              </button>
            </div>
          )}

          <div aria-busy={loading || searchWaiting}>
          {!dateError && (loading || searchWaiting) ? (
            <LoadingView title="Cargando casos…" description="Actualizando los resultados de la cola." />
          ) : showResults && page && page.items.length === 0 ? (
            <div className="box" style={{ padding: '14px', color: 'var(--muted)', fontSize: '12px' }}>
              {page.unfilteredTotal > 0 ? 'No hay casos que coincidan con los filtros.' : `No hay casos ${status === 'pending' ? 'pendientes' : 'revisados'}.`}
            </div>
          ) : (
            showResults && page && page.items.length > 0 && (
              <ul className={styles.caseList} aria-label={`Casos ${status === 'pending' ? 'pendientes' : 'revisados'} de esta página`}>
                {page.items.map(item => <li key={item.caseId}>
                  <LabelingCaseCard
                    item={item}
                    selected={item.caseId === activeCase?.caseId}
                    disabled={editing.busy}
                    onSelect={() => selectCase(item)}
                  />
                </li>)}
              </ul>
            )
          )}
          </div>

          {showResults && page && (
            <nav className={styles.pagination} aria-label="Paginación de casos">
              <div role="status">{labelingResultRange(page)}{page.total !== page.unfilteredTotal && <small>{page.total} de {page.unfilteredTotal} casos</small>}</div>
              {page.totalPages > 0 && <>
                <span>Página {page.page} de {page.totalPages}</span>
                <div className={styles.pageButtons}>
                  <button type="button" className="btn ghost" disabled={page.page <= 1}
                    onClick={() => setQueries(previous => ({ ...previous, [status]: { ...previous[status], page: page.page - 1 } }))}>Anterior</button>
                  <button type="button" className="btn ghost" disabled={page.page >= page.totalPages}
                    onClick={() => setQueries(previous => ({ ...previous, [status]: { ...previous[status], page: page.page + 1 } }))}>Siguiente</button>
                </div>
              </>}
            </nav>
          )}
          <button type="button" className="btn ghost" onClick={() => void refresh()}
            disabled={loading || searchWaiting || !!dateError} style={{ width: '100%', marginTop: '8px' }}>
            {loading ? 'Actualizando…' : 'Actualizar cola'}
          </button>
        </aside>

        <section className={`card ${styles.detailPanel}`} aria-live="polite" aria-label="Revisión del caso">
          {outsideResults && <p role="status" className={styles.outside}>Caso abierto fuera de los resultados actuales. Tu edición se conserva.</p>}
          {targetError && <div role="alert" className={styles.error}>
            {targetError}<button type="button" className="btn ghost" onClick={() => setTargetRetry(value => value + 1)}>Reintentar apertura</button>
          </div>}
          {activeCase ? (
            <LabelingCaseWorkspace
              key={activeCase.caseId}
              item={activeCase}
              onQueuesChanged={refresh}
              onEditingStateChange={setEditing}
              onScenarioDetails={() => setScenarioCase(activeCase)}
            />
          ) : (
            <div style={{ minHeight: '300px', display: 'grid', placeItems: 'center', color: 'var(--muted)' }}>
              Selecciona un caso para revisar su información.
            </div>
          )}
        </section>
      </div>
      {scenarioCase && <LabelingScenarioDialog key={scenarioCase.caseId} item={scenarioCase} onClose={() => setScenarioCase(null)} />}
    </div>
  );
};
