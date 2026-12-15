import test from 'node:test';
import assert from 'node:assert/strict';
import { buildRubricScoreBreakdown } from '../src/services/scoreBreakdownModel.ts';

test('reproduces exact weighted global and area breakdown for a calibrated session with excluded hands and red line cap', () => {
  const breakdown = buildRubricScoreBreakdown({
    sessionId: 'd2c28556-1ecb-4ad3-9d6d-2e2d42e0a57b',
    overallScore: 42,
    rubricConfig: {
      rubricVersionId: 'rv-1',
      versionLabel: 'v2.1',
      areaWeights: { expression: 30, voice: 20, coherence: 35, empathy: 15 },
      thresholds: {
        'voice.wpm': { optimalLow: 120, optimalHigh: 150 },
        'voice.prolonged_pause': { optimalMax: 1 },
        'voice.hesitation_pause': { optimalMax: 2 },
        'content.red_line_cap': { cap: 20 },
      },
    },
    areaScores: [
      { area: 'expression', value: 67, weight: 30 },
      { area: 'voice', value: 90, weight: 20 },
      { area: 'coherence', value: 0, weight: 35 },
      { area: 'empathy', value: 27, weight: 15 },
    ],
    metrics: {
      vision: {
        eyeContactPct: 89.52,
        handsVisiblePct: 0,
        handsActivePct: 0,
        bodyBaseline: {
          mode: 'personal_baseline',
          status: 'ready',
          visibleZones: ['head', 'shoulders', 'torso'],
          excludedZones: ['hands'],
          personalizedPostureScore: 52.8,
          zoneScores: { head: 58.6, shoulders: 65.5, torso: 40.1, stability: 31.0 },
          observations: ['Se observó ligera deriva en torso.'],
          excludedNotice: 'Manos y gestos excluidos sin penalización.',
        },
      },
      audio: {
        wpmGlobal: 149.6,
        scoreWpm: 82.5,
        scoreFluidez: 90,
        scoreDiccion: 100,
        densidadMuletillasPct: 0,
        pausasVacilacion: 0,
        pausasProlongadas: 2,
      },
      judge: {
        puntajeGlobal100: 0,
        infraccionLineaRoja: true,
        evidenciaLineaRoja: 'Prometió cifras no autorizadas.',
        reconocimientoAfectados: { nivel: 1, score: 0, criterio: 'No reconoce afectados.' },
        dimensiones: {
          pertinenciaRespuesta: { nivel: 1, score: 0 },
          alineacionMensajeClave: { nivel: 1, score: 0 },
          tecnicasControl: { nivel: 1, score: 0 },
          consistenciaInstitucional: { nivel: 1, score: 0 },
          asertividadHostilidad: { nivel: 1, score: 0 },
          capacidadSintesis: { nivel: 1, score: 0 },
          claridadMensaje: { nivel: 1, score: 0 },
        },
      },
    },
  });

  assert.equal(breakdown.hasExactWeights, true);
  assert.equal(breakdown.rubricVersionLabel, 'v2.1');
  assert.equal(breakdown.overallScore, 42);
  assert.equal(Math.round(breakdown.computedGlobalScore), 42);

  // Expression: personal baseline + excluded hands -> neutral 50
  assert.equal(breakdown.expression.mode, 'personal_baseline');
  assert.equal(breakdown.expression.weightPct, 30);
  assert.equal(breakdown.expression.components[2].rawScore, 50);
  assert.equal(breakdown.expression.components[2].contribution, 12.5);
  assert.equal(breakdown.expression.postureZones.length, 4);
  assert.equal(breakdown.expression.postureZones[0].effectiveWeightPct, 35);

  // Voice: 40% WPM + 35% Fluidez + 25% Diccion = 33.0 + 31.5 + 25.0 = 89.5 -> 90%
  assert.equal(breakdown.voice.weightPct, 20);
  assert.equal(breakdown.voice.components[0].contribution, 33);
  assert.equal(breakdown.voice.components[1].contribution, 31.5);
  assert.equal(breakdown.voice.components[2].contribution, 25);

  // Coherence: red line cap surfaced
  assert.equal(breakdown.coherence.redLineInfraction, true);
  assert.equal(breakdown.coherence.redLineCap, 20);
  assert.equal(breakdown.coherence.dimensions.length, 7);

  // Empathy: 60% victim (0) + 40% expression (67) = 26.8
  assert.equal(breakdown.empathy.components[0].contribution, 0);
  assert.equal(breakdown.empathy.components[1].rawScore, 67);
  assert.equal(breakdown.empathy.components[1].contribution, 26.8);
});

test('computes standard mode breakdown with visible and active hands and sway penalty', () => {
  const breakdown = buildRubricScoreBreakdown({
    sessionId: 'std-session',
    overallScore: 76,
    areaScores: [
      { area: 'expression', value: 78, weight: 25 },
      { area: 'voice', value: 80, weight: 25 },
      { area: 'coherence', value: 75, weight: 35 },
      { area: 'empathy', value: 72, weight: 15 },
    ],
    metrics: {
      vision: {
        eyeContactPct: 85,
        shoulderStabilityScore: 90,
        bodySwayStd: 0.01,
        handsVisiblePct: 60,
        handsActivePct: 40,
      },
      audio: {
        wpmGlobal: 135,
        scoreFluidez: 85,
        scoreDiccion: 92,
      },
    },
  });

  assert.equal(breakdown.hasExactWeights, true);
  assert.equal(breakdown.expression.mode, 'standard');
  assert.equal(breakdown.expression.postureZones.length, 0);
  // 90 - (0.01 * 800 = 8) = 82
  assert.equal(breakdown.expression.components[1].rawScore, 82);
  // 0.5*60 + 0.5*40 = 50
  assert.equal(breakdown.expression.components[2].rawScore, 50);
  // Fallback WPM formula when scoreWpm is absent: 100 - |135 - 135| * 1.2 = 100
  assert.equal(breakdown.voice.components[0].rawScore, 100);
});

test('handles historical or partial reports gracefully with standard fallback weights and no NaN', () => {
  const breakdown = buildRubricScoreBreakdown({
    sessionId: 'legacy-session',
    overallScore: 60,
    areaScores: [{ area: 'voice', value: 70 }],
    metrics: {},
  });

  assert.equal(breakdown.hasExactWeights, false);
  assert.deepEqual(
    breakdown.globalAreas.map((a) => a.weightPct),
    [25, 25, 35, 15],
  );
  assert.equal(breakdown.expression.components[0].rawScore, null);
  assert.equal(breakdown.voice.components[0].rawScore, null);
  assert.equal(breakdown.coherence.dimensions[0].score, null);
  assert.equal(Number.isNaN(breakdown.computedGlobalScore), false);
});
