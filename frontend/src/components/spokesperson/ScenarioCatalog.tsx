'use client';

import React, { useEffect, useRef, useState } from 'react';
import { ArrowRight, Clock3, HelpCircle, Search } from 'lucide-react';
import { useI18n } from '../../context/I18nContext';
import { useAuth } from '../../context/AuthContext';
import { sessionFlowService, type CatalogScenario, type ScenarioDetail, type SessionSetup } from '../../services/sessionFlowService';
import { createScenarioStarter, createScheduledScenarioStarter } from '../../services/scenarioStart';
import { progressService } from '../../services/progressService';
import { ScenarioDetailView, scenarioFlowError } from './ScenarioDetailView';
import { SpokespersonLoadingView } from './SpokespersonLoadingView';
import type { VoceroScreen } from './HomePracticeView';
import { masterTopicLabels } from '../../services/masterTopicService';
import styles from './ScenarioCatalog.module.css';

const categories = [
  { value: '', label: 'Todos' },
  { value: 'health', label: 'Sanitaria' },
  { value: 'reputational', label: 'Reputacional' },
  { value: 'operational', label: 'Operativa' }
];

interface Props {
  onSelected: (setup: SessionSetup) => void;
  onNavigate?: (screen: VoceroScreen, extra?: string) => void;
  initialScenarioId?: string | null;
  scheduleId?: string | null;
}

