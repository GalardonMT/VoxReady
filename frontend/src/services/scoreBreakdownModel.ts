import type { FullVisumReport } from '../types/api';

const POSTURE_ZONE_LABELS: Record<'head' | 'shoulders' | 'torso' | 'stability', string> = {
  head: 'Cabeza y mentón',
  shoulders: 'Hombros y apertura',
  torso: 'Tronco y postura',
  stability: 'Estabilidad general',
};

export type RubricAreaKey = 'expression' | 'voice' | 'coherence' | 'empathy';

export interface ScoreComponentRow {
  label: string;
  weightPct: number;
  rawScore: number | null;
  contribution: number | null;
  detail: string;
}

export interface PostureZoneBreakdownRow {
  zoneKey: 'head' | 'shoulders' | 'torso' | 'stability';
  label: string;
  effectiveWeightPct: number;
  score: number;
}

export interface CoherenceDimensionRow {
  key: string;
  label: string;
  weightPct: number;
  level: number | null;
  score: number | null;
  contribution: number | null;
}

export interface GlobalAreaRow {
  areaKey: RubricAreaKey;
  label: string;
  icon: string;
  score: number;
  weightPct: number;
  contribution: number;
}

export interface RubricScoreBreakdown {
  rubricVersionLabel: string;
  hasExactWeights: boolean;
  overallScore: number;
  computedGlobalScore: number;
  globalAreas: GlobalAreaRow[];
  expression: {
    score: number;
    weightPct: number;
    mode: 'personal_baseline' | 'standard';
    components: ScoreComponentRow[];
    postureZones: PostureZoneBreakdownRow[];
    excludedNotice: string | null;
  };
  voice: {
    score: number;
    weightPct: number;
    components: ScoreComponentRow[];
  };
  coherence: {
    score: number;
    weightPct: number;
    rawJudgeScore: number | null;
    redLineInfraction: boolean;
    redLineCap: number;
    redLineEvidence: string | null;
    dimensions: CoherenceDimensionRow[];
  };
  empathy: {
    score: number;
    weightPct: number;
    components: ScoreComponentRow[];
  };
}

const DEFAULT_AREA_WEIGHTS: Record<RubricAreaKey, number> = {
  expression: 25,
  voice: 25,
  coherence: 35,
  empathy: 15,
};

const AREA_META: Record<RubricAreaKey, { label: string; icon: string }> = {
  expression: { label: 'Expresión No Verbal', icon: '👁️' },
  voice: { label: 'Tono y Prosodia', icon: '🎙️' },
  coherence: { label: 'Coherencia / Mensajes', icon: '📄' },
  empathy: { label: 'Empatía y Crisis', icon: '🤝' },
};

const POSTURE_BASE_WEIGHTS: Record<'head' | 'shoulders' | 'torso' | 'stability', number> = {
  head: 0.35,
  shoulders: 0.30,
  torso: 0.20,
  stability: 0.15,
};

const JUDGE_DIMENSIONS: Array<{ key: string; label: string; weightPct: number }> = [
  { key: 'pertinenciaRespuesta', label: 'Pertinencia de respuesta', weightPct: 25 },
  { key: 'alineacionMensajeClave', label: 'Alineación a mensajes clave', weightPct: 25 },
  { key: 'tecnicasControl', label: 'Técnicas de control (bridging/flagging)', weightPct: 15 },
  { key: 'consistenciaInstitucional', label: 'Consistencia institucional', weightPct: 15 },
  { key: 'asertividadHostilidad', label: 'Asertividad ante hostilidad', weightPct: 10 },
  { key: 'capacidadSintesis', label: 'Capacidad de síntesis', weightPct: 5 },
  { key: 'claridadMensaje', label: 'Claridad del mensaje', weightPct: 5 },
];

function round1(value: number): number {
  return Math.round(value * 10) / 10;
}

function round2(value: number): number {
  return Math.round(value * 100) / 100;
}

function toFinite(value: unknown): number | null {
  if (typeof value === 'number' && Number.isFinite(value)) return value;
  if (typeof value === 'string' && value.trim()) {
    const parsed = Number(value);
    return Number.isFinite(parsed) ? parsed : null;
  }
  return null;
}

function normalizeWeightPct(raw: unknown, fallback: number): number {
  const num = toFinite(raw);
  if (num === null || num < 0) return fallback;
  return round1(num <= 1 ? num * 100 : num);
}

