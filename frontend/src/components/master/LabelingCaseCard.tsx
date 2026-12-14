import { CalendarDays, Check, Clock3, UserRound } from 'lucide-react';
import type { LabelingCase } from '../../types/api';
import { formatCaseDateTime, formatDuration, formatScore, labelingReasonLabel } from '../../services/labelingModel';
import { LABELING_TIME_ZONE } from '../../services/labelingQueueModel';
import styles from './LabelingQueueView.module.css';

interface LabelingCaseCardProps {
  item: LabelingCase;
  selected: boolean;
  disabled: boolean;
  onSelect: () => void;
}

export function LabelingCaseCard({ item, selected, disabled, onSelect }: LabelingCaseCardProps) {
  const date = item.status === 'pending' ? item.session.finishedAt : item.latestReview?.submittedAt ?? null;
  const duration = formatDuration(item.session.durationSeconds);

  return (
    <div className={styles.caseCard} data-selected={selected}>
      <button type="button" className={styles.caseSelect} onClick={onSelect} disabled={disabled} aria-pressed={selected}>
      <span className={styles.caseHeader}>
        <strong className={styles.caseNumber}>Caso #{item.caseNumber}</strong>
        <span className={styles.caseStatus}>
          {selected && <Check size={13} strokeWidth={2.5} aria-hidden="true" />}
          {selected ? 'Abierto' : item.status === 'reviewed' ? 'Revisado' : 'Pendiente'}
        </span>
      </span>

      <span className={styles.caseSpeaker}>
        <UserRound size={14} aria-hidden="true" />
        <span>Vocero <strong>{item.speakerName || 'Nombre no disponible'}</strong></span>
      </span>
      <span className={styles.caseCompany}>Empresa: <strong>{item.client.displayName}</strong></span>
      <span className={styles.caseScenario}>{item.scenario.title || 'Escenario sin título'}</span>
      <span className={styles.caseDate}>
        <CalendarDays size={14} aria-hidden="true" />
        <span>{item.status === 'pending' ? 'Sesión' : 'Revisión'} · <time dateTime={date ?? undefined}>
          {formatCaseDateTime(date, 'es-CL', LABELING_TIME_ZONE)}
        </time></span>
      </span>

      <span className={styles.caseReason} data-reason={item.queueReason}>
        <span className={styles.reasonDot} aria-hidden="true" />
        <span>{labelingReasonLabel(item)}</span>
      </span>

      <span className={styles.caseFooter}>
        <span className={styles.caseDuration}>
          <Clock3 size={14} aria-hidden="true" />
          <span>{duration === '--:--' ? 'Sin duración' : duration}</span>
        </span>
        <span className={styles.caseScore}>
          <span>Puntaje IA</span>
          <strong>{formatScore(item.report.overallScore)}</strong>
        </span>
      </span>
      </button>
    </div>
  );
}
