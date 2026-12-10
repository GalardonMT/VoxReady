'use client';

import React, { useEffect, useRef, useState } from 'react';
import { ArrowLeft, ArrowRight, BookOpenCheck, Check, Clock3, HelpCircle, Info, LoaderCircle, MessageSquareText, Minus, ShieldAlert } from 'lucide-react';
import { ApiError } from '../../services/apiClient';
import { sessionFlowService, type ScenarioDetail } from '../../services/sessionFlowService';
import { masterTopicLabels } from '../../services/masterTopicService';
import { SpokespersonLoadingView } from './SpokespersonLoadingView';
import styles from './ScenarioDetailView.module.css';

interface Props {
  scenarioId: string;
  onBack: () => void;
  onStart: (scenario: ScenarioDetail) => void;
  starting: boolean;
  startError: string;
}

export function scenarioFlowError(error: unknown, fallback: string): string {
  if (error instanceof ApiError) {
    if (error.problem.status === 404) return 'Este escenario ya no está disponible para tu empresa.';
    if (error.problem.status === 401 || error.problem.status === 403) {
      return 'Tu acceso no está disponible. Vuelve a iniciar sesión o contacta al administrador.';
    }
  }
  return fallback;
}

export function ScenarioDetailView({ scenarioId, onBack, onStart, starting, startError }: Props) {
  const [detail, setDetail] = useState<ScenarioDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [reload, setReload] = useState(0);
  const heading = useRef<HTMLHeadingElement>(null);

  useEffect(() => {
    let active = true;
    const controller = new AbortController();
    sessionFlowService.getScenario(scenarioId, controller.signal)
      .then(data => { if (active) setDetail(data); })
      .catch(cause => {
        if (active) setError(scenarioFlowError(cause, 'No pudimos cargar el detalle. Inténtalo nuevamente.'));
      })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; controller.abort(); };
  }, [scenarioId, reload]);

  useEffect(() => { heading.current?.focus(); }, [loading]);

  if (loading) return <div className={`canvas-content ${styles.detail}`}>
    <button type="button" className={styles.back} disabled={starting} onClick={onBack}>
      <ArrowLeft size={17} aria-hidden="true" /><span>Volver al catálogo</span>
    </button>
    <SpokespersonLoadingView title="Cargando detalle del escenario…" description="Preparando la información antes de tu práctica." />
  </div>;

  return <div className={`canvas-content ${styles.detail}`}>
    <button type="button" className={styles.back} disabled={starting} onClick={onBack}>
      <ArrowLeft size={17} aria-hidden="true" /><span>Volver al catálogo</span>
    </button>
    <article className={styles.content} aria-labelledby="scenario-detail-title" aria-busy={loading || starting}>
      <header className={styles.hero}>
        <div className={styles.eyebrow}>
          <span>Detalle del escenario</span>
          {detail && !loading && !error && <span className={styles.category}>{masterTopicLabels.category[detail.category]}</span>}
        </div>
        <h1 id="scenario-detail-title" ref={heading} tabIndex={-1}>
          {detail && !loading && !error ? detail.title : 'Prepara tu práctica'}
        </h1>
        {error && <div className={styles.loadError} role="alert">
          <p>{error}</p>
          <button type="button" className={styles.retry} onClick={() => {
            setError(''); setLoading(true); setReload(value => value + 1);
          }}>Reintentar</button>
        </div>}
        {detail && !loading && !error && <>
          <p className={styles.intro}>Conoce la situación, los mensajes que debes transmitir y los límites que debes respetar.</p>
          <dl className={styles.meta}>
            <div><dt>Dificultad</dt><dd>{masterTopicLabels.difficulty[detail.difficulty]}</dd></div>
            <div><dt>Duración estimada</dt><dd><Clock3 size={16} aria-hidden="true" />≈ {detail.estimatedMinutes} min</dd></div>
            <div><dt>Preguntas base</dt><dd><HelpCircle size={16} aria-hidden="true" />{detail.questionCount}</dd></div>
            <div><dt>Público interno</dt><dd>{masterTopicLabels.audience[detail.audience as keyof typeof masterTopicLabels.audience] ?? detail.audience}</dd></div>
            <div><dt>Enfoque de comunicación</dt><dd>{masterTopicLabels.optics[detail.optics]}</dd></div>
          </dl>
        </>}
      </header>
      {detail && !loading && !error && <>
        <section className={styles.section} aria-labelledby="scenario-context-title">
          <div className={styles.sectionHeading}><BookOpenCheck size={20} aria-hidden="true" /><h2 id="scenario-context-title">Contexto</h2></div>
          <p className={styles.context}>{detail.context}</p>
        </section>
        <div className={styles.messageGrid}>
          <section className={styles.section} aria-labelledby="scenario-messages-title">
            <div className={styles.sectionHeading}><MessageSquareText size={20} aria-hidden="true" /><h2 id="scenario-messages-title">Mensajes clave</h2></div>
            <p className={styles.sectionHelp}>Ideas que debes transmitir durante la práctica.</p>
            {detail.keyMessages.length
              ? <ul className={styles.points} role="list">{detail.keyMessages.map((message, index) => <li key={index}><Check size={16} aria-hidden="true" /><span>{message}</span></li>)}</ul>
              : <p className={styles.empty}>No hay mensajes clave configurados.</p>}
          </section>
          <section className={`${styles.section} ${styles.redLines}`} aria-labelledby="scenario-red-lines-title">
            <div className={styles.sectionHeading}><ShieldAlert size={20} aria-hidden="true" /><h2 id="scenario-red-lines-title">Líneas rojas</h2></div>
            <p className={styles.sectionHelp}>Límites que debes respetar al responder.</p>
            {detail.redLines.length
              ? <ul className={styles.points} role="list">{detail.redLines.map((line, index) => <li key={index}><Minus size={16} aria-hidden="true" /><span>{line}</span></li>)}</ul>
              : <p className={styles.empty}>No hay líneas rojas configuradas.</p>}
          </section>
        </div>
        <aside className={styles.interviewNote} aria-label="Sobre las preguntas de la entrevista">
          <Info size={18} aria-hidden="true" />
          <p>Las preguntas se presentarán durante la entrevista; pueden surgir repreguntas según la dificultad.</p>
        </aside>
        <footer className={styles.actions}>
          <div className={styles.actionCopy}>
            <h2>¿Listo para practicar?</h2>
            <p id="scenario-next-step">A continuación configurarás tus dispositivos y confirmarás el consentimiento.</p>
            {startError && <p className={styles.actionError} role="alert">{startError}</p>}
            {detail.questionCount === 0 && <p className={styles.actionError} role="status">Este escenario todavía no tiene preguntas disponibles para practicar.</p>}
          </div>
          <button type="button" className={styles.start} aria-describedby="scenario-next-step" disabled={starting || detail.questionCount === 0} onClick={() => onStart(detail)}>
            <span>{starting ? 'Preparando práctica…' : 'Empezar escenario'}</span>
            {starting ? <LoaderCircle size={18} className={styles.spinner} aria-hidden="true" /> : <ArrowRight size={18} aria-hidden="true" />}
          </button>
        </footer>
      </>}
    </article>
  </div>;
}
