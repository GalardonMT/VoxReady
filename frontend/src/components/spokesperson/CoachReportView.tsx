'use client';

import React, { useState, useEffect } from 'react';
import { useI18n } from '../../context/I18nContext';
import { VoceroScreen } from './HomePracticeView';
import { sessionService } from '../../services/sessionService';
import { describeRecordingAvailability } from '../../services/retentionPolicyRules';
import { describeReportBaselineMode } from '../../services/bodyBaselineModel';
import { BodyBaselineComparison, CoachReport } from '../../types/api';
import { RecordingVideoPlayer } from './RecordingVideoPlayer';
import { SpokespersonLoadingView } from './SpokespersonLoadingView';
import { DownloadReportButton } from '../common/DownloadReportButton';

interface CoachReportViewProps {
  onNavigate: (screen: VoceroScreen, extra?: string) => void;
  sessionId?: string;
}

export const CoachReportView: React.FC<CoachReportViewProps> = ({
  onNavigate,
  sessionId = 'session-e2e-final-002'
}) => {
  const { t } = useI18n();
  const d = t.L.u6;
  const [showVideoModal, setShowVideoModal] = useState(false);
  const [report, setReport] = useState<CoachReport | null>(null);
  const [loading, setLoading] = useState(true);
  const [reportError, setReportError] = useState('');
  const [retryNonce, setRetryNonce] = useState(0);
  const [videoUrl, setVideoUrl] = useState<string>('');
  const [videoLoading, setVideoLoading] = useState(false);
  const [videoError, setVideoError] = useState<string>('');

  useEffect(() => {
    let active = true;
    async function loadReport() {
      try {
        const data = await sessionService.getCoachReport(sessionId);
        if (active) setReport(data);
      } catch (e) {
        if (active) setReportError(e instanceof Error ? e.message : 'No se pudo cargar la evaluación.');
      } finally {
        if (active) setLoading(false);
      }
    }
    void loadReport();
    return () => { active = false; };
  }, [sessionId, retryNonce]);

  const activeSessionId = report?.sessionId || sessionId;
  const audioMetrics = (report?.metrics as any)?.audio;
  const bodyBaseline = ((report?.metrics as any)?.vision?.bodyBaseline ?? null) as BodyBaselineComparison | null;
  const baselineInfo = describeReportBaselineMode(bodyBaseline);
  const expectedDuration = report?.durationSeconds || audioMetrics?.duracionSegundos || audioMetrics?.duracion_segundos;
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

  const globalScore = report?.globalScore ?? 75;
  const goodItems = report?.goodAspects && report.goodAspects.length > 0 ? report.goodAspects : d.goodItems;
  const improveItems = report?.improveAspects && report.improveAspects.length > 0 ? report.improveAspects : d.improveItems;
  const quote = report?.crossSignalQuote || d.quote;

  const areaScores = report?.areas && report.areas.length === 4
    ? [
        { name: d.areas[0], score: report.areas[0].score, icon: '👁️', channel: report.areas[0].criteria || 'MediaPipe Vision' },
        { name: d.areas[1], score: report.areas[1].score, icon: '🎙️', channel: report.areas[1].criteria || 'Voz / Parakeet' },
        { name: d.areas[2], score: report.areas[2].score, icon: '📄', channel: report.areas[2].criteria || 'Gemini 3.5 Juez' },
        { name: d.areas[3], score: report.areas[3].score, icon: '🤝', channel: report.areas[3].criteria || 'Control de Crisis' }
      ]
    : [
        { name: d.areas[0], score: 70, icon: '👁️', channel: 'Contacto visual: 30% · Estabilidad: 91%' },
        { name: d.areas[1], score: 80, icon: '🎙️', channel: '128 WPM · 2 muletillas' },
        { name: d.areas[2], score: 85, icon: '📄', channel: 'Apego a mensajes clave institucionales' },
        { name: d.areas[3], score: 80, icon: '🤝', channel: 'Técnica puente detectada' }
      ];

  const getScoreColor = (sc: number) => {
    if (sc >= 75) return '#10b981'; // Verde sobresaliente
    if (sc >= 50) return '#f59e0b'; // Amarillo aceptable
    return '#ef4444'; // Rojo crítico
  };

  if (loading) {
    return <div className="canvas-content">
      <SpokespersonLoadingView title="Cargando evaluación…" description="Recuperando las métricas y el análisis de tu sesión." />
    </div>;
  }

  if (!report) {
    return <div className="canvas-content">
      <div className="card" role="alert">
        <h3>No se pudo cargar la evaluación</h3>
        <p>{reportError || 'El informe de esta sesión aún no está disponible.'}</p>
        <button type="button" className="btn pri" onClick={() => {
          setReportError('');
          setLoading(true);
          setRetryNonce(current => current + 1);
        }}>Reintentar</button>
        <button type="button" className="btn ghost" onClick={() => onNavigate('u7')}>Volver a mi progreso</button>
      </div>
    </div>;
  }

  return (
    <div className="canvas-content">
      {/* Global Evaluation Card */}
      <div style={{ display: 'flex', justifyContent: 'flex-end', marginBottom: '12px' }}><DownloadReportButton sessionId={activeSessionId} /></div>
      <div className="card" style={{ marginBottom: '18px' }}>
        <div
          style={{
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'center',
            marginBottom: '16px',
            borderBottom: '1px solid var(--line)',
            paddingBottom: '14px',
            flexWrap: 'wrap',
            gap: '12px'
          }}
        >
          <div>
            <div className="label" style={{ margin: 0 }}>
              {d.globalL}
            </div>
            <div style={{ fontSize: '13px', color: 'var(--muted)', marginTop: '2px' }}>
              Sesión: <code style={{ color: 'var(--accent2)', fontWeight: 600 }}>{sessionId}</code>
              {report?.date ? ` · Evaluada el ${report.date}` : ''} · Inferencia multimodal Gemini, Parakeet & MediaPipe
            </div>
          </div>

          <div style={{ display: 'flex', alignItems: 'center', gap: '16px' }}>
            <div style={{ textAlign: 'center' }}>
              <div
                style={{
                  fontSize: '38px',
                  fontWeight: 900,
                  color: getScoreColor(globalScore),
                  lineHeight: 1
                }}
              >
                {globalScore}
              </div>
              <div style={{ fontSize: '11px', color: 'var(--muted)', fontWeight: 600, marginTop: '2px' }}>
                / 100 PUNTOS
              </div>
            </div>
            <div
              style={{
                fontSize: '11.5px',
                fontWeight: 700,
                textTransform: 'uppercase',
                letterSpacing: '0.5px',
                padding: '4px 10px',
                borderRadius: '6px',
                background: globalScore >= 75 ? 'rgba(16, 185, 129, 0.15)' : 'rgba(245, 158, 11, 0.15)',
                color: getScoreColor(globalScore),
                border: `1px solid ${getScoreColor(globalScore)}40`
              }}
            >
              {globalScore >= 75 ? 'Sobresaliente' : globalScore >= 50 ? 'Aceptable' : 'Crítico'}
            </div>
          </div>
        </div>

        {/* Resumen Ejecutivo del Juez LLM */}
        <div
          className="box soft"
          style={{
            padding: '14px 18px',
            fontSize: '13.5px',
            lineHeight: 1.55,
            borderLeft: '4px solid #10b981',
            color: 'var(--ink)',
            marginBottom: '18px',
            background: 'var(--soft)'
          }}
        >
          <div style={{ fontSize: '11px', textTransform: 'uppercase', fontWeight: 700, color: 'var(--muted)', marginBottom: '4px' }}>
            Dictamen del Juez de Crisis (Gemini 3.5 Flash Lite):
          </div>
          “{quote}”
        </div>

        {/* What went well */}
        <div className="label">{d.good}</div>
        <ul style={{ paddingLeft: '20px', marginBottom: '16px', fontSize: '13px', color: 'var(--ink)' }}>
          {goodItems.map((item, idx) => (
            <li key={idx} style={{ marginBottom: '5px' }}>{item}</li>
          ))}
        </ul>

        {/* What to improve */}
        <div className="label">{d.improve}</div>
        <ul style={{ paddingLeft: '20px', marginBottom: '16px', fontSize: '13px', color: 'var(--ink)' }}>
          {improveItems.map((item, idx) => (
            <li key={idx} style={{ marginBottom: '5px' }}>{item}</li>
          ))}
        </ul>
      </div>

      {/* Detail by area */}
      <div className="label">{d.detail}</div>
      <div className="grid4" style={{ marginBottom: '16px' }}>
        {areaScores.map((area, i) => (
          <div key={i} className="areaScore" style={{ background: 'var(--panel)', border: '1px solid var(--line)', borderRadius: '8px', padding: '14px' }}>
            <div className="top" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '8px' }}>
              <span className="name" style={{ fontSize: '13px', fontWeight: 600 }}>
                {area.icon} {area.name}
              </span>
              <span className="sc" style={{ fontSize: '16px', fontWeight: 800, color: getScoreColor(area.score) }}>
                {area.score}%
              </span>
            </div>
            <div className="meter" style={{ height: '8px', marginBottom: '8px', background: 'var(--soft)', borderRadius: '999px', overflow: 'hidden' }}>
              <i
                style={{
                  display: 'block',
                  height: '100%',
                  width: `${area.score}%`,
                  background: getScoreColor(area.score),
                  borderRadius: '999px'
                }}
              />
            </div>
            <div style={{ fontSize: '11px', color: 'var(--muted)', lineHeight: 1.4 }}>
              {area.channel}
            </div>
          </div>
        ))}
      </div>

      {/* Referencia corporal personalizada (cuando existió calibración en la sesión) */}
      {baselineInfo.isPersonal && (
        <div
          className="card"
          style={{
            marginBottom: '16px',
            padding: '14px 16px',
            borderLeft: '4px solid #38bdf8',
          }}
        >
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '8px', flexWrap: 'wrap', marginBottom: '6px' }}>
            <span style={{ fontSize: '12px', fontWeight: 700, color: '#38bdf8', textTransform: 'uppercase', letterSpacing: '0.04em' }}>
              ✓ {baselineInfo.badgeLabel}
            </span>
            {bodyBaseline?.personalizedPostureScore != null && (
              <span style={{ fontSize: '12px', fontWeight: 700, color: getScoreColor(bodyBaseline.personalizedPostureScore) }}>
                Postura respecto a tu referencia: {Math.round(bodyBaseline.personalizedPostureScore)}%
              </span>
            )}
          </div>
          <p style={{ margin: '0 0 8px', fontSize: '12.5px', color: 'var(--muted)', lineHeight: 1.5 }}>
            {baselineInfo.summaryText}
          </p>
          {baselineInfo.observations.length > 0 && (
            <ul style={{ margin: '0 0 6px', paddingLeft: '18px', fontSize: '12.5px', color: 'var(--ink)', lineHeight: 1.5 }}>
              {baselineInfo.observations.map((obs, idx) => (
                <li key={idx}>{obs}</li>
              ))}
            </ul>
          )}
          {baselineInfo.excludedNotice && (
            <div style={{ fontSize: '11.5px', color: 'var(--muted)', marginTop: '4px' }}>
              {baselineInfo.excludedNotice}
            </div>
          )}
        </div>
      )}

      {/* Action buttons */}
      <div style={{ display: 'flex', gap: '12px', flexWrap: 'wrap', marginTop: '20px', alignItems: 'center' }}>
        {recordingState.available ? (
          <button
            type="button"
            className="btn"
            onClick={handleOpenVideo}
          >
            {d.watch}
          </button>
        ) : (
          <button
            type="button"
            className="btn"
            disabled
            title={recordingState.message}
            style={{ opacity: 0.55, cursor: 'not-allowed' }}
          >
            {d.watch} (no disponible)
          </button>
        )}
        <button
          type="button"
          className="btn pri"
          style={{
            background: 'var(--accent)',
            borderColor: 'var(--accent)',
            color: '#ffffff',
            fontWeight: 600,
            padding: '9px 18px',
            fontSize: '13px',
            display: 'flex',
            alignItems: 'center',
            gap: '8px'
          }}
          onClick={() => onNavigate('u8', activeSessionId)}
        >
          <span>📋</span> Ver Informe Completo y Correcciones de Visum ➔
        </button>
        <button
          type="button"
          className="btn"
          onClick={() => onNavigate('u2')}
        >
          🔁 {d.redo}
        </button>
        <button
          type="button"
          className="btn ghost"
          onClick={() => onNavigate('u7')}
        >
          📈 Ver mi historial y progreso →
        </button>
      </div>

      {!recordingState.available && (
        <p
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

      {/* Modal de Video con Reproductor Real */}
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
                  Sesión: <code style={{ color: '#818cf8' }}>{sessionId}</code>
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
                      borderTopColor: '#818cf8',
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
                    style={{ marginTop: '8px', fontSize: '12px', color: '#818cf8', borderColor: '#818cf8' }}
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
