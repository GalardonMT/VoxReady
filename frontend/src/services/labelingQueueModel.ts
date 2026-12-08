import type { LabelingCaseListResponse, LabelingCaseSort, LabelingCaseStatus, LabelingQueueReason } from '../types/api';

export const LABELING_TIME_ZONE = 'America/Santiago';

export interface LabelingQueueFilters {
  page: number;
  q: string;
  queueReason: LabelingQueueReason | '';
  from: string;
  to: string;
  sort: LabelingCaseSort;
}

export type LabelingQueueOptions = Partial<LabelingQueueFilters> & { limit?: number };

export function defaultLabelingFilters(): LabelingQueueFilters {
  return { page: 1, q: '', queueReason: '', from: '', to: '', sort: 'date_desc' };
}

export function labelingListUrl(status: LabelingCaseStatus, options: LabelingQueueOptions = {}): string {
  const params = new URLSearchParams({ status, limit: String(options.limit ?? 10) });
  if (options.page !== undefined) params.set('page', String(options.page));
  if (options.q?.trim()) params.set('q', options.q.trim());
  if (options.queueReason) params.set('queueReason', options.queueReason);
  if (options.from) params.set('from', options.from);
  if (options.to) params.set('to', options.to);
  if (options.sort) params.set('sort', options.sort);
  return `/api/master/labeling-cases?${params}`;
}

export function labelingDateError(from: string, to: string): string | null {
  for (const day of [from, to]) {
    if (!day) continue;
    const parsed = new Date(`${day}T12:00:00Z`);
    if (!/^[0-9]{4}-[0-9]{2}-[0-9]{2}$/.test(day)
      || !Number.isFinite(parsed.getTime()) || parsed.toISOString().slice(0, 10) !== day || day.startsWith('0000')) {
      return 'Selecciona fechas válidas.';
    }
  }
  if (to === '9999-12-31') return 'La fecha final debe ser anterior al 31 de diciembre de 9999.';
  return from && to && from > to ? 'La fecha final debe ser igual o posterior a la inicial.' : null;
}

/** One recovery attempt; a moving queue must not cause an unbounded fetch loop. */
export async function loadLabelingPage(
  fetchPage: (page: number) => Promise<LabelingCaseListResponse>,
  requestedPage: number,
  signal: AbortSignal,
): Promise<LabelingCaseListResponse> {
  const first = await fetchPage(requestedPage);
  signal.throwIfAborted();
  const last = Math.max(1, first.totalPages);
  if (requestedPage <= last) return first;
  const recovered = await fetchPage(last);
  signal.throwIfAborted();
  if (recovered.page > Math.max(1, recovered.totalPages)) {
    throw new Error('La cola cambió mientras se consultaba. Actualiza los resultados.');
  }
  return recovered;
}

export function labelingResultRange(page: LabelingCaseListResponse): string {
  if (page.total === 0) return '0 casos';
  const first = (page.page - 1) * page.limit + 1;
  return `${first}–${first + page.items.length - 1} de ${page.total}`;
}