export function buildRubricScoreBreakdown(report: FullVisumReport): RubricScoreBreakdown {
  const areaList = Array.isArray(report.areaScores) ? report.areaScores : [];
  const scoreMap: Partial<Record<RubricAreaKey, number>> = {};
  const inlineWeightMap: Partial<Record<RubricAreaKey, number>> = {};

  for (const item of areaList) {
    const key = String(item.area || '').toLowerCase().trim() as RubricAreaKey;
    if (key in DEFAULT_AREA_WEIGHTS) {
      const val = toFinite(item.value);
      if (val !== null) scoreMap[key] = val;
      if (item.weight !== undefined) {
        inlineWeightMap[key] = normalizeWeightPct(item.weight, DEFAULT_AREA_WEIGHTS[key]);
      }
    }
  }

  const cfgWeights = report.rubricConfig?.areaWeights || {};
  const hasExactWeights =
    Object.keys(cfgWeights).length === 4 || Object.keys(inlineWeightMap).length === 4;

  const weights: Record<RubricAreaKey, number> = {
    expression: normalizeWeightPct(cfgWeights.expression ?? inlineWeightMap.expression, DEFAULT_AREA_WEIGHTS.expression),
    voice: normalizeWeightPct(cfgWeights.voice ?? inlineWeightMap.voice, DEFAULT_AREA_WEIGHTS.voice),
    coherence: normalizeWeightPct(cfgWeights.coherence ?? inlineWeightMap.coherence, DEFAULT_AREA_WEIGHTS.coherence),
    empathy: normalizeWeightPct(cfgWeights.empathy ?? inlineWeightMap.empathy, DEFAULT_AREA_WEIGHTS.empathy),
  };

  const areaOrder: RubricAreaKey[] = ['expression', 'voice', 'coherence', 'empathy'];
  const globalAreas: GlobalAreaRow[] = areaOrder.map((key) => {
    const score = scoreMap[key] ?? 0;
    const weightPct = weights[key];
    return {
      areaKey: key,
      label: AREA_META[key].label,
      icon: AREA_META[key].icon,
      score,
      weightPct,
      contribution: round2((score * weightPct) / 100),
    };
  });

  const computedGlobalScore = round1(globalAreas.reduce((acc, row) => acc + row.contribution, 0));

  // --- 1. EXPRESIÓN NO VERBAL ---
  const vision = report.metrics?.vision;
  const baseline = vision?.bodyBaseline;
  const isPersonal = baseline?.mode === 'personal_baseline' && toFinite(baseline.personalizedPostureScore) !== null;
  const eyePct = toFinite(vision?.eyeContactPct);
  const handsVis = toFinite(vision?.handsVisiblePct);
  const handsAct = toFinite(vision?.handsActivePct);
  const gesticulationScore =
    handsVis !== null
      ? round1(handsAct !== null ? (handsVis * 0.5 + handsAct * 0.5) : handsVis)
      : null;
  const excludedSet = new Set(baseline?.excludedZones || []);

  const expressionComponents: ScoreComponentRow[] = [];
  const postureZones: PostureZoneBreakdownRow[] = [];

  if (isPersonal && baseline) {
    const postureScore = toFinite(baseline.personalizedPostureScore) ?? 0;
    const handsExcluded = excludedSet.has('hands');

    // Subzonas de postura con pesos renormalizados si hubo exclusiones
    const zScores = baseline.zoneScores || {};
    const activeEntries = (['head', 'shoulders', 'torso', 'stability'] as const)
      .map((zk) => ({ zk, val: toFinite(zScores[zk]) }))
      .filter((item): item is { zk: 'head' | 'shoulders' | 'torso' | 'stability'; val: number } => item.val !== null);
    const activeWeightSum = activeEntries.reduce((acc, item) => acc + POSTURE_BASE_WEIGHTS[item.zk], 0) || 1;
    for (const item of activeEntries) {
      postureZones.push({
        zoneKey: item.zk,
        label: POSTURE_ZONE_LABELS[item.zk],
        effectiveWeightPct: round1((POSTURE_BASE_WEIGHTS[item.zk] / activeWeightSum) * 100),
        score: round1(item.val),
      });
    }

    expressionComponents.push({
      label: 'Contacto visual a cámara',
      weightPct: 40,
      rawScore: eyePct !== null ? round1(eyePct) : null,
      contribution: eyePct !== null ? round2(eyePct * 0.40) : null,
      detail:
        eyePct !== null
          ? `${round1(eyePct)}% de fotogramas con mirada dirigida al lente.`
          : 'Sin telemetría de contacto visual registrada.',
    });
    expressionComponents.push({
      label: 'Postura personal vs. línea base',
      weightPct: 35,
      rawScore: round1(postureScore),
      contribution: round2(postureScore * 0.35),
      detail: `Promedio ponderado de ${postureZones.length || 1} subzona(s) calibradas respecto a tu referencia inicial.`,
    });
    if (handsExcluded) {
      expressionComponents.push({
        label: 'Manos y gestos (excluido)',
        weightPct: 25,
        rawScore: 50,
        contribution: round2(50 * 0.25),
        detail: 'Zona excluida: se asigna base neutra (50) para no castigar ni inflar el puntaje.',
      });
    } else {
      expressionComponents.push({
        label: 'Manos y gestos',
        weightPct: 25,
        rawScore: gesticulationScore,
        contribution: gesticulationScore !== null ? round2(gesticulationScore * 0.25) : null,
        detail:
          handsVis === null
            ? 'Sin telemetría de manos registrada.'
            : handsAct !== null
              ? `Visibilidad ${round1(handsVis)}% y gesticulación activa ${round1(handsAct)}%.`
              : `Visibilidad de manos observada: ${round1(handsVis)}%.`,
      });
    }
  } else {
    const shScore = toFinite(vision?.shoulderStabilityScore);
    const swayStd = toFinite(vision?.bodySwayStd) ?? 0;
    const swayPenalty = Math.min(40, swayStd * 800);
    const stdPosture = shScore !== null ? round1(Math.max(0, shScore - swayPenalty)) : null;

    expressionComponents.push({
      label: 'Contacto visual a cámara',
      weightPct: 40,
      rawScore: eyePct !== null ? round1(eyePct) : null,
      contribution: eyePct !== null ? round2(eyePct * 0.40) : null,
      detail:
        eyePct !== null
          ? `${round1(eyePct)}% de fotogramas con mirada directa.`
          : 'Sin telemetría de contacto visual registrada.',
    });
    expressionComponents.push({
      label: 'Estabilidad postural estándar',
      weightPct: 30,
      rawScore: stdPosture,
      contribution: stdPosture !== null ? round2(stdPosture * 0.30) : null,
      detail:
        shScore !== null
          ? `Estabilidad hombros (${round1(shScore)}%) menos penalización por balanceo (${round1(swayPenalty)} pts).`
          : 'Sin telemetría de postura estándar registrada.',
    });
    expressionComponents.push({
      label: 'Gesticulación (manos)',
      weightPct: 30,
      rawScore: gesticulationScore,
      contribution: gesticulationScore !== null ? round2(gesticulationScore * 0.30) : null,
      detail:
        handsVis === null
          ? 'Sin telemetría de manos registrada.'
          : handsAct !== null
            ? `Visibilidad ${round1(handsVis)}% y actividad ${round1(handsAct)}%.`
            : `Visibilidad de manos: ${round1(handsVis)}%.`,
    });
  }

  // --- 2. TONO Y PROSODIA ---
  const audio = report.metrics?.audio;
  const thresholds = report.rubricConfig?.thresholds || {};
  const wpmTh = thresholds['voice.wpm'] || {};
  const optLow = toFinite(wpmTh.optimalLow) ?? 120;
  const optHigh = toFinite(wpmTh.optimalHigh) ?? 150;
  const wpmIdeal = round1((optLow + optHigh) / 2);
  const prolongedAllow = toFinite(thresholds['voice.prolonged_pause']?.optimalMax) ?? 1;
  const hesitationAllow = toFinite(thresholds['voice.hesitation_pause']?.optimalMax) ?? 2;

  const wpmGlobal = toFinite(audio?.wpmGlobal);
  const scoreWpm =
    toFinite(audio?.scoreWpm) ??
    (wpmGlobal !== null ? round1(Math.max(0, Math.min(100, 100 - Math.abs(wpmIdeal - wpmGlobal) * 1.2))) : null);
  const scoreFluidez = toFinite(audio?.scoreFluidez);
  const scoreDiccion = toFinite(audio?.scoreDiccion);
  const fillerPct = toFinite(audio?.densidadMuletillasPct) ?? 0;
  const vacCount = toFinite(audio?.pausasVacilacion) ?? 0;
  const proCount = toFinite(audio?.pausasProlongadas) ?? 0;

  const voiceComponents: ScoreComponentRow[] = [
    {
      label: 'Ritmo de habla (WPM)',
      weightPct: 40,
      rawScore: scoreWpm,
      contribution: scoreWpm !== null ? round2(scoreWpm * 0.40) : null,
      detail:
        wpmGlobal !== null
          ? `${round1(wpmGlobal)} WPM frente al ideal ${wpmIdeal} WPM (rango óptimo ${optLow}–${optHigh}).`
          : 'Velocidad de habla evaluada frente al rango óptimo de la rúbrica.',
    },
    {
      label: 'Fluidez neta (pausas y muletillas)',
      weightPct: 35,
      rawScore: scoreFluidez,
      contribution: scoreFluidez !== null ? round2(scoreFluidez * 0.35) : null,
      detail: `Muletillas ${round1(fillerPct)}% · Pausas vacilación: ${vacCount} (franquicia ${hesitationAllow}) · Pausas prolongadas: ${proCount} (franquicia ${prolongedAllow}).`,
    },
    {
      label: 'Dicción / claridad fonética ASR',
      weightPct: 25,
      rawScore: scoreDiccion,
      contribution: scoreDiccion !== null ? round2(scoreDiccion * 0.25) : null,
      detail: 'Promedio de confianza fonética palabra por palabra en la transcripción automática.',
    },
  ];

  // --- 3. COHERENCIA / MENSAJES ---
  const judge = report.metrics?.judge;
  const dims = judge?.dimensiones || {};
  const redLineCap = toFinite(thresholds['content.red_line_cap']?.cap) ?? 20;
  const redLineInfraction = Boolean(judge?.infraccionLineaRoja);
  const rawJudgeScore = toFinite(judge?.puntajeGlobal100);

  const coherenceDimensions: CoherenceDimensionRow[] = JUDGE_DIMENSIONS.map((def) => {
    const dim = dims[def.key];
    const level = toFinite(dim?.nivel);
    const score =
      toFinite(dim?.score) ?? (level !== null ? round1(((level - 1) / 4) * 100) : null);
    return {
      key: def.key,
      label: def.label,
      weightPct: def.weightPct,
      level,
      score,
      contribution: score !== null ? round2((score * def.weightPct) / 100) : null,
    };
  });

  // --- 4. EMPATÍA Y CRISIS ---
  const rec = judge?.reconocimientoAfectados;
  const victimLevel = toFinite(rec?.nivel);
  const victimScore =
    toFinite(rec?.score) ?? (victimLevel !== null ? round1(((victimLevel - 1) / 4) * 100) : null);
  const expressionFromParts =
    expressionComponents.every((c) => c.contribution !== null)
      ? round1(expressionComponents.reduce((acc, c) => acc + (c.contribution ?? 0), 0))
      : null;
  const expressionForEmpathy = scoreMap.expression ?? expressionFromParts;

  const empathyComponents: ScoreComponentRow[] = [
    {
      label: 'Reconocimiento verbal de afectados',
      weightPct: 60,
      rawScore: victimScore,
      contribution: victimScore !== null ? round2(victimScore * 0.60) : null,
      detail:
        victimLevel !== null
          ? `Nivel ${victimLevel} de 5 (${rec?.criterio || 'Evaluación verbal de empatía'}).`
          : rec?.criterio || 'Evaluación verbal del reconocimiento a personas o stakeholders afectados.',
    },
    {
      label: 'Compostura / Expresión no verbal',
      weightPct: 40,
      rawScore: expressionForEmpathy !== null ? round1(expressionForEmpathy) : null,
      contribution: expressionForEmpathy !== null ? round2(expressionForEmpathy * 0.40) : null,
      detail: 'Aporta el 40% desde el desempeño de Expresión No Verbal de esta misma sesión.',
    },
  ];

  return {
    rubricVersionLabel: report.rubricConfig?.versionLabel || 'Publicada',
    hasExactWeights,
    overallScore: report.overallScore,
    computedGlobalScore,
    globalAreas,
    expression: {
      score: scoreMap.expression ?? expressionFromParts ?? 0,
      weightPct: weights.expression,
      mode: isPersonal ? 'personal_baseline' : 'standard',
      components: expressionComponents,
      postureZones,
      excludedNotice: baseline?.excludedNotice || null,
    },
    voice: {
      score: scoreMap.voice ?? 0,
      weightPct: weights.voice,
      components: voiceComponents,
    },
    coherence: {
      score: scoreMap.coherence ?? 0,
      weightPct: weights.coherence,
      rawJudgeScore,
      redLineInfraction,
      redLineCap,
      redLineEvidence: judge?.evidenciaLineaRoja || null,
      dimensions: coherenceDimensions,
    },
    empathy: {
      score: scoreMap.empathy ?? 0,
      weightPct: weights.empathy,
      components: empathyComponents,
    },
  };
}
