import type { BodyContinuity } from '../types/api';

export interface PostureZoneModel {
  key: 'head' | 'shoulders' | 'torso';
  label: string;
  status: 'evaluated' | 'excluded' | 'unavailable';
  score: number | null;
  reason: string;
}
export interface PostureReportModel {
  score: number | null;
  status: 'evaluated' | 'partial' | 'unavailable';
  summary: string;
  zones: PostureZoneModel[];
  referenceId?: string;
  referenceRevision?: number;
  policyFingerprint?: string;
  comparisonNote: string;
}

function record(value: unknown): Record<string, unknown> {
  return value !== null && typeof value === 'object' && !Array.isArray(value) ? value as Record<string, unknown> : {};
}
export function reportScore(value: unknown): number | null {
  return typeof value === 'number' && Number.isFinite(value) && value >= 0 && value <= 100 ? value : null;
}
export function getBodyContinuity(report: unknown): BodyContinuity | undefined {
  const data = record(report);
  const vision = record(record(data.metrics).vision);
  const source = data.bodyContinuity ?? vision.bodyContinuity ?? vision.body_continuity ?? data.body_continuity;
  return source !== null && typeof source === 'object' && !Array.isArray(source) ? source as BodyContinuity : undefined;
}
function unavailableReason(reason: unknown): string {
  if (reason === 'user_skipped') return 'Continuaste sin evaluación corporal.';
  if (reason === 'framing_not_comparable') return 'El encuadre no permitió comparar esta zona.';
  if (typeof reason === 'string' && reason.startsWith('incompatible_')) return 'La referencia no pudo compararse con esta grabación.';
  if (reason === 'out_of_frame' || reason === 'not_detected' || reason === 'low_confidence') return 'Esta zona no se vio con suficiente claridad.';
  return 'No hubo información suficiente para evaluar esta zona.';
}

export function getPostureReport(report: unknown): PostureReportModel | null {
  const continuity = getBodyContinuity(report);
  if (!continuity) return null;
  const global = record(continuity.global);
  const rawZones = record(global.zones);
  const excluded = Array.isArray(continuity.userExcludedZones) ? continuity.userExcludedZones : [];
  const names = [['head', 'Cabeza'], ['shoulders', 'Hombros'], ['torso', 'Tronco']] as const;
  const zones: PostureZoneModel[] = names.map(([key, label]) => {
    const zone = record(rawZones[key]);
    if (excluded.includes(key)) return { key, label, status: 'excluded', score: null, reason: 'Elegiste excluir esta zona.' };
    const score = zone.status === 'valid' || zone.status === 'partial' ? reportScore(zone.score) : null;
    return score !== null
      ? { key, label, status: 'evaluated', score, reason: zone.status === 'partial' ? 'Se evaluó con las medidas disponibles.' : 'Se comparó con tu postura de referencia.' }
      : { key, label, status: 'unavailable', score: null, reason: unavailableReason(zone.reason ?? global.reason) };
  });
  const evaluated = zones.filter(zone => zone.status === 'evaluated');
  const score = evaluated.length && global.status !== 'unavailable' ? reportScore(global.bodyScore) : null;
  const partial = global.status === 'partial' || zones.some(zone => zone.status !== 'evaluated');
  return {
    score,
    status: score === null ? 'unavailable' : partial ? 'partial' : 'evaluated',
    summary: score === null
      ? global.reason === 'user_skipped' ? 'Continuaste esta sesión sin evaluación corporal.' : 'No se pudo evaluar la postura en esta sesión.'
      : partial ? 'El resultado considera únicamente las zonas que pudieron evaluarse.' : 'Se evaluaron los cambios sostenidos respecto de tu postura de referencia.',
    zones,
    referenceId: typeof continuity.referenceId === 'string' ? continuity.referenceId : undefined,
    referenceRevision: typeof continuity.referenceRevision === 'number' ? continuity.referenceRevision : undefined,
    policyFingerprint: typeof continuity.policyFingerprint === 'string' ? continuity.policyFingerprint : undefined,
    comparisonNote: 'Los resultados con distinta cobertura o método no son directamente comparables.',
  };
}
