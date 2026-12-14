'use client';

import { useEffect, useRef, useState } from 'react';
import { labelingService } from '../../services/labelingService';
import type { LabelingCase, LabelingScenarioDetail } from '../../types/api';
import { LoadingView } from '../common/LoadingView';
import styles from './LabelingQueueView.module.css';

interface Props {
  item: LabelingCase;
  onClose: () => void;
}

export function LabelingScenarioDialog({ item, onClose }: Props) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const [detail, setDetail] = useState<LabelingScenarioDetail | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const dialog = dialogRef.current;
    const previousHtmlOverflow = document.documentElement.style.overflow;
    const previousBodyOverflow = document.body.style.overflow;
    document.documentElement.style.overflow = 'hidden';
    document.body.style.overflow = 'hidden';
    document.body.dataset.labelingScenarioOpen = 'true';
    dialog?.showModal();
    return () => {
      dialog?.close();
      document.documentElement.style.overflow = previousHtmlOverflow;
      document.body.style.overflow = previousBodyOverflow;
      delete document.body.dataset.labelingScenarioOpen;
    };
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void labelingService.getScenario(item.caseId, controller.signal)
      .then(setDetail)
      .catch(cause => {
        if (!controller.signal.aborted) setError(cause instanceof Error ? cause.message : 'No se pudo cargar el escenario.');
      });
    return () => controller.abort();
  }, [item.caseId]);

  return <dialog ref={dialogRef} className={styles.scenarioDialog} aria-labelledby="labeling-scenario-title"
    onCancel={event => { event.preventDefault(); onClose(); }}>
    <div className={styles.scenarioDialogContent}>
      <header className={styles.scenarioDialogHeader}>
        <div>
          <h2 id="labeling-scenario-title">{detail?.title ?? item.scenario.title}</h2>
          <p>ID del escenario: {item.scenario.id}</p>
        </div>
        <button type="button" className={styles.scenarioDialogClose} onClick={onClose} aria-label="Cerrar detalle del escenario">✕</button>
      </header>
      {!detail && !error && <LoadingView title="Cargando escenario…" description="Buscando la información, las preguntas y las líneas rojas." />}
      {error && <p role="alert">{error}</p>}
      {detail && <>
        <div className={styles.scenarioDialogMeta}>
          <span>Empresa: {detail.clientName}</span>
          <span>Categoría: {detail.category}</span>
          <span>Dificultad: {detail.difficulty}</span>
          <span>Duración estimada: {detail.estimatedMinutes} min</span>
          <span>Óptica: {detail.optics}</span>
          <span>Público: {detail.audience}</span>
        </div>
        <section className={styles.scenarioDialogSection}>
          <h3>Contexto</h3>
          <p>{detail.context || 'Sin contexto configurado.'}</p>
        </section>
        <section className={styles.scenarioDialogSection}>
          <h3>Preguntas</h3>
          {detail.questions.length ? <ol>{detail.questions.map(question => <li key={question.sequenceNo}>{question.text}</li>)}</ol>
            : <p>No hay preguntas configuradas.</p>}
        </section>
        <section className={styles.scenarioDialogSection}>
          <h3>Líneas rojas</h3>
          {detail.redLines.length ? <ul>{detail.redLines.map((line, index) => <li key={index}>{line}</li>)}</ul>
            : <p>No hay líneas rojas configuradas.</p>}
        </section>
      </>}
    </div>
  </dialog>;
}
