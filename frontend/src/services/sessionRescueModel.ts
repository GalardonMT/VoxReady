export interface FailedSessionItem {
  sessionId: string;
  internalId: string;
  clientId: string | null;
  clientName: string;
  spokespersonId: string | null;
  spokespersonName: string;
  spokespersonEmail: string | null;
  scenarioId: string | null;
  scenarioTitle: string;
  createdAt: string | null;
  finishedAt: string | null;
  updatedAt: string | null;
  recordingBlobPath: string | null;
  hasRecording: boolean;
  lastJobId: string | null;
  failureCode: string | null;
  failureReason: string | null;
  isRetryable: boolean;
  attemptNo: number;
}

export interface ReconciliationSummary {
  skipped: boolean;
  scanned: number;
  repairedToCompleted: number;
  markedFailed: number;
  markedCancelled: number;
  errored: number;
}

export interface FailedSessionsResponse {
  items: FailedSessionItem[];
  total: number;
  retryableCount: number;
  nonRetryableCount: number;
  limit: number;
  offset: number;
  reconciliation: ReconciliationSummary | null;
}

export interface ReEvaluateResponse {
  sessionId: string;
  status: 'analyzing';
  analysisId: string;
  attemptNo: number;
  blobPath: string;
  estimatedSeconds: number;
}

const FAILURE_CODE_LABELS: Record<string, string> = {
  worker_timeout: 'Tiempo de espera agotado',
  upload_unfinalized: 'Subida sin cierre (/finish)',
  worker_dispatch_failed: 'Error al despachar al worker',
  invalid_media: 'Grabación inválida o sin audio',
  invalid_request: 'Inconsistencia de sesión/rúbrica',
  vision_error: 'Error en análisis de visión',
  asr_error: 'Error en transcripción/audio',
  llm_error: 'Error en evaluación LLM',
  db_error: 'Error de base de datos',
  pipeline_error: 'Error técnico en pipeline',
};

export function failureCodeLabel(code: string | null | undefined): string {
  if (!code) return 'Error de análisis';
  return FAILURE_CODE_LABELS[code] || code;
}

export function canReEvaluateSession(item: Pick<FailedSessionItem, 'hasRecording' | 'isRetryable'>): boolean {
  return Boolean(item.hasRecording && item.isRetryable);
}

export function filterFailedSessions(
  items: FailedSessionItem[],
  query: string,
  filterMode: 'all' | 'retryable' | 'non_retryable',
): FailedSessionItem[] {
  const needle = query.trim().toLowerCase();
  return items.filter((item) => {
    if (filterMode === 'retryable' && !canReEvaluateSession(item)) return false;
    if (filterMode === 'non_retryable' && canReEvaluateSession(item)) return false;
    if (!needle) return true;
    const haystack = [
      item.sessionId,
      item.clientName,
      item.spokespersonName,
      item.spokespersonEmail || '',
      item.scenarioTitle,
      failureCodeLabel(item.failureCode),
      item.failureReason || '',
    ]
      .join(' ')
      .toLowerCase();
    return haystack.includes(needle);
  });
}

export function reconciliationNotice(summary: ReconciliationSummary | null | undefined): string | null {
  if (!summary || summary.skipped) return null;
  const parts: string[] = [];
  if (summary.markedFailed > 0) {
    parts.push(`${summary.markedFailed} ${summary.markedFailed === 1 ? 'sesión pasada' : 'sesiones pasadas'} a fallida`);
  }
  if (summary.markedCancelled > 0) {
    parts.push(`${summary.markedCancelled} ${summary.markedCancelled === 1 ? 'sesión cerrada' : 'sesiones cerradas'} como cancelada`);
  }
  if (summary.repairedToCompleted > 0) {
    parts.push(`${summary.repairedToCompleted} ${summary.repairedToCompleted === 1 ? 'sesión reparada' : 'sesiones reparadas'} a completada`);
  }
  if (parts.length === 0) return null;
  return `Actualización automática de estados: ${parts.join(', ')}.`;
}

export function formatRescueDate(iso: string | null | undefined): string {
  if (!iso) return '—';
  const parsed = new Date(iso);
  if (Number.isNaN(parsed.getTime())) return iso;
  return new Intl.DateTimeFormat('es-CL', {
    dateStyle: 'short',
    timeStyle: 'short',
  }).format(parsed);
}
