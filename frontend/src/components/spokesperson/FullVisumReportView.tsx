'use client';

import React, { useState, useEffect } from 'react';
import { VoceroScreen } from './HomePracticeView';
import { sessionService } from '../../services/sessionService';
import { describeRecordingAvailability } from '../../services/retentionPolicyRules';
import {
  BASELINE_SCORE_ZONE_LABELS,
  describeReportBaselineMode,
} from '../../services/bodyBaselineModel';
import {
  buildRubricScoreBreakdown,
  type ScoreComponentRow,
} from '../../services/scoreBreakdownModel';
import { FullVisumReport } from '../../types/api';
import { DownloadReportButton } from '../common/DownloadReportButton';
import { RecordingVideoPlayer } from './RecordingVideoPlayer';
import { SpokespersonLoadingView } from './SpokespersonLoadingView';

interface FullVisumReportViewProps {
  onNavigate: (screen: VoceroScreen, extra?: string) => void;
  sessionId?: string;
  exportReport?: FullVisumReport;
  returnScreen?: 'u6' | 'u7';
}

function ReportText({ text, forPdf }: { text: string; forPdf: boolean }) {
  if (!forPdf) return <>{text}</>;
  const parts: string[] = [];
  let remaining = text;
  while (remaining.length > 600) {
    const at = remaining.lastIndexOf(' ', 600);
    const end = at > 0 ? at + 1 : 600;
    parts.push(remaining.slice(0, end));
    remaining = remaining.slice(end);
  }
  if (remaining) parts.push(remaining);
  return <>{parts.map((part, index) => <span key={index} className="report-export-text-block">{part}</span>)}</>;
}

