import type {
  MasterRetentionPolicyCurrent,
  RecordingUnavailableReason,
  RetentionKeepMode,
} from '../types/api';

export const RETENTION_MIN_TERM_DAYS = 1;
export const RETENTION_MAX_TERM_DAYS = 365;
export const RETENTION_TERM_PRESETS = [7, 15, 30, 60, 90, 180, 365] as const;

export interface RetentionDraftValidation {
  valid: boolean;
  error: string;
  payload: {
    keep: RetentionKeepMode;
    termDays: number | null;
  } | null;
}

export interface RecordingAvailabilityInput {
  recordingUrl?: string | null;
  recordingAvailable?: boolean;
  recordingUnavailableReason?: RecordingUnavailableReason | null;
  recordingExpiresAt?: string | null;
}

export interface RecordingAvailabilityState {
  available: boolean;
  reason: RecordingUnavailableReason | null;
  message: string;
  expiresLabel: string | null;
}

export function validateRetentionDraft(
  keep: RetentionKeepMode,
  termDaysInput: string | number | null | undefined,
): RetentionDraftValidation {
  if (keep === 'metrics_only') {
    return {
      valid: true,
      error: '',
      payload: { keep: 'metrics_only', termDays: null },
    };
  }

  if (keep !== 'full_recording') {
    return {
      valid: false,
      error: 'Selecciona un modo de retención válido.',
      payload: null,
    };
  }

  const raw =
    typeof termDaysInput === 'number'
      ? String(termDaysInput)
      : String(termDaysInput ?? '').trim();

  if (!raw || !/^\d+$/.test(raw)) {
    return {
      valid: false,
      error: `Ingresa un número entero de días entre ${RETENTION_MIN_TERM_DAYS} y ${RETENTION_MAX_TERM_DAYS}.`,
      payload: null,
    };
  }

  const parsed = Number.parseInt(raw, 10);
  if (
    !Number.isSafeInteger(parsed) ||
    parsed < RETENTION_MIN_TERM_DAYS ||
    parsed > RETENTION_MAX_TERM_DAYS
  ) {
    return {
      valid: false,
      error: `El plazo debe estar entre ${RETENTION_MIN_TERM_DAYS} y ${RETENTION_MAX_TERM_DAYS} días.`,
      payload: null,
    };
  }

  return {
    valid: true,
    error: '',
    payload: { keep: 'full_recording', termDays: parsed },
  };
}

export function hasRetentionDraftChanged(
  current: Pick<MasterRetentionPolicyCurrent, 'keep' | 'termDays' | 'isDefault'>,
  keep: RetentionKeepMode,
  normalizedTermDays: number | null,
): boolean {
  if (current.isDefault) return true;
  if (current.keep !== keep) return true;
  return (current.termDays ?? null) !== (normalizedTermDays ?? null);
}

export function formatKeepModeLabel(
  keep: RetentionKeepMode,
  termDays: number | null,
): string {
  if (keep === 'metrics_only') {
    return 'Solo métricas y transcripción (sin video)';
  }
  const days = termDays ?? 30;
  return `Grabación completa (${days} ${days === 1 ? 'día' : 'días'})`;
}

export function formatRetentionExpiration(
  isoDate: string | null | undefined,
): string | null {
  if (!isoDate) return null;
  const parsed = new Date(isoDate);
  if (Number.isNaN(parsed.getTime())) return null;
  return parsed.toLocaleDateString('es-CL', {
    day: 'numeric',
    month: 'short',
    year: 'numeric',
  });
}

export function recordingUnavailableMessage(
  reason: RecordingUnavailableReason | null | undefined,
): string {
  switch (reason) {
    case 'metrics_only':
      return 'Grabación no disponible: la política de privacidad de tu empresa conserva únicamente métricas y transcripción.';
    case 'expired':
      return 'Grabación no disponible: expiró conforme al plazo de retención vigente.';
    case 'deleted':
      return 'Grabación no disponible: el video fue eliminado del almacenamiento.';
    case 'storage_unconfigured':
      return 'Grabación no disponible en este entorno de almacenamiento.';
    default:
      return 'La grabación de esta sesión no está disponible.';
  }
}

export function describeRecordingAvailability(
  report: RecordingAvailabilityInput | null | undefined,
): RecordingAvailabilityState {
  if (!report) {
    return {
      available: false,
      reason: null,
      message: 'La grabación de esta sesión no está disponible.',
      expiresLabel: null,
    };
  }

  const expiresFormatted = formatRetentionExpiration(report.recordingExpiresAt);
  const expiresLabel = expiresFormatted
    ? `Disponible hasta el ${expiresFormatted}`
    : null;

  if (report.recordingAvailable === false) {
    const reason = report.recordingUnavailableReason ?? null;
    return {
      available: false,
      reason,
      message: recordingUnavailableMessage(reason),
      expiresLabel: null,
    };
  }

  if (report.recordingAvailable === true || Boolean(report.recordingUrl)) {
    return {
      available: true,
      reason: null,
      message: '',
      expiresLabel,
    };
  }

  if (report.recordingUnavailableReason) {
    return {
      available: false,
      reason: report.recordingUnavailableReason,
      message: recordingUnavailableMessage(report.recordingUnavailableReason),
      expiresLabel: null,
    };
  }

  return {
    available: true,
    reason: null,
    message: '',
    expiresLabel,
  };
}
