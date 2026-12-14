import type {
  DeletionExecutionSummary,
  DeletionRequestScope,
  DeletionRequestStatus,
} from '../types/api';

export const DELETION_MAX_REASON_LEN = 500;
export const DELETION_MIN_REJECTION_NOTE_LEN = 5;
export const DELETION_MAX_RESOLUTION_NOTE_LEN = 500;

export interface DeletionDraftValidation {
  valid: boolean;
  error: string;
  payload: {
    scope: DeletionRequestScope;
    sessionId: string | null;
    reason: string | null;
  } | null;
}

export interface DeletionProcessValidation {
  valid: boolean;
  error: string;
  payload: {
    decision: 'approve' | 'reject';
    resolutionNote: string | null;
  } | null;
}

export function validateDeletionRequestDraft(input: {
  scope: DeletionRequestScope;
  sessionId?: string | null;
  reason?: string | null;
}): DeletionDraftValidation {
  const { scope } = input;
  if (scope !== 'single_session' && scope !== 'all_recordings' && scope !== 'full_account') {
    return {
      valid: false,
      error: 'Selecciona un alcance de borrado válido.',
      payload: null,
    };
  }

  const cleanedSession = (input.sessionId ?? '').trim() || null;
  if (scope === 'single_session' && !cleanedSession) {
    return {
      valid: false,
      error: 'Selecciona la sesión específica que deseas eliminar.',
      payload: null,
    };
  }

  const cleanedReason = (input.reason ?? '').trim() || null;
  if (cleanedReason && cleanedReason.length > DELETION_MAX_REASON_LEN) {
    return {
      valid: false,
      error: `El motivo no puede superar ${DELETION_MAX_REASON_LEN} caracteres.`,
      payload: null,
    };
  }

  return {
    valid: true,
    error: '',
    payload: {
      scope,
      sessionId: scope === 'single_session' ? cleanedSession : null,
      reason: cleanedReason,
    },
  };
}

export function validateDeletionProcessDraft(input: {
  decision: 'approve' | 'reject';
  resolutionNote?: string | null;
}): DeletionProcessValidation {
  const { decision } = input;
  if (decision !== 'approve' && decision !== 'reject') {
    return {
      valid: false,
      error: 'La decisión debe ser aprobar o rechazar.',
      payload: null,
    };
  }

  const cleanedNote = (input.resolutionNote ?? '').trim() || null;
  if (cleanedNote && cleanedNote.length > DELETION_MAX_RESOLUTION_NOTE_LEN) {
    return {
      valid: false,
      error: `La nota de resolución no puede superar ${DELETION_MAX_RESOLUTION_NOTE_LEN} caracteres.`,
      payload: null,
    };
  }

  if (decision === 'reject' && (!cleanedNote || cleanedNote.length < DELETION_MIN_REJECTION_NOTE_LEN)) {
    return {
      valid: false,
      error: `Al rechazar una solicitud debes ingresar una justificación de al menos ${DELETION_MIN_REJECTION_NOTE_LEN} caracteres.`,
      payload: null,
    };
  }

  return {
    valid: true,
    error: '',
    payload: {
      decision,
      resolutionNote: cleanedNote,
    },
  };
}

export function formatDeletionScopeLabel(scope: DeletionRequestScope): string {
  switch (scope) {
    case 'single_session':
      return 'Una sesión específica';
    case 'all_recordings':
      return 'Todas mis grabaciones e historial';
    case 'full_account':
      return 'Cuenta completa y todos mis datos';
    default:
      return scope;
  }
}

export function formatDeletionStatusLabel(status: DeletionRequestStatus): string {
  switch (status) {
    case 'pending':
      return 'Pendiente';
    case 'completed':
      return 'Completada';
    case 'rejected':
      return 'Rechazada';
    default:
      return status;
  }
}

export function formatExecutionSummary(summary: DeletionExecutionSummary | null | undefined): string {
  if (!summary) return '—';
  const parts = [
    `Sesiones borradas: ${summary.sessionsErased}`,
    `Videos: ${summary.recordingBlobsDeleted}`,
    `Evidencia QA: ${summary.labelingEvidencePurged}`,
    `Reportes: ${summary.reportBlobsDeleted}`,
  ];
  if (summary.accountAnonymized) {
    parts.push('Cuenta anonimizada');
  }
  return parts.join(' · ');
}
