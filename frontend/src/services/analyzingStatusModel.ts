export type AnalyzingTerminalState =
  | {
      kind: 'failed';
      title: string;
      message: string;
    }
  | {
      kind: 'cancelled';
      title: string;
      message: string;
    };

export type AnalyzingPollOutcome =
  | { kind: 'completed' }
  | { kind: 'pending' }
  | AnalyzingTerminalState;

function extractHttpStatus(error: unknown): number | null {
  if (!error || typeof error !== 'object') return null;
  const candidate = error as { status?: unknown; problem?: { status?: unknown } };
  if (typeof candidate.problem?.status === 'number') return candidate.problem.status;
  if (typeof candidate.status === 'number') return candidate.status;
  return null;
}

function extractMessage(error: unknown): string {
  if (error instanceof Error && error.message.trim()) return error.message.trim();
  if (error && typeof error === 'object') {
    const candidate = error as { message?: unknown; problem?: { detail?: unknown } };
    if (typeof candidate.problem?.detail === 'string' && candidate.problem.detail.trim()) {
      return candidate.problem.detail.trim();
    }
    if (typeof candidate.message === 'string' && candidate.message.trim()) {
      return candidate.message.trim();
    }
  }
  return '';
}

export function classifyAnalyzingResponse(raw: {
  status?: string;
  puntuacion_global?: unknown;
  message?: string;
} | null | undefined): AnalyzingPollOutcome {
  if (!raw) return { kind: 'pending' };
  const status = String(raw.status || '').toLowerCase();
  if (status === 'completed' || raw.puntuacion_global) {
    return { kind: 'completed' };
  }
  if (status === 'failed') {
    return {
      kind: 'failed',
      title: 'No pudimos completar el análisis',
      message:
        raw.message?.trim() ||
        'Ocurrió un problema al procesar la sesión. Tu grabación quedó resguardada para revisión o re-evaluación.',
    };
  }
  if (status === 'cancelled') {
    return {
      kind: 'cancelled',
      title: 'Sesión cancelada',
      message:
        raw.message?.trim() ||
        'Esta sesión fue cancelada y no cuenta con informe disponible.',
    };
  }
  return { kind: 'pending' };
}

export function classifyAnalyzingError(error: unknown): AnalyzingPollOutcome {
  const status = extractHttpStatus(error);
  const detail = extractMessage(error);
  if (status === 422) {
    return {
      kind: 'failed',
      title: 'No pudimos completar el análisis',
      message:
        detail ||
        'Ocurrió un problema al procesar la sesión. Tu grabación quedó resguardada para revisión o re-evaluación.',
    };
  }
  if (status === 410) {
    return {
      kind: 'cancelled',
      title: 'Sesión cancelada',
      message:
        detail ||
        'Esta sesión fue cancelada y no cuenta con informe disponible.',
    };
  }
  return { kind: 'pending' };
}
