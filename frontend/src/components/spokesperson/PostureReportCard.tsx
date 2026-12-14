import React from 'react';
import type { PostureReportModel } from '../../services/postureReportModel';
import styles from './PostureReportCard.module.css';

export function PostureReportCard({ posture }: { posture: PostureReportModel | null }) {
  if (!posture) {
    return <section className={styles.card} aria-label="Postura corporal">
      <h2>Postura corporal</h2>
      <p className={styles.method}>Método anterior</p>
      <p>Este informe no utiliza tu referencia corporal personal.</p>
      <p className={styles.note}>Sus resultados de postura no se comparan directamente con los del método personal.</p>
    </section>;
  }

  return <section className={styles.card} aria-label="Postura corporal">
    <div className={styles.heading}>
      <div><h2>Tu postura durante la entrevista</h2><p>{posture.score === null ? 'Resultado de esta sesión.' : 'Comparada con tu propia referencia.'}</p></div>
      <div className={styles.score}>
        <strong>{posture.score === null ? 'No evaluable' : `${Math.round(posture.score)} / 100`}</strong>
        <span>{posture.score === null ? 'Sin una puntuación de postura' : 'Resultado de postura'}</span>
      </div>
    </div>
    <p>{posture.summary}</p>
    <ul className={styles.zones}>
      {posture.zones.map(zone => <li key={zone.key}>
        <div className={styles.zoneHeading}><h3>{zone.label}</h3>
          <span className={zone.status === 'evaluated' ? styles.evaluated : styles.unavailable}>
            {zone.status === 'evaluated' ? 'Evaluada' : zone.status === 'excluded' ? 'Excluida por ti' : 'No se pudo evaluar'}
          </span>
        </div>
        {zone.status === 'evaluated' && zone.score !== null && <strong className={styles.zoneScore}>{Math.round(zone.score)} / 100</strong>}
        <p>{zone.reason}</p>
      </li>)}
    </ul>
    <p className={styles.note}>{posture.score === null
      ? 'Las zonas excluidas o sin información suficiente no se puntuaron.'
      : 'Las zonas excluidas o sin información suficiente no reducen tu puntaje.'}</p>
    {posture.comparisonNote && <p className={styles.note}>{posture.comparisonNote}</p>}
  </section>;
}
