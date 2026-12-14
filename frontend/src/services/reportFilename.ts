/** Keep report dates consistent across browsers and with the Chilean session date. */
export const REPORT_TIME_ZONE = 'America/Santiago';

export interface ReportIdentity {
  spokespersonName?: string | null;
  sessionStartedAt?: string | null;
  sessionCompletedAt?: string | null;
}

export function reportSessionDate(identity: ReportIdentity): string | null {
  for (const value of [identity.sessionStartedAt, identity.sessionCompletedAt]) {
    if (!value) continue;
    // SQL timestamps without an offset represent UTC, not the browser's timezone.
    const normalized = /^\d{4}-\d{2}-\d{2}T/.test(value) && !/(Z|[+-]\d{2}:?\d{2})$/i.test(value) ? `${value}Z` : value;
    const date = new Date(normalized);
    if (Number.isNaN(date.getTime())) continue;
    if (/^\d{4}-\d{2}-\d{2}$/.test(value)) return value;
    const parts = new Intl.DateTimeFormat('en', {
      timeZone: REPORT_TIME_ZONE, year: 'numeric', month: '2-digit', day: '2-digit',
    }).formatToParts(date);
    const part = (type: string) => parts.find(item => item.type === type)!.value;
    return `${part('year')}-${part('month')}-${part('day')}`;
  }
  return null;
}

export function reportFilename(identity: ReportIdentity, sessionId: string): string {
  const name = (identity.spokespersonName || '').normalize('NFKC')
    .replace(/[\p{Cc}\p{Cf}<>:"/\\|?*]+/gu, ' ')
    .replace(/[^\p{L}\p{N} _-]/gu, '')
    .trim().replace(/[\s_-]+/g, '-').slice(0, 100).replace(/-+$/, '');
  const date = reportSessionDate(identity) || 'sin-fecha';
  const fallback = sessionId.replace(/[^a-zA-Z0-9_-]/g, '').slice(0, 64) || 'sesion';
  return `reporte-voxready-${date}-${name || `vocero-${fallback}`}.pdf`;
}
