'use client';

import { useEffect, useRef, useState } from 'react';
import type { MasterScreen } from './MasterDashboard';
import { QualityReviewPanel } from './QualityReviewPanel';
import { LABELING_CASE_TARGET_KEY } from '../../services/qualityReviewModel';
import { ApiError } from '../../services/apiClient';
import { rubricService } from '../../services/rubricService';
import { rubricFingerprint, rubricLevels, validateRubric } from '../../services/rubricModel';
import type { RubricArea, RubricAreaKey, RubricLevel, RubricState, RubricVersion } from '../../services/rubricModel';
import styles from './RubricEditorView.module.css';
import { LoadingView } from '../common/LoadingView';

interface RubricEditorViewProps {
  onNavigate?: (screen: MasterScreen) => void;
  onDirtyChange?: (dirty: boolean) => void;
}

export function RubricEditorView({ onNavigate, onDirtyChange }: RubricEditorViewProps) {
  const [state, setState] = useState<RubricState | null>(null);
  const [version, setVersion] = useState<RubricVersion | null>(null);
  const [areas, setAreas] = useState<RubricArea[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [conflict, setConflict] = useState(false);
  const [notice, setNotice] = useState('');
  const [reloadKey, setReloadKey] = useState(0);
  const pending = useRef(false);

  useEffect(() => {
    const controller = new AbortController();
    let active = true;
    async function load() {
      setLoading(true);
      setError('');
      try {
        const current = await rubricService.getMasterRubric(controller.signal);
        if (!active) return;
        setState(current);
        setVersion(current.draft ?? current);
        setAreas((current.draft ?? current).areas);
        setConflict(false);
      } catch (cause) {
        if (active && !controller.signal.aborted) {
          setError(cause instanceof Error ? cause.message : 'No se pudo cargar la rúbrica.');
        }
      } finally {
        if (active) setLoading(false);
      }
    }
    void load();
    return () => { active = false; controller.abort(); };
  }, [reloadKey]);

  const dirty = !!version && rubricFingerprint(areas) !== rubricFingerprint(version.areas);
  const stale = !!state && !!version && version.sourceVersionId !== state.id;
  const errors = validateRubric(areas);
  const total = areas.reduce((sum, area) => sum + area.weight, 0);
  const editable = !loading && !busy && !conflict && !stale;

  useEffect(() => { onDirtyChange?.(dirty); }, [dirty, onDirtyChange]);

  useEffect(() => {
    if (!dirty) return;
    const warn = (event: BeforeUnloadEvent) => { event.preventDefault(); event.returnValue = ''; };
    window.addEventListener('beforeunload', warn);
    return () => window.removeEventListener('beforeunload', warn);
  }, [dirty]);

  function reload() {
    if (dirty && !window.confirm('Se perderán tus cambios sin guardar. ¿Recargar la rúbrica global?')) return;
    setNotice('');
    setReloadKey(key => key + 1);
  }

  function changeWeight(key: RubricAreaKey, delta: number) {
    setAreas(current => current.map(area => area.areaKey === key
      ? { ...area, weight: Math.min(60, Math.max(5, area.weight + delta)) } : area));
    setNotice('');
  }

  function changeDescriptor(key: RubricAreaKey, level: RubricLevel, text: string) {
    setAreas(current => current.map(area => area.areaKey === key
      ? { ...area, descriptors: { ...area.descriptors, [level]: text } } : area));
    setNotice('');
  }

  async function act(action: 'save' | 'publish' | 'discard') {
    if (!version || pending.current) return;
    if (action === 'discard' && !window.confirm('¿Descartar el borrador global? Se perderán los cambios guardados para todo el equipo.')) return;
    pending.current = true;
    setBusy(true);
    setError('');
    setNotice('');
    try {
      if (action === 'save') {
        const saved = await rubricService.saveDraft(version, areas);
        setVersion(saved);
        setAreas(saved.areas);
        setState(current => current ? { ...current, draft: saved } : current);
        setNotice(`Borrador global guardado · revisión ${saved.revision}.`);
      } else if (action === 'publish') {
        const published = await rubricService.publishRubric(version);
        setState(published);
        setVersion(published);
        setAreas(published.areas);
        setNotice(`Versión ${published.version} publicada. Se aplicará a las nuevas sesiones.`);
      } else {
        await rubricService.discardDraft(version);
        setReloadKey(key => key + 1);
        setNotice('Borrador global descartado.');
      }
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'No se pudo completar la operación.');
      if (cause instanceof ApiError && cause.problem.status === 409) setConflict(true);
    } finally {
      pending.current = false;
      setBusy(false);
    }
  }

  if (loading) return <div className="canvas-content">
    <LoadingView title="Cargando rúbrica maestra…" description="Recuperando la versión vigente y el borrador compartido." />
  </div>;

  return (
    <div className={`canvas-content ${styles.editor}`}>
      <header className={styles.heading}>
        <div>
          <span className={styles.eyebrow}>ESTÁNDAR DE EVALUACIÓN</span>
          <h2>Rúbrica maestra</h2>
          <p>Ajusta la importancia de cada área y define qué distingue un desempeño alto, medio y bajo.</p>
        </div>
        <button type="button" className="btn ghost" onClick={reload} disabled={busy || loading}>Recargar</button>
      </header>

      {notice && <p className={styles.notice} role="status">{notice}</p>}
      {error && <p className={styles.error} role="alert">{error}{conflict && ' Tus cambios siguen visibles para que puedas revisarlos antes de recargar.'}</p>}

      {!loading && state && version && (
        <>
          <div className={styles.versionBar}>
            <span>Vigente <strong>{state.version}</strong></span>
            <span className={styles.status}>{version.status === 'draft' ? `Borrador compartido · revisión ${version.revision}` : 'Versión publicada'}</span>
            {dirty && <span className={styles.unsaved}>Cambios sin guardar</span>}
          </div>
          {stale && <p className={styles.error} role="alert">Este borrador parte de una versión anterior. Descártalo para trabajar sobre la versión vigente; sus cambios siguen visibles.</p>}

          <section className={styles.weights} aria-labelledby="rubric-weights-title">
            <div className={styles.sectionHeading}>
              <div><h3 id="rubric-weights-title">Peso de las áreas</h3><p>Entre 5% y 60% por área, en pasos de 5%.</p></div>
              <span className={total === 100 ? styles.total : styles.invalidTotal}>Total {total}% {total === 100 ? '✓' : '· debe sumar 100%'}</span>
            </div>
            <div className={styles.tableWrap}>
              <table>
                <thead><tr><th scope="col">Área</th><th scope="col">Canal de origen</th><th scope="col">Criterios</th><th scope="col">Peso</th></tr></thead>
                <tbody>{areas.map(area => (
                  <tr key={area.areaKey}>
                    <th scope="row">{area.name}</th><td><span className={styles.channel}>{area.channel}</span></td><td>{area.criteria}</td>
                    <td><div className={styles.stepper}>
                      <button type="button" aria-label={`Disminuir peso de ${area.name}`} disabled={!editable || area.weight <= 5} onClick={() => changeWeight(area.areaKey, -5)}>−</button>
                      <output aria-label={`Peso de ${area.name}`}>{area.weight}%</output>
                      <button type="button" aria-label={`Aumentar peso de ${area.name}`} disabled={!editable || area.weight >= 60} onClick={() => changeWeight(area.areaKey, 5)}>+</button>
                    </div></td>
                  </tr>
                ))}</tbody>
              </table>
            </div>
          </section>

          <section aria-labelledby="rubric-descriptors-title">
            <div className={styles.sectionHeading}>
              <div><h3 id="rubric-descriptors-title">Descriptores por área</h3><p>Describe conductas observables. Completa los tres niveles de cada área en español.</p></div>
            </div>
            <div className={styles.descriptorGrid}>
              {areas.map((area, index) => (
                <article className={styles.areaCard} key={area.areaKey} aria-labelledby={`area-${area.areaKey}`}>
                  <header className={styles.areaHeading}>
                    <span className={styles.areaNumber}>{String(index + 1).padStart(2, '0')}</span>
                    <div><h4 id={`area-${area.areaKey}`}>{area.name}</h4><p>{area.channel}</p></div>
                    <span className={styles.areaWeight}>{area.weight}%</span>
                  </header>
                  {rubricLevels.map(level => (
                    <div key={level.key} className={styles.level} data-level={level.key}>
                      <label htmlFor={`${area.areaKey}-${level.key}`}><span className={styles.levelDot} />{level.label}<small>{level.hint}</small></label>
                      <textarea id={`${area.areaKey}-${level.key}`} value={area.descriptors[level.key]}
                        aria-label={`${area.name} · nivel ${level.label.toLowerCase()}`} maxLength={1000} disabled={!editable}
                        placeholder={`Define el nivel ${level.label.toLowerCase()} de ${area.name.toLowerCase()}…`}
                        onChange={event => changeDescriptor(area.areaKey, level.key, event.target.value)} />
                      <span className={styles.counter}>{area.descriptors[level.key].length}/1.000</span>
                    </div>
                  ))}
                </article>
              ))}
            </div>
          </section>

          <div className={styles.actions}>
            <div className={styles.actionButtons}>
              <button type="button" className="btn pri" disabled={!editable || errors.length > 0 || version.status !== 'draft' || dirty} onClick={() => void act('publish')}>{busy ? 'Procesando…' : 'Publicar versión'}</button>
              <button type="button" className="btn ghost" disabled={!editable || errors.length > 0 || !dirty} onClick={() => void act('save')}>Guardar borrador</button>
              {version.status === 'draft' && <button type="button" className={styles.discard} disabled={busy || conflict} onClick={() => void act('discard')}>Descartar borrador</button>}
            </div>
            <p>{dirty ? 'Guarda el borrador antes de publicarlo.' : 'La publicación se aplica a nuevas sesiones. Las sesiones existentes conservan su versión.'}</p>
            {errors.length > 0 && <ul className={styles.validation} aria-label="Validaciones pendientes">{errors.map(message => <li key={message}>{message}</li>)}</ul>}
          </div>
        </>
      )}
      <QualityReviewPanel mode="rubric" onOpenCase={caseId => {
        sessionStorage.setItem(LABELING_CASE_TARGET_KEY, caseId);
        onNavigate?.('m3');
      }} />
    </div>
  );
}
