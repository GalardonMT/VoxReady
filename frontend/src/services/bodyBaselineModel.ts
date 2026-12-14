import type { BodyBaselineComparison, BodyBaselineZone } from '../types/api';

export const BASELINE_STATIC_SECONDS = 6;
export const BASELINE_SPEAKING_SECONDS = 20;
export const BASELINE_TOTAL_SECONDS = BASELINE_STATIC_SECONDS + BASELINE_SPEAKING_SECONDS;
export const BASELINE_MIN_FINISH_SECONDS = 16;
export const BASELINE_HYBRID_WAIT_TIMEOUT_SECONDS = 18;

export const BASELINE_PROMPT_QUESTION = '¿Cuál es una idea importante que te gustaría comunicar hoy?';

export const BASELINE_ZONE_LABELS: Record<BodyBaselineZone, string> = {
  head: 'Cabeza y mirada',
  shoulders: 'Hombros y apertura',
  torso: 'Tronco y postura',
  hands: 'Manos y gestos',
};

export const BASELINE_SCORE_ZONE_LABELS: Record<'head' | 'shoulders' | 'torso' | 'stability', string> = {
  head: 'Cabeza y mentón',
  shoulders: 'Hombros y apertura',
  torso: 'Tronco y postura',
  stability: 'Estabilidad general',
};

export type BaselinePostureGroupId = 'head' | 'shoulders_torso' | 'hands';

export interface BaselinePostureGroup {
  id: BaselinePostureGroupId;
  title: string;
  description: string;
  zones: BodyBaselineZone[];
}

export const BASELINE_POSTURE_GROUPS: BaselinePostureGroup[] = [
  {
    id: 'head',
    title: 'Cabeza y mentón',
    description:
      '“Mira hacia la cámara y mantén la cabeza en una posición natural, con el mentón aproximadamente paralelo al suelo. Esto favorece una orientación clara del rostro y evita tensiones innecesarias al hablar.”',
    zones: ['head'],
  },
  {
    id: 'shoulders_torso',
    title: 'Hombros y torso',
    description:
      '“Deja que los hombros descansen, ligeramente abiertos y sin forzarlos hacia atrás. Mantén el torso erguido, pero cómodo, para facilitar una respiración libre y una presencia comunicacional estable.”',
    zones: ['shoulders', 'torso'],
  },
  {
    id: 'hands',
    title: 'Manos y gestos',
    description:
      '“Permite que tus manos se muevan de manera natural cuando hables. Buscamos que los gestos acompañen tus ideas, no que permanezcas inmóvil.”',
    zones: ['hands'],
  },
];

export function resolveExcludedZonesFromGroups(
  excludedGroups: Iterable<BaselinePostureGroupId>,
): BodyBaselineZone[] {
  const excludedSet = new Set(excludedGroups);
  const zones: BodyBaselineZone[] = [];
  for (const group of BASELINE_POSTURE_GROUPS) {
    if (!excludedSet.has(group.id)) continue;
    for (const z of group.zones) {
      if (!zones.includes(z)) zones.push(z);
    }
  }
  return zones;
}

export interface BaselineRecordingStage {
  phase: 'static' | 'speaking';
  elapsedSec: number;
  remainingTotalSec: number;
  remainingPhaseSec: number;
  progressPct: number;
  canFinishEarly: boolean;
  headline: string;
  instruction: string;
}

export function getBaselineRecordingStage(elapsedSeconds: number): BaselineRecordingStage {
  const safeElapsed = Math.max(0, Math.min(BASELINE_TOTAL_SECONDS, elapsedSeconds));
  const remainingTotal = Math.max(0, Math.ceil(BASELINE_TOTAL_SECONDS - safeElapsed));
  const progressPct = Math.round((safeElapsed / BASELINE_TOTAL_SECONDS) * 100);

  if (safeElapsed < BASELINE_STATIC_SECONDS) {
    const remainingStatic = Math.max(1, Math.ceil(BASELINE_STATIC_SECONDS - safeElapsed));
    return {
      phase: 'static',
      elapsedSec: safeElapsed,
      remainingTotalSec: remainingTotal,
      remainingPhaseSec: remainingStatic,
      progressPct,
      canFinishEarly: false,
      headline: 'Paso 1 de 2 · Mantén tu postura cómoda',
      instruction: `Mira hacia la cámara con hombros relajados y mentón paralelo al suelo (${remainingStatic} s)…`,
    };
  }

  const speakingElapsed = safeElapsed - BASELINE_STATIC_SECONDS;
  const remainingSpeaking = Math.max(0, Math.ceil(BASELINE_SPEAKING_SECONDS - speakingElapsed));
  return {
    phase: 'speaking',
    elapsedSec: safeElapsed,
    remainingTotalSec: remainingTotal,
    remainingPhaseSec: remainingSpeaking,
    progressPct,
    canFinishEarly: safeElapsed >= BASELINE_MIN_FINISH_SECONDS,
    headline: 'Paso 2 de 2 · Responde con naturalidad',
    instruction: `Habla con tu ritmo y gestos naturales (${remainingSpeaking} s restantes).`,
  };
}

export function formatBaselineZoneLabel(zone: string): string {
  return BASELINE_ZONE_LABELS[zone as BodyBaselineZone] || zone;
}

export function describeReportBaselineMode(baseline?: BodyBaselineComparison | null): {
  isPersonal: boolean;
  badgeLabel: string;
  summaryText: string;
  visibleZones: string[];
  excludedZones: string[];
  observations: string[];
  excludedNotice: string | null;
} {
  if (baseline && baseline.mode === 'personal_baseline') {
    const visible = (baseline.visibleZones || []).map(formatBaselineZoneLabel);
    const excluded = (baseline.excludedZones || []).map(formatBaselineZoneLabel);
    return {
      isPersonal: true,
      badgeLabel: 'Referencia corporal personal',
      summaryText:
        'Tu postura y presencia corporal fueron evaluadas comparándolas contra tu propia referencia registrada al inicio de esta sesión.',
      visibleZones: visible,
      excludedZones: excluded,
      observations: Array.isArray(baseline.observations) ? baseline.observations : [],
      excludedNotice: baseline.excludedNotice || null,
    };
  }

  return {
    isPersonal: false,
    badgeLabel: 'Evaluación postural estándar',
    summaryText:
      baseline?.status === 'skipped'
        ? 'Omitiste la calibración corporal inicial en esta sesión, por lo que se aplicó la evaluación postural estándar.'
        : 'Esta sesión se evaluó con la referencia postural estándar de VoxReady.',
    visibleZones: [],
    excludedZones: [],
    observations: [],
    excludedNotice: null,
  };
}