export const FullVisumReportView: React.FC<FullVisumReportViewProps> = ({
  onNavigate,
  sessionId = 'session-e2e-final-002',
  exportReport,
  returnScreen = 'u6',
}) => {
  const [report, setReport] = useState<FullVisumReport | null>(exportReport ?? null);
  const [loading, setLoading] = useState(!exportReport);
  const [retryNonce, setRetryNonce] = useState(0);
  const [showVideoModal, setShowVideoModal] = useState(false);
  const [videoUrl, setVideoUrl] = useState<string>('');
  const [videoLoading, setVideoLoading] = useState(false);
  const [videoError, setVideoError] = useState<string>('');
  const [activeTab, setActiveTab] = useState<'visum' | 'rubric' | 'metrics' | 'judge' | 'transcript'>('visum');

  useEffect(() => {
    if (exportReport) return;
    let active = true;
    async function loadReport() {
      try {
        const data = await sessionService.getFullVisumReport(sessionId);
        if (active) setReport(data);
      } catch (e) {
        console.warn('Error cargando informe completo Visum:', e);
      } finally {
        if (active) setLoading(false);
      }
    }
    void loadReport();
    return () => { active = false; };
  }, [sessionId, retryNonce, exportReport]);

  const activeSessionId = report?.sessionId || sessionId;
  const returnLabel = returnScreen === 'u7' ? 'Volver a mi progreso' : 'Volver a la vista previa';
  const returnToPreviousView = () => onNavigate(returnScreen, returnScreen === 'u6' ? activeSessionId : undefined);
  const audio = report?.metrics?.audio;
  const expectedDuration =
    report?.durationSeconds ||
    audio?.duracionSegundos ||
    report?.metricsSummary?.durationSeconds;
  const recordingState = describeRecordingAvailability(report);

  const handleOpenVideo = async () => {
    if (!recordingState.available) return;
    setShowVideoModal(true);
    if (videoUrl) return;
    setVideoLoading(true);
    setVideoError('');
    try {
      let url = report?.recordingUrl || '';
      if (!url) {
        url = await sessionService.getPlaybackUrl(activeSessionId);
      }
      if (url) {
        setVideoUrl(url);
      } else {
        setVideoError('La grabación no está disponible. Es posible que el almacenamiento no esté configurado o que la grabación no se haya completado.');
      }
    } catch (err) {
      setVideoError(err instanceof Error && err.message ? err.message : 'Error al obtener la URL de reproducción. Intente nuevamente.');
    } finally {
      setVideoLoading(false);
    }
  };

  const handleRetryVideo = async () => {
    setVideoLoading(true);
    setVideoError('');
    try {
      const url = await sessionService.getPlaybackUrl(activeSessionId);
      if (url) {
        setVideoUrl(url);
      } else {
        setVideoError('La grabación no está disponible.');
      }
    } catch (err) {
      setVideoError(err instanceof Error && err.message ? err.message : 'Error al obtener la URL de reproducción.');
    } finally {
      setVideoLoading(false);
    }
  };

  const globalScore = report?.overallScore ?? 75;

  const getScoreColor = (sc: number) => {
    if (sc >= 75) return '#10b981'; // Verde sobresaliente
    if (sc >= 50) return '#f59e0b'; // Amarillo aceptable
    return '#ef4444'; // Rojo crítico
  };

  const getScoreBadgeText = (sc: number) => {
    if (sc >= 75) return 'Sobresaliente';
    if (sc >= 50) return 'Aceptable';
    return 'Crítico';
  };

  // Datos de Visum
  const visum = report?.visumExecutive || report?.narrative?.visum;
  const sintesis = visum?.sintesisEjecutiva;
  const formulaRec = visum?.formulaRecomendada || 'No disponible para esta sesión.';
  const hallazgos = visum?.hallazgosTransversales || 'No disponible para esta sesión.';
  const crossSignal = report?.narrative?.crossSignal;

  // Métricas técnicas
  const vision = report?.metrics?.vision;
  const baselineInfo = describeReportBaselineMode(vision?.bodyBaseline ?? null);
  const judge = report?.metrics?.judge;
  const dims = judge?.dimensiones || {};
  const rubricBreakdown = report ? buildRubricScoreBreakdown(report) : null;

  const renderBreakdownRows = (rows: ScoreComponentRow[]) => (
    <div style={{ overflowX: 'auto' }}>
      <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '12.5px' }}>
        <thead>
          <tr style={{ borderBottom: '1px solid var(--line)', color: 'var(--muted)', fontSize: '11px', textTransform: 'uppercase' }}>
            <th style={{ textAlign: 'left', padding: '7px 8px 7px 0', fontWeight: 700 }}>Componente</th>
            <th style={{ textAlign: 'right', padding: '7px 8px', fontWeight: 700, whiteSpace: 'nowrap' }}>Peso</th>
            <th style={{ textAlign: 'right', padding: '7px 8px', fontWeight: 700, whiteSpace: 'nowrap' }}>Puntaje</th>
            <th style={{ textAlign: 'right', padding: '7px 0 7px 8px', fontWeight: 700, whiteSpace: 'nowrap' }}>Aporte</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row, idx) => (
            <tr key={idx} style={{ borderBottom: '1px solid var(--line)' }}>
              <td style={{ padding: '9px 8px 9px 0', verticalAlign: 'top' }}>
                <div style={{ fontWeight: 600, color: 'var(--ink)' }}>{row.label}</div>
                <div style={{ fontSize: '11.5px', color: 'var(--muted)', marginTop: '2px', lineHeight: 1.4 }}>{row.detail}</div>
              </td>
              <td style={{ textAlign: 'right', padding: '9px 8px', color: 'var(--muted)', fontWeight: 600, whiteSpace: 'nowrap', verticalAlign: 'top' }}>
                {row.weightPct}%
              </td>
              <td
                style={{
                  textAlign: 'right',
                  padding: '9px 8px',
                  fontWeight: 700,
                  color: row.rawScore !== null ? getScoreColor(row.rawScore) : 'var(--muted)',
                  whiteSpace: 'nowrap',
                  verticalAlign: 'top',
                }}
              >
                {row.rawScore !== null ? `${row.rawScore}%` : '—'}
              </td>
              <td style={{ textAlign: 'right', padding: '9px 0 9px 8px', fontWeight: 700, color: 'var(--ink)', whiteSpace: 'nowrap', verticalAlign: 'top' }}>
                {row.contribution !== null ? `${row.contribution.toFixed(1)} pts` : '—'}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );

  const dimensionLabels: Record<string, string> = {
    pertinenciaRespuesta: 'Pertinencia de la respuesta',
    alineacionMensajeClave: 'Alineación a mensajes clave',
    tecnicasControl: 'Técnicas de control (Bridging)',
    consistenciaInstitucional: 'Consistencia institucional',
    asertividadHostilidad: 'Asertividad y control de hostilidad',
    capacidadSintesis: 'Capacidad de síntesis',
    claridadMensaje: 'Claridad y precisión del mensaje'
  };

  const triggerReasonLabels: Record<string, string> = {
    evasion_nucleo: 'Evasión del núcleo',
    respuesta_vaga_incompleta: 'Respuesta vaga o incompleta',
    contradiccion_interna: 'Contradicción detectada',
    flanco_linea_roja: 'Flanco cercano a línea roja',
    infraccion_linea_roja: 'Línea roja vulnerada',
    omision_impacto_o_accion: 'Omisión de afectados o acciones'
  };

  const pertinenceMeta: Record<string, { label: string; color: string }> = {
    responde: { label: 'Responde directo', color: '#10b981' },
    delimita: { label: 'Delimita con criterio', color: '#3b82f6' },
    incompleta: { label: 'Respuesta parcial', color: '#f59e0b' },
    evade: { label: 'Evade la pregunta', color: '#ef4444' }
  };

  const impactMeta: Record<string, { label: string; color: string; bg: string }> = {
    positivo: { label: 'Impacto positivo', color: '#10b981', bg: 'rgba(16, 185, 129, 0.14)' },
    neutro: { label: 'Impacto neutro', color: '#f59e0b', bg: 'rgba(245, 158, 11, 0.14)' },
    riesgo: { label: 'Impacto en riesgo', color: '#ef4444', bg: 'rgba(239, 68, 68, 0.14)' }
  };

  if (loading) {
    return <div className="canvas-content">
      <SpokespersonLoadingView title="Cargando informe completo…" description="Obteniendo el análisis detallado de tu sesión." />
    </div>;
  }

  if (!report) {
    return <div className="canvas-content">
      <div className="card" role="alert">
        <h3>No se pudo cargar el informe completo</h3>
        <p>El informe de esta sesión aún no está disponible o hubo un problema al consultarlo.</p>
        <button type="button" className="btn pri" onClick={() => {
          setLoading(true);
          setRetryNonce(current => current + 1);
        }}>Reintentar</button>
        <button type="button" className="btn ghost" onClick={returnToPreviousView}>{returnLabel}</button>
      </div>
    </div>;
  }

  return (
    <div className={`canvas-content${exportReport ? ' report-export' : ''}`} style={{ maxWidth: '1040px', margin: '0 auto', paddingBottom: '60px' }}>
      {/* Botón superior de retorno */}
      <div className="report-export-controls" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '16px', flexWrap: 'wrap', gap: '12px' }}>
        <button
          type="button"
          className="btn"
          onClick={returnToPreviousView}
          style={{ display: 'flex', alignItems: 'center', gap: '6px', fontSize: '13px' }}
        >
          <span>←</span> {returnLabel}
        </button>
        <div style={{ display: 'flex', gap: '8px' }}>
          <DownloadReportButton sessionId={activeSessionId} />
          <button
            type="button"
            className="btn"
            style={{ fontSize: '13px' }}
            onClick={handleOpenVideo}
          >
            ▷ Ver mi grabación
          </button>
        </div>
      </div>

      {/* Cabecera Principal / Banner del Reporte */}
      <div
        className="card"
        data-pdf-section="Resumen"
        style={{
          background: 'linear-gradient(135deg, rgba(30, 41, 59, 0.95) 0%, rgba(15, 23, 42, 0.98) 100%)',
          border: '1px solid rgba(219, 100, 39, 0.25)',
          borderRadius: '14px',
          padding: '24px',
          marginBottom: '20px',
          boxShadow: '0 10px 30px rgba(0, 0, 0, 0.25)'
        }}
      >
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', flexWrap: 'wrap', gap: '20px' }}>
          <div>
            {exportReport && <div className="report-export-brand">{/* The PDF renderer needs the original image element. */}
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img src="/VoxReady_logo.png" alt="VoxReady" />
            </div>}
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px', marginBottom: '6px' }}>
              <span
                style={{
                  fontSize: '11px',
                  fontWeight: 800,
                  textTransform: 'uppercase',
                  letterSpacing: '1px',
                  padding: '3px 9px',
                  borderRadius: '6px',
                  background: 'rgba(219, 100, 39, 0.2)',
                  color: '#db6427',
                  border: '1px solid rgba(219, 100, 39, 0.35)'
                }}
              >
                VISUM Media Training & AI
              </span>
              <span style={{ fontSize: '12px', color: '#94a3b8' }}>
                · {report?.scenarioTitle || 'Simulación de Vocería en Crisis'}
              </span>
            </div>
            <h1 style={{ fontSize: '24px', fontWeight: 800, color: '#f8fafc', margin: '0 0 6px 0', letterSpacing: '-0.5px' }}>
              Informe Ejecutivo y Pedagógico de Vocería
            </h1>
            <p style={{ fontSize: '13px', color: '#94a3b8', margin: 0 }}>
              Sesión: <code style={{ color: '#db6427', fontWeight: 600 }}>{activeSessionId}</code> · Generado:{' '}
              {report?.generatedAt
                ? new Date(report.generatedAt).toLocaleString('es-CL', {
                    day: 'numeric',
                    month: 'short',
                    year: 'numeric',
                    hour: '2-digit',
                    minute: '2-digit',
                    hour12: false
                  })
                : 'Recientemente'}
            </p>
          </div>

          {/* Puntaje Global destacado */}
          <div
            style={{
              display: 'flex',
              alignItems: 'center',
              gap: '16px',
              background: 'rgba(255, 255, 255, 0.04)',
              padding: '12px 18px',
              borderRadius: '12px',
              border: '1px solid rgba(255, 255, 255, 0.08)'
            }}
          >
            <div style={{ textAlign: 'center' }}>
              <div
                style={{
                  fontSize: '40px',
                  fontWeight: 900,
                  color: getScoreColor(globalScore),
                  lineHeight: 1
                }}
              >
                {globalScore}
              </div>
              <div style={{ fontSize: '11px', color: '#94a3b8', fontWeight: 700, marginTop: '2px' }}>
                / 100 PUNTOS
              </div>
            </div>
            <div>
              <div
                style={{
                  fontSize: '11px',
                  fontWeight: 800,
                  textTransform: 'uppercase',
                  letterSpacing: '0.6px',
                  padding: '4px 10px',
                  borderRadius: '6px',
                  background: `${getScoreColor(globalScore)}20`,
                  color: getScoreColor(globalScore),
                  border: `1px solid ${getScoreColor(globalScore)}40`
                }}
              >
                {getScoreBadgeText(globalScore)}
              </div>
              <div style={{ fontSize: '11px', color: '#94a3b8', marginTop: '4px' }}>
                Rúbrica Multimodal
              </div>
            </div>
          </div>
        </div>

        {/* Desglose rápido de las 4 notas en la cabecera */}
        {report?.areaScores && report.areaScores.length > 0 && (
          <div
            style={{
              display: 'grid',
              gridTemplateColumns: 'repeat(auto-fit, minmax(160px, 1fr))',
              gap: '10px',
              marginTop: '20px',
              paddingTop: '16px',
              borderTop: '1px solid rgba(255, 255, 255, 0.08)'
            }}
          >
            {report.areaScores.map((as, idx) => (
              <div
                key={idx}
                style={{
                  background: 'rgba(255, 255, 255, 0.03)',
                  padding: '8px 12px',
                  borderRadius: '8px',
                  border: '1px solid rgba(255, 255, 255, 0.05)'
                }}
              >
                <div style={{ fontSize: '11px', color: '#94a3b8', textTransform: 'capitalize', marginBottom: '2px' }}>
                  {as.area === 'expression' && '👁️ Expresión No Verbal'}
                  {as.area === 'voice' && '🎙️ Tono y Prosodia'}
                  {as.area === 'coherence' && '📄 Coherencia / Mensajes'}
                  {as.area === 'empathy' && '🤝 Empatía y Crisis'}
                  {!['expression', 'voice', 'coherence', 'empathy'].includes(as.area) && as.area}
                </div>
                <div style={{ display: 'flex', alignItems: 'baseline', justifyContent: 'space-between', gap: '8px' }}>
                  <div style={{ fontSize: '16px', fontWeight: 800, color: getScoreColor(as.value) }}>
                    {as.value}%
                  </div>
                  {as.weight != null && (
                    <span style={{ fontSize: '10.5px', color: '#94a3b8', fontWeight: 600 }}>
                      Peso {as.weight}%
                    </span>
                  )}
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Tabs de navegación de contenido */}
      <div
        className="report-export-controls"
        style={{
          display: 'flex',
          gap: '8px',
          marginBottom: '18px',
          borderBottom: '1px solid var(--line)',
          paddingBottom: '8px',
          flexWrap: 'wrap'
        }}
      >
        <button
          type="button"
          onClick={() => setActiveTab('visum')}
          style={{
            background: activeTab === 'visum' ? 'var(--accent2)' : 'transparent',
            color: activeTab === 'visum' ? '#fff' : 'var(--muted)',
            border: 'none',
            borderRadius: '8px',
            padding: '8px 16px',
            fontWeight: 700,
            fontSize: '13px',
            cursor: 'pointer',
            transition: 'all 0.2s'
          }}
        >
          🎓 Síntesis y Correcciones VISUM
        </button>
        <button
          type="button"
          onClick={() => setActiveTab('rubric')}
          style={{
            background: activeTab === 'rubric' ? 'var(--accent2)' : 'transparent',
            color: activeTab === 'rubric' ? '#fff' : 'var(--muted)',
            border: 'none',
            borderRadius: '8px',
            padding: '8px 16px',
            fontWeight: 700,
            fontSize: '13px',
            cursor: 'pointer',
            transition: 'all 0.2s'
          }}
        >
          🧮 Desglose de la Rúbrica
        </button>
        <button
          type="button"
          onClick={() => setActiveTab('metrics')}
          style={{
            background: activeTab === 'metrics' ? 'var(--accent2)' : 'transparent',
            color: activeTab === 'metrics' ? '#fff' : 'var(--muted)',
            border: 'none',
            borderRadius: '8px',
            padding: '8px 16px',
            fontWeight: 700,
            fontSize: '13px',
            cursor: 'pointer',
            transition: 'all 0.2s'
          }}
        >
          📊 Métricas de Laboratorio (Visión & Audio)
        </button>
        <button
          type="button"
          onClick={() => setActiveTab('judge')}
          style={{
            background: activeTab === 'judge' ? 'var(--accent2)' : 'transparent',
            color: activeTab === 'judge' ? '#fff' : 'var(--muted)',
            border: 'none',
            borderRadius: '8px',
            padding: '8px 16px',
            fontWeight: 700,
            fontSize: '13px',
            cursor: 'pointer',
            transition: 'all 0.2s'
          }}
        >
          ⚖️ Criterios del Juez de Crisis
        </button>
        <button
          type="button"
          onClick={() => setActiveTab('transcript')}
          style={{
            background: activeTab === 'transcript' ? 'var(--accent2)' : 'transparent',
            color: activeTab === 'transcript' ? '#fff' : 'var(--muted)',
            border: 'none',
            borderRadius: '8px',
            padding: '8px 16px',
            fontWeight: 700,
            fontSize: '13px',
            cursor: 'pointer',
            transition: 'all 0.2s'
          }}
        >
          💬 Impacto por Respuesta y Transcripción
        </button>
      </div>

      {/* =========================================================================
          TAB 1: SÍNTESIS Y CORRECCIONES VISUM
          ========================================================================= */}
      {(exportReport || activeTab === 'visum') && (
        <div data-pdf-section="Síntesis y recomendaciones" style={{ display: 'flex', flexDirection: 'column', gap: '18px' }}>
          {exportReport && <h2 className="report-export-section-title">Síntesis y recomendaciones</h2>}
          {/* Banner de Señal Cruzada / Incongruencia (si existe) */}
          {crossSignal && (
            <div
              style={{
                background: 'linear-gradient(135deg, rgba(239, 68, 68, 0.12) 0%, rgba(220, 38, 38, 0.06) 100%)',
                border: '1px solid rgba(239, 68, 68, 0.35)',
                borderLeft: '5px solid #ef4444',
                borderRadius: '10px',
                padding: '16px 20px',
                color: 'var(--ink)'
              }}
            >
              <div style={{ display: 'flex', alignItems: 'center', gap: '8px', marginBottom: '6px' }}>
                <span style={{ fontSize: '18px' }}>⚠️</span>
                <span style={{ fontSize: '12px', fontWeight: 800, textTransform: 'uppercase', color: '#ef4444', letterSpacing: '0.6px' }}>
                  Observación pedagógica de señal cruzada
                </span>
              </div>
              <p style={{ fontSize: '13.5px', lineHeight: 1.6, margin: 0 }}>
                {crossSignal}
              </p>
            </div>
          )}

          {/* Diagnóstico General */}
          {sintesis?.diagnosticoGeneral && (
            <div className="card" style={{ padding: '20px' }}>
              <div style={{ fontSize: '12px', fontWeight: 800, textTransform: 'uppercase', color: 'var(--accent2)', marginBottom: '8px', letterSpacing: '0.5px' }}>
                📋 Diagnóstico General del Desempeño
              </div>
              <p style={{ fontSize: '14.5px', lineHeight: 1.65, color: 'var(--ink)', margin: 0, fontStyle: 'italic' }}>
                “{sintesis.diagnosticoGeneral}”
              </p>
            </div>
          )}

          {/* Tarjetas de Fortaleza Principal vs Foco de Desarrollo */}
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(320px, 1fr))', gap: '16px' }}>
            <div
              className="card"
              style={{
                padding: '20px',
                borderTop: '4px solid #10b981',
                background: 'var(--panel)'
              }}
            >
              <div style={{ display: 'flex', alignItems: 'center', gap: '8px', marginBottom: '8px' }}>
                <span style={{ fontSize: '18px' }}>🛡️</span>
                <span style={{ fontSize: '12px', fontWeight: 800, textTransform: 'uppercase', color: '#10b981' }}>
                  Fortaleza Principal (Piso Sólido)
                </span>
              </div>
              <p style={{ fontSize: '13.5px', lineHeight: 1.6, color: 'var(--ink)', margin: 0 }}>
                {sintesis?.fortalezaPrincipal || 'No disponible para esta sesión.'}
              </p>
            </div>

            <div
              className="card"
              style={{
                padding: '20px',
                borderTop: '4px solid #f59e0b',
                background: 'var(--panel)'
              }}
            >
              <div style={{ display: 'flex', alignItems: 'center', gap: '8px', marginBottom: '8px' }}>
                <span style={{ fontSize: '18px' }}>🎯</span>
                <span style={{ fontSize: '12px', fontWeight: 800, textTransform: 'uppercase', color: '#f59e0b' }}>
                  Foco de Desarrollo Estratégico
                </span>
              </div>
              <p style={{ fontSize: '13.5px', lineHeight: 1.6, color: 'var(--ink)', margin: 0 }}>
                {sintesis?.focoDesarrollo || 'No disponible para esta sesión.'}
              </p>
            </div>
          </div>

          {/* Fórmula Recomendada de Visum */}
          <div
            style={{
              background: 'linear-gradient(135deg, rgba(219, 100, 39, 0.15) 0%, rgba(219, 100, 39, 0.08) 100%)',
              border: '1px solid rgba(219, 100, 39, 0.3)',
              borderRadius: '12px',
              padding: '20px 24px'
            }}
          >
            <div style={{ fontSize: '11px', fontWeight: 800, textTransform: 'uppercase', color: '#db6427', letterSpacing: '0.8px', marginBottom: '6px' }}>
              💡 Fórmula Práctica Recomendada por VISUM Consulting
            </div>
            <div style={{ fontSize: '15px', fontWeight: 700, color: 'var(--ink)', lineHeight: 1.5, marginBottom: '6px' }}>
              {formulaRec}
            </div>
            <div style={{ fontSize: '12px', color: 'var(--muted)' }}>
              Aplica esta formulación verbal para estructurar tus declaraciones bajo contingencia.
            </div>
          </div>

          {/* Hallazgos Transversales y Continuidad */}
          <div className="card" style={{ padding: '20px' }}>
            <div style={{ fontSize: '12px', fontWeight: 800, textTransform: 'uppercase', color: 'var(--accent2)', marginBottom: '10px' }}>
              🔍 Hallazgos Transversales y Observación Pedagógica
            </div>
            <p style={{ fontSize: '13.5px', lineHeight: 1.6, color: 'var(--ink)', marginBottom: '14px' }}>
              {hallazgos}
            </p>

            {sintesis?.continuidadRecomendada && (
              <div
                style={{
                  background: 'var(--soft)',
                  padding: '12px 16px',
                  borderRadius: '8px',
                  borderLeft: '4px solid var(--accent2)',
                  fontSize: '13px',
                  color: 'var(--ink)'
                }}
              >
                <strong>Plan de Continuidad:</strong> {sintesis.continuidadRecomendada}
              </div>
            )}
          </div>

          {/* Listado de Fortalezas y Brechas de la narrativa */}
          {report?.narrative && (
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(320px, 1fr))', gap: '16px' }}>
              {report.narrative.strengths && report.narrative.strengths.length > 0 && (
                <div className="card" style={{ padding: '18px' }}>
                  <div style={{ fontSize: '12px', fontWeight: 700, color: '#10b981', marginBottom: '8px' }}>
                    ✅ Aspectos Destacados:
                  </div>
                  <ul style={{ margin: 0, paddingLeft: '18px', fontSize: '13px', color: 'var(--ink)', lineHeight: 1.6 }}>
                    {report.narrative.strengths.map((s, idx) => (
                      <li key={idx} style={{ marginBottom: '4px' }}>{s}</li>
                    ))}
                  </ul>
                </div>
              )}

              {report.narrative.improvements && report.narrative.improvements.length > 0 && (
                <div className="card" style={{ padding: '18px' }}>
                  <div style={{ fontSize: '12px', fontWeight: 700, color: '#f59e0b', marginBottom: '8px' }}>
                    📈 Oportunidades de Corrección:
                  </div>
                  <ul style={{ margin: 0, paddingLeft: '18px', fontSize: '13px', color: 'var(--ink)', lineHeight: 1.6 }}>
                    {report.narrative.improvements.map((imp, idx) => (
                      <li key={idx} style={{ marginBottom: '4px' }}>{imp}</li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
          )}
        </div>
      )}

      {/* =========================================================================
          TAB 2: DESGLOSE DE LA RÚBRICA (TRANSPARENCIA DE CÁLCULO)
          ========================================================================= */}
      {(exportReport || activeTab === 'rubric') && rubricBreakdown && (
        <div data-pdf-section="Desglose de la Rúbrica" style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
          {exportReport && <h2 className="report-export-section-title">Desglose de la Rúbrica</h2>}

          {/* 1. Fórmula del Puntaje Global */}
          <div className="card" style={{ padding: '20px' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', flexWrap: 'wrap', gap: '10px', marginBottom: '12px' }}>
              <div>
                <h3 style={{ fontSize: '15px', fontWeight: 700, color: 'var(--ink)', margin: '0 0 4px 0' }}>
                  Cálculo del Puntaje Global
                </h3>
                <p style={{ margin: 0, fontSize: '12px', color: 'var(--muted)' }}>
                  El puntaje total se obtiene ponderando las 4 áreas oficiales según la versión de rúbrica aplicada a esta sesión.
                </p>
              </div>
              <div style={{ display: 'flex', alignItems: 'center', gap: '6px', flexWrap: 'wrap' }}>
                <span
                  style={{
                    fontSize: '11px',
                    fontWeight: 700,
                    padding: '3px 9px',
                    borderRadius: '6px',
                    background: 'var(--soft)',
                    border: '1px solid var(--line)',
                    color: 'var(--ink)',
                  }}
                >
                  Rúbrica: {rubricBreakdown.rubricVersionLabel}
                </span>
                {!rubricBreakdown.hasExactWeights && (
                  <span
                    style={{
                      fontSize: '11px',
                      fontWeight: 600,
                      padding: '3px 8px',
                      borderRadius: '6px',
                      background: 'rgba(245, 158, 11, 0.12)',
                      border: '1px solid rgba(245, 158, 11, 0.3)',
                      color: '#d97706',
                    }}
                  >
                    Pesos de referencia estándar
                  </span>
                )}
              </div>
            </div>

            <div style={{ overflowX: 'auto' }}>
              <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '13px' }}>
                <thead>
                  <tr style={{ borderBottom: '1px solid var(--line)', color: 'var(--muted)', fontSize: '11px', textTransform: 'uppercase' }}>
                    <th style={{ textAlign: 'left', padding: '7px 8px 7px 0', fontWeight: 700 }}>Área de la rúbrica</th>
                    <th style={{ textAlign: 'right', padding: '7px 8px', fontWeight: 700 }}>Puntaje obtenido</th>
                    <th style={{ textAlign: 'right', padding: '7px 8px', fontWeight: 700 }}>Peso configurado</th>
                    <th style={{ textAlign: 'right', padding: '7px 0 7px 8px', fontWeight: 700 }}>Aporte al total</th>
                  </tr>
                </thead>
                <tbody>
                  {rubricBreakdown.globalAreas.map((area) => (
                    <tr key={area.areaKey} style={{ borderBottom: '1px solid var(--line)' }}>
                      <td style={{ padding: '9px 8px 9px 0', fontWeight: 600, color: 'var(--ink)' }}>
                        {area.icon} {area.label}
                      </td>
                      <td style={{ textAlign: 'right', padding: '9px 8px', fontWeight: 700, color: getScoreColor(area.score) }}>
                        {area.score}%
                      </td>
                      <td style={{ textAlign: 'right', padding: '9px 8px', color: 'var(--muted)', fontWeight: 600 }}>
                        {area.weightPct}%
                      </td>
                      <td style={{ textAlign: 'right', padding: '9px 0 9px 8px', fontWeight: 700, color: 'var(--ink)' }}>
                        {area.contribution.toFixed(2)} pts
                      </td>
                    </tr>
                  ))}
                  <tr style={{ background: 'var(--soft)' }}>
                    <td colSpan={3} style={{ padding: '10px 8px', fontWeight: 800, color: 'var(--ink)' }}>
                      Puntaje Global Final
                    </td>
                    <td style={{ textAlign: 'right', padding: '10px 8px', fontWeight: 900, fontSize: '15px', color: getScoreColor(rubricBreakdown.overallScore) }}>
                      {rubricBreakdown.overallScore} / 100 pts
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
            <div style={{ fontSize: '11px', color: 'var(--muted)', marginTop: '8px' }}>
              Nota: los puntajes por área se presentan redondeados para facilitar la lectura; diferencias de hasta ±1 punto respecto a la suma visible provienen del redondeo de decimales internos.
            </div>
          </div>

          {/* 2. Expresión No Verbal */}
          <div className="card" style={{ padding: '20px' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '8px', marginBottom: '12px' }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
                <span style={{ fontSize: '17px' }}>👁️</span>
                <h3 style={{ fontSize: '14.5px', fontWeight: 700, color: 'var(--ink)', margin: 0 }}>
                  Expresión No Verbal
                </h3>
                <span
                  style={{
                    fontSize: '11px',
                    fontWeight: 700,
                    padding: '2px 8px',
                    borderRadius: '6px',
                    background: rubricBreakdown.expression.mode === 'personal_baseline' ? 'rgba(56, 189, 248, 0.14)' : 'var(--soft)',
                    color: rubricBreakdown.expression.mode === 'personal_baseline' ? '#0284c7' : 'var(--muted)',
                    border: '1px solid var(--line)',
                  }}
                >
                  {rubricBreakdown.expression.mode === 'personal_baseline' ? 'Con referencia corporal personal' : 'Modo estándar'}
                </span>
              </div>
              <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
                <span style={{ fontSize: '11.5px', color: 'var(--muted)', fontWeight: 600 }}>
                  Peso en global: {rubricBreakdown.expression.weightPct}%
                </span>
                <span style={{ fontSize: '16px', fontWeight: 800, color: getScoreColor(rubricBreakdown.expression.score) }}>
                  {rubricBreakdown.expression.score}%
                </span>
              </div>
            </div>

            {renderBreakdownRows(rubricBreakdown.expression.components)}

            {rubricBreakdown.expression.postureZones.length > 0 && (
              <div style={{ marginTop: '12px', padding: '12px', borderRadius: '8px', background: 'var(--soft)', border: '1px solid var(--line)' }}>
                <div style={{ fontSize: '11.5px', fontWeight: 700, color: 'var(--ink)', marginBottom: '8px' }}>
                  Subzonas que componen tu postura personal (pesos efectivos tras calibración):
                </div>
                <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(145px, 1fr))', gap: '8px' }}>
                  {rubricBreakdown.expression.postureZones.map((zone) => (
                    <div key={zone.zoneKey} style={{ background: 'var(--panel)', padding: '8px 10px', borderRadius: '6px', border: '1px solid var(--line)' }}>
                      <div style={{ fontSize: '11px', color: 'var(--muted)' }}>{zone.label}</div>
                      <div style={{ display: 'flex', alignItems: 'baseline', justifyContent: 'space-between', marginTop: '3px' }}>
                        <span style={{ fontSize: '15px', fontWeight: 800, color: getScoreColor(zone.score) }}>{zone.score}%</span>
                        <span style={{ fontSize: '10.5px', color: 'var(--muted)', fontWeight: 600 }}>Peso {zone.effectiveWeightPct}%</span>
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {rubricBreakdown.expression.excludedNotice && (
              <div style={{ marginTop: '10px', fontSize: '12px', color: 'var(--muted)', background: 'var(--soft)', padding: '8px 10px', borderRadius: '6px', border: '1px solid var(--line)' }}>
                ℹ️ {rubricBreakdown.expression.excludedNotice}
              </div>
            )}
          </div>

          {/* 3. Tono y Prosodia */}
          <div className="card" style={{ padding: '20px' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '8px', marginBottom: '12px' }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                <span style={{ fontSize: '17px' }}>🎙️</span>
                <h3 style={{ fontSize: '14.5px', fontWeight: 700, color: 'var(--ink)', margin: 0 }}>
                  Tono y Prosodia
                </h3>
              </div>
              <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
                <span style={{ fontSize: '11.5px', color: 'var(--muted)', fontWeight: 600 }}>
                  Peso en global: {rubricBreakdown.voice.weightPct}%
                </span>
                <span style={{ fontSize: '16px', fontWeight: 800, color: getScoreColor(rubricBreakdown.voice.score) }}>
                  {rubricBreakdown.voice.score}%
                </span>
              </div>
            </div>
            {renderBreakdownRows(rubricBreakdown.voice.components)}
          </div>

          {/* 4. Coherencia / Mensajes */}
          <div className="card" style={{ padding: '20px' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '8px', marginBottom: '12px' }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                <span style={{ fontSize: '17px' }}>📄</span>
                <h3 style={{ fontSize: '14.5px', fontWeight: 700, color: 'var(--ink)', margin: 0 }}>
                  Coherencia / Mensajes (7 Dimensiones del Juez)
                </h3>
              </div>
              <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
                <span style={{ fontSize: '11.5px', color: 'var(--muted)', fontWeight: 600 }}>
                  Peso en global: {rubricBreakdown.coherence.weightPct}%
                </span>
                <span style={{ fontSize: '16px', fontWeight: 800, color: getScoreColor(rubricBreakdown.coherence.score) }}>
                  {rubricBreakdown.coherence.score}%
                </span>
              </div>
            </div>

            {rubricBreakdown.coherence.redLineInfraction && (
              <div
                style={{
                  marginBottom: '12px',
                  padding: '10px 12px',
                  borderRadius: '8px',
                  background: 'rgba(239, 68, 68, 0.1)',
                  border: '1px solid rgba(239, 68, 68, 0.3)',
                  fontSize: '12px',
                  color: 'var(--ink)',
                  lineHeight: 1.45,
                }}
              >
                <strong style={{ color: '#ef4444' }}>Salvaguarda de línea roja activada:</strong>{' '}
                por regla de la rúbrica, una infracción de línea roja limita el puntaje máximo de esta área a{' '}
                <strong>{rubricBreakdown.coherence.redLineCap} pts</strong>.
                {rubricBreakdown.coherence.redLineEvidence && (
                  <div style={{ marginTop: '4px', color: 'var(--muted)' }}>
                    Evidencia: “{rubricBreakdown.coherence.redLineEvidence}”
                  </div>
                )}
              </div>
            )}

            <div style={{ overflowX: 'auto' }}>
              <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '12.5px' }}>
                <thead>
                  <tr style={{ borderBottom: '1px solid var(--line)', color: 'var(--muted)', fontSize: '11px', textTransform: 'uppercase' }}>
                    <th style={{ textAlign: 'left', padding: '7px 8px 7px 0', fontWeight: 700 }}>Dimensión evaluada</th>
                    <th style={{ textAlign: 'right', padding: '7px 8px', fontWeight: 700, whiteSpace: 'nowrap' }}>Peso</th>
                    <th style={{ textAlign: 'right', padding: '7px 8px', fontWeight: 700, whiteSpace: 'nowrap' }}>Nivel (1–5)</th>
                    <th style={{ textAlign: 'right', padding: '7px 8px', fontWeight: 700, whiteSpace: 'nowrap' }}>Nota</th>
                    <th style={{ textAlign: 'right', padding: '7px 0 7px 8px', fontWeight: 700, whiteSpace: 'nowrap' }}>Aporte</th>
                  </tr>
                </thead>
                <tbody>
                  {rubricBreakdown.coherence.dimensions.map((dim) => (
                    <tr key={dim.key} style={{ borderBottom: '1px solid var(--line)' }}>
                      <td style={{ padding: '8px 8px 8px 0', fontWeight: 600, color: 'var(--ink)' }}>{dim.label}</td>
                      <td style={{ textAlign: 'right', padding: '8px', color: 'var(--muted)', fontWeight: 600 }}>{dim.weightPct}%</td>
                      <td style={{ textAlign: 'right', padding: '8px', color: 'var(--ink)', fontWeight: 600 }}>
                        {dim.level !== null ? `${dim.level} / 5` : '—'}
                      </td>
                      <td
                        style={{
                          textAlign: 'right',
                          padding: '8px',
                          fontWeight: 700,
                          color: dim.score !== null ? getScoreColor(dim.score) : 'var(--muted)',
                        }}
                      >
                        {dim.score !== null ? `${dim.score}%` : '—'}
                      </td>
                      <td style={{ textAlign: 'right', padding: '8px 0 8px 8px', fontWeight: 700, color: 'var(--ink)' }}>
                        {dim.contribution !== null ? `${dim.contribution.toFixed(1)} pts` : '—'}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div style={{ fontSize: '11px', color: 'var(--muted)', marginTop: '8px' }}>
              Conversión lineal por nivel VISUM: Nivel 1 = 0% · Nivel 2 = 25% · Nivel 3 = 50% · Nivel 4 = 75% · Nivel 5 = 100%.
            </div>
          </div>

          {/* 5. Empatía y Crisis */}
          <div className="card" style={{ padding: '20px' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '8px', marginBottom: '12px' }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                <span style={{ fontSize: '17px' }}>🤝</span>
                <h3 style={{ fontSize: '14.5px', fontWeight: 700, color: 'var(--ink)', margin: 0 }}>
                  Empatía y Crisis
                </h3>
              </div>
              <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
                <span style={{ fontSize: '11.5px', color: 'var(--muted)', fontWeight: 600 }}>
                  Peso en global: {rubricBreakdown.empathy.weightPct}%
                </span>
                <span style={{ fontSize: '16px', fontWeight: 800, color: getScoreColor(rubricBreakdown.empathy.score) }}>
                  {rubricBreakdown.empathy.score}%
                </span>
              </div>
            </div>
            {renderBreakdownRows(rubricBreakdown.empathy.components)}
          </div>
        </div>
      )}

      {/* =========================================================================
          TAB 3: MÉTRICAS DE LABORATORIO (VISIÓN Y AUDIO)
          ========================================================================= */}
      {(exportReport || activeTab === 'metrics') && (
        <div data-pdf-section="Métricas de comunicación" style={{ display: 'flex', flexDirection: 'column', gap: '18px' }}>
          {exportReport && <h2 className="report-export-section-title">Métricas de comunicación</h2>}
          {/* Métricas de Visión MediaPipe */}
          <div className="card" style={{ padding: '20px' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px', marginBottom: '14px' }}>
              <span style={{ fontSize: '18px' }}>👁️</span>
              <h3 style={{ fontSize: '15px', fontWeight: 700, color: 'var(--ink)', margin: 0 }}>
                Análisis Biomecánico y No Verbal (MediaPipe Vision a 2 FPS)
              </h3>
            </div>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(170px, 1fr))', gap: '12px' }}>
              <div style={{ background: 'var(--soft)', padding: '12px', borderRadius: '8px', border: '1px solid var(--line)' }}>
                <div style={{ fontSize: '11px', color: 'var(--muted)', marginBottom: '4px' }}>Contacto Visual a Cámara</div>
                <div style={{ fontSize: '22px', fontWeight: 800, color: vision?.eyeContactPct != null ? getScoreColor(vision.eyeContactPct) : 'var(--muted)' }}>
                  {vision?.eyeContactPct != null ? `${vision.eyeContactPct}%` : '—'}
                </div>
                <div style={{ fontSize: '11px', color: 'var(--muted)', marginTop: '2px' }}>Mirada fija en lente</div>
              </div>

              <div style={{ background: 'var(--soft)', padding: '12px', borderRadius: '8px', border: '1px solid var(--line)' }}>
                <div style={{ fontSize: '11px', color: 'var(--muted)', marginBottom: '4px' }}>Estabilidad de Hombros</div>
                <div style={{ fontSize: '22px', fontWeight: 800, color: vision?.shoulderStabilityScore != null ? getScoreColor(vision.shoulderStabilityScore) : 'var(--muted)' }}>
                  {vision?.shoulderStabilityScore != null ? `${vision.shoulderStabilityScore}%` : '—'}
                </div>
                <div style={{ fontSize: '11px', color: 'var(--muted)', marginTop: '2px' }}>Alineación postural</div>
              </div>

              <div style={{ background: 'var(--soft)', padding: '12px', borderRadius: '8px', border: '1px solid var(--line)' }}>
                <div style={{ fontSize: '11px', color: 'var(--muted)', marginBottom: '4px' }}>Balanceo Lateral (Sway)</div>
                <div style={{ fontSize: '22px', fontWeight: 800, color: 'var(--ink)' }}>
                  {vision?.bodySwayStd != null ? vision.bodySwayStd.toFixed(4) : '—'}
                </div>
                <div style={{ fontSize: '11px', color: 'var(--muted)', marginTop: '2px' }}>Desvío estándar torso</div>
              </div>

              <div style={{ background: 'var(--soft)', padding: '12px', borderRadius: '8px', border: '1px solid var(--line)' }}>
                <div style={{ fontSize: '11px', color: 'var(--muted)', marginBottom: '4px' }}>Visibilidad de Manos</div>
                <div style={{ fontSize: '22px', fontWeight: 800, color: 'var(--ink)' }}>
                  {vision?.handsVisiblePct != null ? `${vision.handsVisiblePct}%` : '—'}
                </div>
                <div style={{ fontSize: '11px', color: 'var(--muted)', marginTop: '2px' }}>Gesticulación activa</div>
              </div>

              <div style={{ background: 'var(--soft)', padding: '12px', borderRadius: '8px', border: '1px solid var(--line)' }}>
                <div style={{ fontSize: '11px', color: 'var(--muted)', marginBottom: '4px' }}>Cuadros Procesados</div>
                <div style={{ fontSize: '22px', fontWeight: 800, color: 'var(--ink)' }}>
                  {vision?.totalFramesAnalyzed ?? vision?.frames_analyzed ?? '—'}
                </div>
                <div style={{ fontSize: '11px', color: 'var(--muted)', marginTop: '2px' }}>Muestreo continuo</div>
              </div>
            </div>

            {/* Bloque de Referencia Corporal Personalizada (VISUM) */}
            {vision?.bodyBaseline && (
              <div
                style={{
                  marginTop: '14px',
                  padding: '14px',
                  borderRadius: '8px',
                  background: 'var(--soft)',
                  border: baselineInfo.isPersonal
                    ? '1px solid rgba(56, 189, 248, 0.35)'
                    : '1px solid var(--line)',
                }}
              >
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '8px', flexWrap: 'wrap', marginBottom: '6px' }}>
                  <span style={{ fontSize: '12px', fontWeight: 700, color: baselineInfo.isPersonal ? '#38bdf8' : 'var(--muted)' }}>
                    {baselineInfo.isPersonal ? '✓ ' : ''}{baselineInfo.badgeLabel}
                  </span>
                  {baselineInfo.isPersonal && vision.bodyBaseline.personalizedPostureScore != null && (
                    <span style={{ fontSize: '12.5px', fontWeight: 700, color: getScoreColor(vision.bodyBaseline.personalizedPostureScore) }}>
                      Postura personal: {vision.bodyBaseline.personalizedPostureScore.toFixed(1)}%
                    </span>
                  )}
                </div>
                <p style={{ margin: '0 0 8px', fontSize: '12px', color: 'var(--muted)', lineHeight: 1.5 }}>
                  {baselineInfo.summaryText}
                </p>

                {baselineInfo.isPersonal && vision.bodyBaseline.zoneScores && (
                  <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(150px, 1fr))', gap: '8px', marginBottom: '10px' }}>
                    {(['head', 'shoulders', 'torso', 'stability'] as const).map((zoneKey) => {
                      const val = vision.bodyBaseline?.zoneScores?.[zoneKey];
                      if (val == null) return null;
                      return (
                        <div key={zoneKey} style={{ background: 'var(--panel)', padding: '8px 10px', borderRadius: '6px', border: '1px solid var(--line)' }}>
                          <div style={{ fontSize: '11px', color: 'var(--muted)' }}>{BASELINE_SCORE_ZONE_LABELS[zoneKey]}</div>
                          <div style={{ fontSize: '16px', fontWeight: 800, color: getScoreColor(val) }}>{val.toFixed(0)}%</div>
                        </div>
                      );
                    })}
                  </div>
                )}

                {baselineInfo.visibleZones.length > 0 && (
                  <div style={{ fontSize: '11.5px', color: 'var(--ink)', marginBottom: '4px' }}>
                    <strong>Zonas calibradas:</strong> {baselineInfo.visibleZones.join(', ')}
                    {baselineInfo.excludedZones.length > 0 && (
                      <> · <strong>Excluidas sin penalización:</strong> {baselineInfo.excludedZones.join(', ')}</>
                    )}
                  </div>
                )}

                {baselineInfo.observations.length > 0 && (
                  <ul style={{ margin: '6px 0 0', paddingLeft: '18px', fontSize: '12.5px', color: 'var(--ink)', lineHeight: 1.55 }}>
                    {baselineInfo.observations.map((obs, idx) => (
                      <li key={idx}>{obs}</li>
                    ))}
                  </ul>
                )}
              </div>
            )}
          </div>

          {/* Métricas Acústicas y de Voz Parakeet */}
          <div className="card" style={{ padding: '20px' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px', marginBottom: '14px' }}>
              <span style={{ fontSize: '18px' }}>🎙️</span>
              <h3 style={{ fontSize: '15px', fontWeight: 700, color: 'var(--ink)', margin: 0 }}>
                Análisis Acústico y Prosodia (NVIDIA Parakeet-TDT)
              </h3>
            </div>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(170px, 1fr))', gap: '12px' }}>
              <div style={{ background: 'var(--soft)', padding: '12px', borderRadius: '8px', border: '1px solid var(--line)' }}>
                <div style={{ fontSize: '11px', color: 'var(--muted)', marginBottom: '4px' }}>Ritmo de Habla (WPM)</div>
                <div style={{ fontSize: '22px', fontWeight: 800, color: audio?.wpmGlobal == null ? 'var(--muted)' : audio.wpmGlobal >= 110 && audio.wpmGlobal <= 150 ? '#10b981' : '#f59e0b' }}>
                  {audio?.wpmGlobal != null ? `${audio.wpmGlobal} WPM` : '—'}
                </div>
                <div style={{ fontSize: '11px', color: 'var(--muted)', marginTop: '2px' }}>Rango óptimo: 120–150</div>
              </div>

              <div style={{ background: 'var(--soft)', padding: '12px', borderRadius: '8px', border: '1px solid var(--line)' }}>
                <div style={{ fontSize: '11px', color: 'var(--muted)', marginBottom: '4px' }}>Ratio de Fonación</div>
                <div style={{ fontSize: '22px', fontWeight: 800, color: 'var(--ink)' }}>
                  {audio?.ratioFonacion != null ? `${(audio.ratioFonacion * 100).toFixed(0)}%` : '—'}
                </div>
                <div style={{ fontSize: '11px', color: 'var(--muted)', marginTop: '2px' }}>Tiempo de voz activa</div>
              </div>

              <div style={{ background: 'var(--soft)', padding: '12px', borderRadius: '8px', border: '1px solid var(--line)' }}>
                <div style={{ fontSize: '11px', color: 'var(--muted)', marginBottom: '4px' }}>Pausas Prolongadas</div>
                <div style={{ fontSize: '22px', fontWeight: 800, color: audio?.pausasProlongadas == null ? 'var(--muted)' : audio.pausasProlongadas > 3 ? '#ef4444' : '#10b981' }}>
                  {audio?.pausasProlongadas ?? '—'}
                </div>
                <div style={{ fontSize: '11px', color: 'var(--muted)', marginTop: '2px' }}>Silencios &gt; 1.5s</div>
              </div>

              <div style={{ background: 'var(--soft)', padding: '12px', borderRadius: '8px', border: '1px solid var(--line)' }}>
                <div style={{ fontSize: '11px', color: 'var(--muted)', marginBottom: '4px' }}>Densidad de Muletillas</div>
                <div style={{ fontSize: '22px', fontWeight: 800, color: audio?.densidadMuletillasPct == null ? 'var(--muted)' : audio.densidadMuletillasPct > 3 ? '#ef4444' : '#10b981' }}>
                  {audio?.densidadMuletillasPct != null ? `${audio.densidadMuletillasPct.toFixed(1)}%` : '—'}
                </div>
                <div style={{ fontSize: '11px', color: 'var(--muted)', marginTop: '2px' }}>Tolerancia máx: 3.0%</div>
              </div>

              <div style={{ background: 'var(--soft)', padding: '12px', borderRadius: '8px', border: '1px solid var(--line)' }}>
                <div style={{ fontSize: '11px', color: 'var(--muted)', marginBottom: '4px' }}>Palabras Totales</div>
                <div style={{ fontSize: '22px', fontWeight: 800, color: 'var(--ink)' }}>
                  {audio?.palabrasTotales ?? '—'}
                </div>
                <div style={{ fontSize: '11px', color: 'var(--muted)', marginTop: '2px' }}>
                  {audio?.duracionSegundos ? `${audio.duracionSegundos.toFixed(0)} segundos` : 'Duración grabada'}
                </div>
              </div>
            </div>

            {/* Muletillas detectadas listadas */}
            {audio?.muletillasDetectadas && audio.muletillasDetectadas.length > 0 && (
              <div style={{ marginTop: '14px', paddingTop: '12px', borderTop: '1px solid var(--line)' }}>
                <div style={{ fontSize: '12px', fontWeight: 700, color: 'var(--muted)', marginBottom: '6px' }}>
                  Muletillas léxicas detectadas durante la entrevista:
                </div>
                <div style={{ display: 'flex', gap: '6px', flexWrap: 'wrap' }}>
                  {audio.muletillasDetectadas.map((m, idx) => (
                    <span
                      key={idx}
                      style={{
                        background: 'rgba(239, 68, 68, 0.1)',
                        border: '1px solid rgba(239, 68, 68, 0.3)',
                        color: '#ef4444',
                        padding: '2px 8px',
                        borderRadius: '6px',
                        fontSize: '11.5px',
                        fontWeight: 600
                      }}
                    >
                      “{m}”
                    </span>
                  ))}
                </div>
              </div>
            )}
          </div>
        </div>
      )}

      {/* =========================================================================
          TAB 3: CRITERIOS DEL JUEZ DE CRISIS (LLM 7 DIMENSIONES)
          ========================================================================= */}
      {(exportReport || activeTab === 'judge') && (
        <div data-pdf-section="Evaluación de contenidos" style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
          <div className="card" style={{ padding: '20px' }}>
            {exportReport && <h2 className="report-export-section-title">Evaluación de contenidos</h2>}
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '14px', flexWrap: 'wrap', gap: '10px' }}>
              <div>
                <h3 style={{ fontSize: '15px', fontWeight: 700, color: 'var(--ink)', margin: 0 }}>
                  Evaluación Pedagógica del LLM Juez (Gemini 3.5 Flash Lite)
                </h3>
                <p style={{ fontSize: '12.5px', color: 'var(--muted)', margin: '2px 0 0 0' }}>
                  Puntaje global del juez: <strong style={{ color: judge?.puntajeGlobal100 != null ? getScoreColor(judge.puntajeGlobal100) : 'var(--muted)' }}>{judge?.puntajeGlobal100 != null ? `${judge.puntajeGlobal100} / 100` : 'No disponible'}</strong>
                </p>
              </div>
            </div>

            {judge?.infraccionLineaRoja && (
              <div
                style={{
                  background: 'rgba(239, 68, 68, 0.12)',
                  border: '1px solid rgba(239, 68, 68, 0.35)',
                  borderLeft: '4px solid #ef4444',
                  borderRadius: '8px',
                  padding: '12px 14px',
                  marginBottom: '14px',
                  fontSize: '12.5px',
                  color: 'var(--ink)'
                }}
              >
                <strong style={{ color: '#ef4444' }}>🚨 Alerta de Línea Roja Vulnerada: </strong>
                {judge.evidenciaLineaRoja || 'Se registró una transgresión a los límites institucionales del escenario.'}
              </div>
            )}

            {/* Listado de las 7 dimensiones con sus criterios */}
            <div style={{ display: 'flex', flexDirection: 'column', gap: '10px' }}>
              {Object.keys(dims).length > 0 ? (
                Object.entries(dims).map(([key, item], idx) => {
                  const scoreVal = typeof item === 'object' && item !== null ? item.score : 50;
                  const criterioText = typeof item === 'object' && item !== null ? item.criterio : '';
                  const nivelVal = typeof item === 'object' && item !== null ? item.nivel : 1;
                  const label = dimensionLabels[key] || key;

                  return (
                    <div
                      key={idx}
                      className="report-export-dimension"
                      style={{
                        background: 'var(--soft)',
                        border: '1px solid var(--line)',
                        borderRadius: '8px',
                        padding: '12px 16px'
                      }}
                    >
                      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '4px' }}>
                        <span style={{ fontSize: '13.5px', fontWeight: 700, color: 'var(--ink)' }}>
                          {label}
                        </span>
                        <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                          <span style={{ fontSize: '11px', color: 'var(--muted)', fontWeight: 600 }}>
                            Nivel {nivelVal}/5
                          </span>
                          <span style={{ fontSize: '14px', fontWeight: 800, color: getScoreColor(scoreVal) }}>
                            {scoreVal}%
                          </span>
                        </div>
                      </div>
                      {criterioText && (
                        <p style={{ fontSize: '12.5px', color: 'var(--muted)', margin: '4px 0 0 0', lineHeight: 1.45 }}>
                          {criterioText}
                        </p>
                      )}
                    </div>
                  );
                })
              ) : (
                <div style={{ padding: '20px', textAlign: 'center', color: 'var(--muted)', fontSize: '13px' }}>
                  No se encontraron dimensiones detalladas en el informe actual.
                </div>
              )}
            </div>
          </div>
        </div>
      )}

      {/* =========================================================================
          TAB 4: IMPACTO POR RESPUESTA Y TRANSCRIPCIÓN COMPLETA
          ========================================================================= */}
      {(exportReport || activeTab === 'transcript') && (
        <div className="card" data-pdf-section="Respuestas y transcripción" style={{ padding: '22px' }}>
          {exportReport && <h2 className="report-export-section-title">Respuestas y transcripción</h2>}
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '10px', marginBottom: '14px' }}>
            <div style={{ fontSize: '12px', fontWeight: 800, textTransform: 'uppercase', color: 'var(--accent2)' }}>
              💬 Desglose de Impacto por Respuesta (3 Capas: Contenido, Voz y Visión)
            </div>
            {report?.dialogueTurns && report.dialogueTurns.some((t) => t.evaluation) && (
              <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap', fontSize: '11.5px', fontWeight: 700 }}>
                <span style={{ padding: '3px 9px', borderRadius: '999px', background: 'rgba(16, 185, 129, 0.12)', color: '#10b981' }}>
                   Positivas: {report.dialogueTurns.filter((t) => t.evaluation?.impact === 'positivo').length}
                </span>
                <span style={{ padding: '3px 9px', borderRadius: '999px', background: 'rgba(245, 158, 11, 0.12)', color: '#f59e0b' }}>
                   Neutras: {report.dialogueTurns.filter((t) => t.evaluation?.impact === 'neutro').length}
                </span>
                <span style={{ padding: '3px 9px', borderRadius: '999px', background: 'rgba(239, 68, 68, 0.12)', color: '#ef4444' }}>
                   En riesgo: {report.dialogueTurns.filter((t) => t.evaluation?.impact === 'riesgo').length}
                </span>
              </div>
            )}
          </div>

          {report?.dialogueTurns && report.dialogueTurns.length > 0 ? (
            <div style={{ display: 'flex', flexDirection: 'column', gap: '14px' }}>
              {report.dialogueTurns.map((turn, idx) => {
                const isFu = turn.turnKind === 'follow_up';
                const ev = turn.evaluation;
                const vm = turn.voiceMetrics;
                const vis = turn.visionMetrics;
                const impInfo = ev ? impactMeta[ev.impact] : null;
                const pertInfo = ev ? pertinenceMeta[ev.pertinenceStatus] : null;
                const reasonLabel = turn.triggerReason
                  ? triggerReasonLabels[turn.triggerReason] || turn.triggerReason
                  : null;
                const borderAccent =
                  ev?.impact === 'riesgo'
                    ? '#ef4444'
                    : ev?.impact === 'positivo'
                    ? '#10b981'
                    : isFu
                    ? '#f59e0b'
                    : 'var(--accent2)';

                return (
                  <div
                    key={turn.turnId || `${turn.turnIndex}-${idx}`}
                    className="report-export-turn"
                    style={{
                      background: 'var(--soft)',
                      borderRadius: '10px',
                      padding: '15px 18px',
                      border: isFu
                        ? '1px solid rgba(245, 158, 11, 0.35)'
                        : '1px solid var(--line)',
                      borderLeft: `4px solid ${borderAccent}`
                    }}
                  >
                    {/* Cabecera del turno: tipo, motivo de contrapregunta, impacto y pertinencia */}
                    <div
                      style={{
                        display: 'flex',
                        justifyContent: 'space-between',
                        alignItems: 'center',
                        flexWrap: 'wrap',
                        gap: '8px',
                        marginBottom: '10px'
                      }}
                    >
                      <div style={{ display: 'flex', alignItems: 'center', gap: '6px', flexWrap: 'wrap' }}>
                        <span
                          style={{
                            fontSize: '11px',
                            fontWeight: 800,
                            textTransform: 'uppercase',
                            letterSpacing: '0.5px',
                            padding: '3px 9px',
                            borderRadius: '999px',
                            background: isFu ? 'rgba(245, 158, 11, 0.14)' : 'rgba(219, 100, 39, 0.14)',
                            color: isFu ? '#f59e0b' : '#db6427'
                          }}
                        >
                          {isFu
                            ? `⚡ Turno ${turn.turnIndex} · Contrapregunta IA (Base #${turn.baseSequenceNo})`
                            : `Turno ${turn.turnIndex} · Pregunta Base #${turn.baseSequenceNo}`}
                        </span>
                        {isFu && reasonLabel && (
                          <span
                            style={{
                              fontSize: '11px',
                              fontWeight: 700,
                              padding: '2px 8px',
                              borderRadius: '999px',
                              background: 'rgba(245, 158, 11, 0.1)',
                              border: '1px solid rgba(245, 158, 11, 0.3)',
                              color: '#f59e0b'
                            }}
                          >
                            Motivo: {reasonLabel}
                          </span>
                        )}
                      </div>

                      <div style={{ display: 'flex', alignItems: 'center', gap: '6px', flexWrap: 'wrap' }}>
                        {pertInfo && (
                          <span
                            style={{
                              fontSize: '11px',
                              fontWeight: 700,
                              padding: '2px 9px',
                              borderRadius: '999px',
                              border: `1px solid ${pertInfo.color}55`,
                              color: pertInfo.color
                            }}
                          >
                            {pertInfo.label}
                          </span>
                        )}
                        {impInfo && (
                          <span
                            style={{
                              fontSize: '11px',
                              fontWeight: 800,
                              padding: '3px 10px',
                              borderRadius: '999px',
                              background: impInfo.bg,
                              color: impInfo.color,
                              border: `1px solid ${impInfo.color}40`
                            }}
                          >
                            {impInfo.label}
                          </span>
                        )}
                      </div>
                    </div>

                    {/* Pregunta del periodista */}
                    <div style={{ fontSize: '13px', fontWeight: 700, color: 'var(--ink)', marginBottom: '8px', lineHeight: 1.5 }}>
                      <span style={{ color: 'var(--muted)', fontWeight: 600 }}>Periodista: </span>
                      “{turn.questionText}”
                    </div>

                    {/* Respuesta del vocero */}
                    <div
                      style={{
                        fontSize: '13.5px',
                        lineHeight: 1.65,
                        color: 'var(--ink)',
                        background: 'var(--panel)',
                        borderRadius: '8px',
                        padding: '10px 12px',
                        border: '1px solid var(--line)',
                        whiteSpace: 'pre-wrap'
                      }}
                    >
                      <span style={{ color: '#10b981', fontWeight: 700, fontSize: '12px', display: 'block', marginBottom: '4px' }}>
                        Vocero:
                      </span>
                      <ReportText text={turn.transcript?.trim() || '(Sin transcripción inteligible registrada en este turno)'} forPdf={!!exportReport} />
                    </div>

                    {/* Capa A: Veredicto estratégico del Juez en este turno */}
                    {ev && (ev.briefObservation || ev.redLineRisk !== 'ninguno' || (ev.keyMessagesUsed && ev.keyMessagesUsed.length > 0) || (ev.controlTechnique && ev.controlTechnique !== 'ninguna')) && (
                      <div
                        style={{
                          marginTop: '10px',
                          padding: '10px 12px',
                          borderRadius: '8px',
                          background: ev.redLineRisk === 'infraccion' ? 'rgba(239, 68, 68, 0.08)' : 'rgba(219, 100, 39, 0.06)',
                          border: ev.redLineRisk === 'infraccion' ? '1px solid rgba(239, 68, 68, 0.35)' : '1px solid var(--line)',
                          fontSize: '12.5px',
                          lineHeight: 1.5,
                          color: 'var(--ink)'
                        }}
                      >
                        {ev.redLineRisk === 'infraccion' && (
                          <div style={{ fontWeight: 800, color: '#ef4444', marginBottom: '4px', fontSize: '12px' }}>
                            🚨 Transgresión de línea roja en esta respuesta
                          </div>
                        )}
                        {ev.redLineRisk === 'flanco_abierto' && (
                          <div style={{ fontWeight: 700, color: '#f59e0b', marginBottom: '4px', fontSize: '12px' }}>
                            ⚠️ Bordeó una línea roja / dejó flanco abierto
                          </div>
                        )}
                        {ev.briefObservation && (
                          <div style={{ marginBottom: ((ev.keyMessagesUsed && ev.keyMessagesUsed.length > 0) || (ev.controlTechnique && ev.controlTechnique !== 'ninguna')) ? '6px' : 0 }}>
                            <strong style={{ color: 'var(--accent2)' }}>Impacto estratégico: </strong>
                            {ev.briefObservation}
                          </div>
                        )}
                        <div style={{ display: 'flex', gap: '6px', flexWrap: 'wrap' }}>
                          {ev.controlTechnique && ev.controlTechnique !== 'ninguna' && (
                            <span
                              style={{
                                fontSize: '11px',
                                fontWeight: 700,
                                padding: '2px 8px',
                                borderRadius: '6px',
                                background: 'rgba(219, 100, 39, 0.15)',
                                color: '#db6427'
                              }}
                            >
                              Técnica: {ev.controlTechnique}
                            </span>
                          )}
                          {ev.keyMessagesUsed && ev.keyMessagesUsed.map((km, kIdx) => (
                            <span
                              key={kIdx}
                              style={{
                                fontSize: '11px',
                                fontWeight: 600,
                                padding: '2px 8px',
                                borderRadius: '6px',
                                background: 'rgba(16, 185, 129, 0.12)',
                                color: '#10b981'
                              }}
                            >
                              ✓ {km}
                            </span>
                          ))}
                        </div>
                      </div>
                    )}

                    {/* Capas B y C: Mini-KPIs de Voz y Visión medidos en este turno */}
                    {(vm || vis || (typeof turn.durationSeconds === 'number' && turn.durationSeconds > 0)) && (
                      <div
                        style={{
                          marginTop: '10px',
                          paddingTop: '8px',
                          borderTop: '1px dashed var(--line)',
                          display: 'flex',
                          flexWrap: 'wrap',
                          gap: '12px',
                          fontSize: '11.5px',
                          color: 'var(--muted)'
                        }}
                      >
                        {typeof turn.durationSeconds === 'number' && turn.durationSeconds > 0 && (
                          <span>
                            ⏱️ Duración: <strong style={{ color: 'var(--ink)' }}>{turn.durationSeconds.toFixed(1)}s</strong>
                          </span>
                        )}
                        {vm && (
                          <>
                            <span>
                              🎙️ Ritmo:{' '}
                              <strong
                                style={{
                                  color:
                                    vm.wpm >= 120 && vm.wpm <= 150
                                      ? '#10b981'
                                      : vm.wpm >= 100 && vm.wpm <= 170
                                      ? '#f59e0b'
                                      : '#ef4444'
                                }}
                              >
                                {typeof vm.wpm === 'number' ? `${vm.wpm.toFixed(0)} WPM` : '—'}
                              </strong>
                            </span>
                            <span>
                              ⏸️ Pausas &gt;1.5s:{' '}
                              <strong style={{ color: vm.prolongedPauses > 1 ? '#ef4444' : 'var(--ink)' }}>
                                {vm.prolongedPauses}
                              </strong>
                            </span>
                            <span>
                              💬 Muletillas:{' '}
                              <strong style={{ color: vm.fillersCount > 2 ? '#f59e0b' : 'var(--ink)' }}>
                                {vm.fillersCount}
                              </strong>
                              {vm.fillers && vm.fillers.length > 0 ? ` (${Array.from(new Set(vm.fillers)).join(', ')})` : ''}
                            </span>
                          </>
                        )}
                        {vis && (
                          <>
                            <span>
                              👁️ Contacto visual:{' '}
                              <strong style={{ color: getScoreColor(vis.eyeContactPct) }}>
                                {typeof vis.eyeContactPct === 'number' ? `${vis.eyeContactPct.toFixed(0)}%` : '—'}
                              </strong>
                            </span>
                            {typeof vis.shoulderStabilityScore === 'number' && (
                              <span>
                                🧍 Postura:{' '}
                                <strong style={{ color: getScoreColor(vis.shoulderStabilityScore) }}>
                                  {vis.shoulderStabilityScore.toFixed(0)}%
                                </strong>
                              </span>
                            )}
                            <span>
                              🙌 Manos visibles:{' '}
                              <strong style={{ color: 'var(--ink)' }}>{typeof vis.handsVisiblePct === 'number' ? `${vis.handsVisiblePct.toFixed(0)}%` : '—'}</strong>
                            </span>
                          </>
                        )}
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          ) : (
            <div
              style={{
                background: 'var(--soft)',
                borderRadius: '8px',
                padding: '16px',
                fontSize: '13.5px',
                lineHeight: 1.7,
                color: 'var(--ink)',
                border: '1px solid var(--line)',
                whiteSpace: 'pre-wrap'
              }}
            >
              <ReportText text={report?.transcript || 'Transcripción no disponible para esta sesión.'} forPdf={!!exportReport} />
            </div>
          )}
        </div>
      )}

      {/* Botones de acción inferiores */}
      <div className="report-export-controls" style={{ display: 'flex', gap: '12px', flexWrap: 'wrap', marginTop: '24px', alignItems: 'center' }}>
        {recordingState.available ? (
          <button
            type="button"
            className="btn"
            onClick={handleOpenVideo}
          >
            ▷ Ver mi grabación
          </button>
        ) : (
          <button
            type="button"
            className="btn"
            disabled
            title={recordingState.message}
            style={{ opacity: 0.55, cursor: 'not-allowed' }}
          >
            ▷ Ver mi grabación (no disponible)
          </button>
        )}
        <button
          type="button"
          className="btn"
          onClick={returnToPreviousView}
        >
          ← {returnLabel}
        </button>
        <button
          type="button"
          className="btn pri"
          onClick={() => onNavigate('u2')}
        >
          🔁 Repetir Simulación
        </button>
        <button
          type="button"
          className="btn ghost"
          onClick={() => onNavigate('u7')}
        >
          📈 Ver Mi Historial de Progreso →
        </button>
      </div>

      {!recordingState.available && (
        <p
          className="report-export-controls"
          role="status"
          style={{
            marginTop: '10px',
            marginBottom: 0,
            fontSize: '12px',
            color: 'var(--muted)',
          }}
        >
          🔒 {recordingState.message}
        </p>
      )}
      {recordingState.available && recordingState.expiresLabel && (
        <p
          className="report-export-controls"
          style={{
            marginTop: '10px',
            marginBottom: 0,
            fontSize: '12px',
            color: 'var(--muted)',
          }}
        >
          🔒 {recordingState.expiresLabel} según la política de retención vigente.
        </p>
      )}

      {/* Modal de Video */}
      {showVideoModal && (
        <div
          style={{
            position: 'fixed',
            inset: 0,
            background: 'rgba(0, 0, 0, 0.88)',
            zIndex: 100,
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            padding: '20px',
            backdropFilter: 'blur(4px)'
          }}
          onClick={() => setShowVideoModal(false)}
        >
          <div
            style={{
              background: '#1a1a2e',
              borderRadius: '16px',
              border: '1px solid rgba(255,255,255,0.1)',
              padding: '0',
              maxWidth: '780px',
              width: '100%',
              overflow: 'hidden',
              boxShadow: '0 25px 60px rgba(0,0,0,0.5)'
            }}
            onClick={(e) => e.stopPropagation()}
          >
            {/* Cabecera del modal */}
            <div
              style={{
                display: 'flex',
                justifyContent: 'space-between',
                alignItems: 'center',
                padding: '18px 24px',
                borderBottom: '1px solid rgba(255,255,255,0.08)'
              }}
            >
              <div>
                <h3 style={{ fontSize: '16px', fontWeight: 700, color: '#f1f5f9', margin: 0 }}>
                  🎬 Mi Grabación
                </h3>
                <p style={{ fontSize: '12px', color: '#64748b', margin: '4px 0 0 0' }}>
                  Sesión: <code style={{ color: '#db6427' }}>{activeSessionId}</code>
                </p>
              </div>
              <button
                type="button"
                onClick={() => setShowVideoModal(false)}
                style={{
                  background: 'rgba(255,255,255,0.08)',
                  border: '1px solid rgba(255,255,255,0.12)',
                  borderRadius: '8px',
                  width: '36px',
                  height: '36px',
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                  cursor: 'pointer',
                  color: '#94a3b8',
                  fontSize: '18px',
                  transition: 'all 0.2s'
                }}
                onMouseEnter={(e) => { e.currentTarget.style.background = 'rgba(255,255,255,0.15)'; e.currentTarget.style.color = '#f1f5f9'; }}
                onMouseLeave={(e) => { e.currentTarget.style.background = 'rgba(255,255,255,0.08)'; e.currentTarget.style.color = '#94a3b8'; }}
              >
                ✕
              </button>
            </div>

            {/* Área del reproductor */}
            <div style={{ padding: '0' }}>
              {videoLoading && (
                <div
                  style={{
                    aspectRatio: '16/9',
                    background: '#0f0f23',
                    display: 'flex',
                    flexDirection: 'column',
                    alignItems: 'center',
                    justifyContent: 'center',
                    gap: '12px'
                  }}
                >
                  <div
                    style={{
                      width: '40px',
                      height: '40px',
                      border: '3px solid rgba(129, 140, 248, 0.2)',
                      borderTopColor: '#db6427',
                      borderRadius: '50%',
                      animation: 'spin 0.8s linear infinite'
                    }}
                  />
                  <span style={{ color: '#94a3b8', fontSize: '13px' }}>Cargando grabación...</span>
                  <style>{`@keyframes spin { to { transform: rotate(360deg); } }`}</style>
                </div>
              )}

              {!videoLoading && videoError && (
                <div
                  style={{
                    aspectRatio: '16/9',
                    background: '#0f0f23',
                    display: 'flex',
                    flexDirection: 'column',
                    alignItems: 'center',
                    justifyContent: 'center',
                    gap: '12px',
                    padding: '24px'
                  }}
                >
                  <span style={{ fontSize: '36px' }}>⚠️</span>
                  <p style={{ color: '#f87171', fontSize: '13px', textAlign: 'center', maxWidth: '400px', lineHeight: 1.5 }}>
                    {videoError}
                  </p>
                  <button
                    type="button"
                    className="btn"
                    style={{ marginTop: '8px', fontSize: '12px', color: '#db6427', borderColor: '#db6427' }}
                    onClick={handleRetryVideo}
                  >
                    🔄 Reintentar
                  </button>
                </div>
              )}

              {!videoLoading && !videoError && videoUrl && (
                <RecordingVideoPlayer
                  src={videoUrl}
                  expectedDuration={expectedDuration}
                  autoPlay={true}
                />
              )}
            </div>

            {/* Pie del modal */}
            <div
              style={{
                padding: '14px 24px',
                borderTop: '1px solid rgba(255,255,255,0.08)',
                display: 'flex',
                justifyContent: 'space-between',
                alignItems: 'center'
              }}
            >
              <span style={{ fontSize: '11px', color: '#64748b', display: 'flex', alignItems: 'center', gap: '6px' }}>
                <span>🔒</span> Grabación protegida · {recordingState.expiresLabel || 'Almacenamiento seguro y confidencial'}
              </span>
              <button
                type="button"
                className="btn pri"
                style={{ fontSize: '13px', padding: '8px 20px' }}
                onClick={() => setShowVideoModal(false)}
              >
                Cerrar
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