export const ScenarioCatalog: React.FC<Props> = ({ onSelected, initialScenarioId, scheduleId }) => {
  const { t } = useI18n();
  const { user } = useAuth();
  const [category, setCategory] = useState('');
  const [search, setSearch] = useState('');
  const [page, setPage] = useState(1);
  const [items, setItems] = useState<CatalogScenario[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [hasLoaded, setHasLoaded] = useState(false);
  const [selectedId, setSelectedId] = useState<string | null>(initialScenarioId ?? null);
  const [selectedScheduleId, setSelectedScheduleId] = useState<string | null>(scheduleId ?? null);
  const [pendingId, setPendingId] = useState<string | null>(null);
  const [error, setError] = useState('');
  const [reload, setReload] = useState(0);
  const [startError, setStartError] = useState('');
  const starter = useRef(createScenarioStarter(sessionFlowService));
  const scheduledStarter = useRef(scheduleId
    ? createScheduledScenarioStarter(sessionFlowService, progressService, scheduleId) : null);
  const submitting = useRef(false);
  const active = useRef(false);
  const preparation = useRef<AbortController | null>(null);
  const catalogPosition = useRef(0);
  const returnScenarioId = useRef<string | null>(null);
  const returnButton = useRef<HTMLButtonElement | null>(null);

  useEffect(() => {
    active.current = true;
    return () => { active.current = false; preparation.current?.abort(); };
  }, []);

  useEffect(() => {
    if (selectedId === null && returnButton.current) {
      returnButton.current.focus({ preventScroll: true });
      window.scrollTo({ top: catalogPosition.current, behavior: 'instant' });
    }
  }, [selectedId]);

  useEffect(() => {
    let active = true;
    const timer = setTimeout(() => {
      const request = sessionFlowService.listScenarios({ category, q: search.trim(), page, pageSize: 9 });
      request
        .then((data) => {
          if (!active) return;
          setItems(data.items);
          setTotal(data.total);
        })
        .catch((cause) => { if (active) setError(scenarioFlowError(cause, 'No se pudo cargar el catálogo.')); })
        .finally(() => { if (active) { setLoading(false); setHasLoaded(true); } });
    }, search ? 250 : 0);
    return () => { active = false; clearTimeout(timer); };
  }, [category, search, page, reload, user?.clientId, user?.userId]);

  const startScenario = async (scenario: ScenarioDetail) => {
    if (!user || submitting.current) return;
    submitting.current = true;
    preparation.current = new AbortController();
    setPendingId(scenario.id);
    setStartError('');
    try {
      const currentStarter = selectedScheduleId ? scheduledStarter.current : starter.current;
      if (!currentStarter) throw new Error('La práctica agendada no está disponible.');
      const setup = await currentStarter.start(scenario.id, user.preferredLanguage, preparation.current.signal);
      if (active.current) onSelected(setup);
    } catch (cause) {
      if (active.current) setStartError(scenarioFlowError(cause, selectedScheduleId
        ? 'No pudimos preparar la práctica agendada. Vuelve a Mi Progreso y revisa que la cita siga disponible y conserve el mismo escenario.'
        : 'No pudimos preparar la práctica. Inténtalo nuevamente.'));
    } finally {
      submitting.current = false;
      if (active.current) setPendingId(null);
    }
  };

  if (selectedId) return <ScenarioDetailView key={selectedId} scenarioId={selectedId}
    starting={pendingId !== null} startError={startError}
    onBack={() => { if (!submitting.current) { setSelectedId(null); setSelectedScheduleId(null); setStartError(''); } }}
    onStart={scenario => void startScenario(scenario)} />;

  if (loading && !hasLoaded) return <div className="canvas-content">
    <SpokespersonLoadingView title="Cargando escenarios…" description="Buscando los escenarios disponibles para ti." />
  </div>;

  return <div className={`canvas-content ${styles.catalog}`}>
    <header className={styles.heading}>
      <div><h1>Catálogo de escenarios</h1><p>Elige un escenario y revisa su contexto antes de practicar.</p></div>
      {!loading && !error && <span className={styles.count} role="status">{total} {total === 1 ? 'escenario disponible' : 'escenarios disponibles'}</span>}
    </header>
    <div className={styles.toolbar}>
      <div className={styles.filters} role="group" aria-label="Filtrar por categoría">
        {categories.map((item) => <button type="button" key={item.value}
          className={`${styles.filter} ${category === item.value ? styles.on : ''}`} aria-pressed={category === item.value}
          onClick={() => { if (category !== item.value) { setLoading(true); setError(''); setCategory(item.value); setPage(1); } }}>{item.label}</button>)}
      </div>
      <label className={styles.search}>
        <span>Buscar escenario</span>
        <span className={styles.searchField}><Search size={17} aria-hidden="true" />
          <input type="search" placeholder={t.L.u2.search} value={search}
            onChange={(event) => { setLoading(true); setError(''); setSearch(event.target.value); setPage(1); }} />
        </span>
      </label>
    </div>
    {error && <div className={styles.error} role="alert"><p>{error}</p>
      <button type="button" className="btn" onClick={() => { setError(''); setLoading(true); setReload(value => value + 1); }}>Reintentar</button>
    </div>}
    {loading ? <SpokespersonLoadingView title="Cargando escenarios…" description="Actualizando los resultados del catálogo." /> : error ? null : items.length === 0 ? <p className={styles.state}>No hay escenarios disponibles.</p> :
      <div className={styles.grid}>{items.map((scenario) => <article className={styles.card} key={scenario.id} aria-labelledby={`scenario-${scenario.id}-title`}>
        <div className={styles.cardTop}>
          <span className={styles.category}>{categories.find((item) => item.value === scenario.category)?.label}</span>
          <span className={styles.difficulty}><span className={styles.srOnly}>Dificultad: </span>{masterTopicLabels.difficulty[scenario.difficulty]}</span>
        </div>
        <h2 id={`scenario-${scenario.id}-title`} className={styles.title}>{scenario.title}</h2>
        <div className={styles.facts}>
          <span><Clock3 size={16} aria-hidden="true" /><span><span className={styles.srOnly}>Duración estimada: </span>≈ {scenario.estimatedMinutes} min</span></span>
          <span><HelpCircle size={16} aria-hidden="true" /><span>{scenario.questionCount} {scenario.questionCount === 1 ? 'pregunta' : 'preguntas'}</span></span>
        </div>
        <button type="button" className={styles.review} aria-describedby={`scenario-${scenario.id}-title`}
          ref={node => { if (returnScenarioId.current === scenario.id) returnButton.current = node; }}
          onClick={event => {
            returnScenarioId.current = scenario.id;
            returnButton.current = event.currentTarget;
            catalogPosition.current = window.scrollY;
            setStartError(''); setSelectedId(scenario.id);
            window.scrollTo({ top: 0, behavior: 'instant' });
          }}>
          <span>Ver escenario</span><ArrowRight size={17} aria-hidden="true" />
        </button>
      </article>)}</div>}
    {!error && total > 9 && <div className={styles.pagination}>
      <button type="button" className="btn" disabled={page <= 1 || loading} onClick={() => { setLoading(true); setPage(page - 1); }}>Anterior</button>
      <span>Página {page} de {Math.ceil(total / 9)}</span>
      <button type="button" className="btn" disabled={page * 9 >= total || loading} onClick={() => { setLoading(true); setPage(page + 1); }}>Siguiente</button>
    </div>}
  </div>;
};
