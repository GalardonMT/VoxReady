'use client';

import React, { useEffect, useRef, useState } from 'react';
import {
  BASELINE_HYBRID_WAIT_TIMEOUT_SECONDS,
  BASELINE_POSTURE_GROUPS,
  BASELINE_PROMPT_QUESTION,
  BASELINE_SPEAKING_SECONDS,
  BASELINE_STATIC_SECONDS,
  BASELINE_TOTAL_SECONDS,
  formatBaselineZoneLabel,
  getBaselineRecordingStage,
  resolveExcludedZonesFromGroups,
  type BaselinePostureGroupId,
} from '../../services/bodyBaselineModel';
import {
  sessionFlowService,
  type BaselineAnalyzeResponse,
} from '../../services/sessionFlowService';

type ModalStep = 'prep' | 'posture' | 'recording' | 'analyzing' | 'result';

interface BodyBaselineModalProps {
  isOpen: boolean;
  sessionId: string;
  onComplete: () => void;
  onBack: () => void;
}

function pickSupportedRecorderMime(): string {
  if (typeof MediaRecorder === 'undefined') return 'video/webm';
  const candidates = [
    'video/webm;codecs=vp8,opus',
    'video/webm;codecs=vp9,opus',
    'video/webm;codecs=vp8',
    'video/webm',
  ];
  for (const mime of candidates) {
    if (MediaRecorder.isTypeSupported(mime)) return mime;
  }
  return '';
}

export const BodyBaselineModal: React.FC<BodyBaselineModalProps> = ({
  isOpen,
  sessionId,
  onComplete,
  onBack,
}) => {
  const [step, setStep] = useState<ModalStep>('prep');
  const [cameraReady, setCameraReady] = useState(false);
  const [cameraError, setCameraError] = useState<string | null>(null);
  const [elapsedSec, setElapsedSec] = useState(0);
  const [statusLabel, setStatusLabel] = useState('');
  const [result, setResult] = useState<BaselineAnalyzeResponse | null>(null);
  const [skipping, setSkipping] = useState(false);
  const [excludedGroups, setExcludedGroups] = useState<BaselinePostureGroupId[]>([]);

  const videoRef = useRef<HTMLVideoElement | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const recorderRef = useRef<MediaRecorder | null>(null);
  const chunksRef = useRef<Blob[]>([]);
  const timerRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const startedAtRef = useRef<number>(0);
  const mountedRef = useRef(true);
  const stopReasonRef = useRef<'finish' | 'abort'>('finish');

  const stopRecordingTimer = () => {
    if (timerRef.current) {
      clearInterval(timerRef.current);
      timerRef.current = null;
    }
  };

  const stopStream = () => {
    stopRecordingTimer();
    if (recorderRef.current && recorderRef.current.state !== 'inactive') {
      stopReasonRef.current = 'abort';
      try {
        recorderRef.current.stop();
      } catch {}
    }
    recorderRef.current = null;
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((track) => track.stop());
      streamRef.current = null;
    }
    if (videoRef.current) {
      videoRef.current.srcObject = null;
    }
    setCameraReady(false);
  };

  // Reiniciar estado al abrir y gestionar cámara/micrófono con las preferencias guardadas
  useEffect(() => {
    mountedRef.current = true;
    if (!isOpen) {
      stopStream();
      return;
    }

    setStep('prep');
    setElapsedSec(0);
    setResult(null);
    setCameraError(null);
    setStatusLabel('');
    setExcludedGroups([]);

    let cancelled = false;

    async function acquireStream() {
      try {
        let savedVideo = '';
        let savedAudio = '';
        try {
          savedVideo = localStorage.getItem('voxready_selected_camera') || '';
          savedAudio = localStorage.getItem('voxready_selected_mic') || '';
        } catch {}

        const tryConstraints = async (useSaved: boolean): Promise<MediaStream> => {
          const video: MediaTrackConstraints = {
            width: { ideal: 1280 },
            height: { ideal: 720 },
            ...(useSaved && savedVideo ? { deviceId: { exact: savedVideo } } : {}),
          };
          const audio: MediaTrackConstraints = {
            echoCancellation: true,
            ...(useSaved && savedAudio ? { deviceId: { exact: savedAudio } } : {}),
          };
          return navigator.mediaDevices.getUserMedia({ video, audio });
        };

        let media: MediaStream;
        try {
          media = await tryConstraints(true);
        } catch {
          media = await tryConstraints(false);
        }

        if (cancelled || !mountedRef.current) {
          media.getTracks().forEach((t) => t.stop());
          return;
        }

        streamRef.current = media;
        setCameraReady(true);
        if (videoRef.current) {
          videoRef.current.srcObject = media;
          videoRef.current.play().catch(() => {});
        }
      } catch {
        if (!cancelled && mountedRef.current) {
          setCameraError('No pudimos acceder a tu cámara para la calibración. Puedes continuar con evaluación estándar.');
        }
      }
    }

    void acquireStream();

    return () => {
      cancelled = true;
      mountedRef.current = false;
      stopStream();
    };
  }, [isOpen, sessionId]);

  // Re-vincular <video> si cambia de paso
  useEffect(() => {
    if (isOpen && streamRef.current && videoRef.current && videoRef.current.srcObject !== streamRef.current) {
      videoRef.current.srcObject = streamRef.current;
      videoRef.current.play().catch(() => {});
    }
  }, [isOpen, step, cameraReady]);

  if (!isOpen) return null;

  const processRecordedBlob = async (blob: Blob, durationSec: number) => {
    if (!mountedRef.current) return;
    setStep('analyzing');
    setStatusLabel('Subiendo clip breve de calibración…');
    try {
      const contentType = (blob.type || 'video/webm').split(';', 1)[0].trim() || 'video/webm';
      const uploadTicket = await sessionFlowService.getBaselineUploadUrl(sessionId, contentType);
      if (!mountedRef.current) return;

      await sessionFlowService.uploadBaselineClip(uploadTicket.uploadUrl, blob);
      if (!mountedRef.current) return;

      setStatusLabel('Analizando tu postura de referencia… (el video temporal se eliminará automáticamente)');
      const manualExcludedZones = resolveExcludedZonesFromGroups(excludedGroups);
      const analysis = await sessionFlowService.analyzeBaseline(sessionId, {
        blobPath: uploadTicket.blobPath,
        durationSeconds: Math.max(1, Number(durationSec.toFixed(1))),
        staticPhaseSeconds: BASELINE_STATIC_SECONDS,
        speakingPhaseSeconds: BASELINE_SPEAKING_SECONDS,
        waitTimeoutSeconds: BASELINE_HYBRID_WAIT_TIMEOUT_SECONDS,
        excludedZones: manualExcludedZones,
      });
      if (!mountedRef.current) return;
      setResult(analysis);
      setStep('result');
    } catch (err) {
      if (!mountedRef.current) return;
      setResult({
        sessionId,
        status: 'failed',
        qualityStatus: 'poor',
        visibleZones: [],
        excludedZones: ['head', 'shoulders', 'torso', 'hands'],
        canRetry: true,
        canContinueWithoutBaseline: true,
        message:
          err instanceof Error
            ? err.message
            : 'No fue posible completar la calibración en este momento. Puedes repetir o continuar sin ella.',
      });
      setStep('result');
    }
  };

  const handleStartRecording = () => {
    const stream = streamRef.current;
    if (!stream || typeof MediaRecorder === 'undefined') {
      setResult({
        sessionId,
        status: 'failed',
        qualityStatus: 'poor',
        canRetry: false,
        canContinueWithoutBaseline: true,
        message: 'Tu navegador no permite grabar el clip de calibración. Puedes continuar con evaluación estándar.',
      });
      setStep('result');
      return;
    }

    chunksRef.current = [];
    stopReasonRef.current = 'finish';
    setElapsedSec(0);
    setResult(null);

    const mimeType = pickSupportedRecorderMime();
    const options: MediaRecorderOptions = {
      videoBitsPerSecond: 800_000,
      ...(mimeType ? { mimeType } : {}),
    };

    try {
      const recorder = new MediaRecorder(stream, options);
      recorderRef.current = recorder;

      recorder.ondataavailable = (ev) => {
        if (ev.data && ev.data.size > 0) {
          chunksRef.current.push(ev.data);
        }
      };

      recorder.onstop = () => {
        stopRecordingTimer();
        if (stopReasonRef.current === 'abort' || !mountedRef.current) return;
        const durationSec = Math.max(1, (Date.now() - startedAtRef.current) / 1000);
        const blob = new Blob(chunksRef.current, { type: recorder.mimeType || 'video/webm' });
        chunksRef.current = [];
        void processRecordedBlob(blob, durationSec);
      };

      startedAtRef.current = Date.now();
      recorder.start(1000);
      setStep('recording');

      timerRef.current = setInterval(() => {
        const elapsed = (Date.now() - startedAtRef.current) / 1000;
        setElapsedSec(elapsed);
        if (elapsed >= BASELINE_TOTAL_SECONDS) {
          stopRecordingTimer();
          if (recorderRef.current && recorderRef.current.state !== 'inactive') {
            recorderRef.current.stop();
          }
        }
      }, 200);
    } catch {
      setResult({
        sessionId,
        status: 'failed',
        qualityStatus: 'poor',
        canRetry: true,
        canContinueWithoutBaseline: true,
        message: 'No se pudo iniciar la grabación de calibración. Puedes reintentar o continuar sin ella.',
      });
      setStep('result');
    }
  };

  const handleStopRecordingEarly = () => {
    stopRecordingTimer();
    if (recorderRef.current && recorderRef.current.state !== 'inactive') {
      stopReasonRef.current = 'finish';
      recorderRef.current.stop();
    }
  };

  const handleSkip = async () => {
    if (skipping) return;
    setSkipping(true);
    try {
      await sessionFlowService.skipBaseline(sessionId);
    } catch {
      // No bloquear la entrada a la entrevista por un fallo registrando omisión
    } finally {
      if (mountedRef.current) {
        setSkipping(false);
        stopStream();
        onComplete();
      }
    }
  };

  const handleProceedToInterview = () => {
    stopStream();
    onComplete();
  };

  const handleRetry = () => {
    setResult(null);
    setElapsedSec(0);
    setStep('posture');
  };

  const handleBackToConsent = () => {
    stopStream();
    onBack();
  };

  const handleToggleExcludedGroup = (groupId: BaselinePostureGroupId) => {
    setExcludedGroups((prev) =>
      prev.includes(groupId) ? prev.filter((id) => id !== groupId) : [...prev, groupId],
    );
  };

  const allGroupsExcluded = excludedGroups.length >= BASELINE_POSTURE_GROUPS.length;
  const manualExcludedZoneSet = new Set(resolveExcludedZonesFromGroups(excludedGroups));

  const stage = getBaselineRecordingStage(elapsedSec);
  const showCameraPanel = step === 'prep' || step === 'posture' || step === 'recording';

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="baseline-modal-title"
      style={{
        position: 'fixed',
        inset: 0,
        zIndex: 1200,
        background: 'rgba(15, 23, 42, 0.78)',
        backdropFilter: 'blur(6px)',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        padding: '16px',
        overflowY: 'auto',
      }}
    >
      <div
        className="card"
        style={{
          width: '100%',
          maxWidth: '880px',
          maxHeight: '92vh',
          overflowY: 'auto',
          padding: '24px',
          borderRadius: '14px',
          border: '1px solid var(--line)',
          background: 'var(--panel)',
          boxShadow: '0 24px 60px rgba(0, 0, 0, 0.45)',
        }}
      >
        {/* Cabecera */}
        <div
          style={{
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'flex-start',
            gap: '12px',
            borderBottom: '1px solid var(--line)',
            paddingBottom: '14px',
            marginBottom: '18px',
          }}
        >
          <div>
            <span
              style={{
                display: 'inline-block',
                fontSize: '11px',
                fontWeight: 700,
                textTransform: 'uppercase',
                letterSpacing: '0.06em',
                color: '#db6427',
                background: 'rgba(219, 100, 39, 0.14)',
                border: '1px solid rgba(219, 100, 39, 0.35)',
                padding: '2px 8px',
                borderRadius: '6px',
                marginBottom: '6px',
              }}
            >
              Calibración corporal personalizada · VISUM
            </span>
            <h2 id="baseline-modal-title" style={{ margin: 0, fontSize: '20px', lineHeight: 1.3 }}>
              {step === 'prep' && '1. Prepárate para comenzar'}
              {step === 'posture' && '2. Encuentra tu postura de referencia'}
              {step === 'recording' && '3. Registra tu línea base'}
              {step === 'analyzing' && 'Analizando tu postura de referencia…'}
              {step === 'result' &&
                (result?.status === 'ready'
                  ? '4. Tu referencia corporal está registrada'
                  : result?.status === 'pending'
                  ? 'Referencia en proceso'
                  : 'Revisa el encuadre o continúa')}
            </h2>
          </div>

          <div style={{ fontSize: '12px', color: 'var(--muted)', fontWeight: 600, whiteSpace: 'nowrap' }}>
            {step === 'prep' && 'Paso 1 de 4'}
            {step === 'posture' && 'Paso 2 de 4'}
            {step === 'recording' && 'Paso 3 de 4'}
            {(step === 'analyzing' || step === 'result') && 'Paso 4 de 4'}
          </div>
        </div>

        {/* Cuerpo principal con cámara (Pasos 1, 2 y 3) */}
        {showCameraPanel && (
          <div
            style={{
              display: 'grid',
              gridTemplateColumns: 'repeat(auto-fit, minmax(290px, 1fr))',
              gap: '18px',
              alignItems: 'start',
            }}
          >
            {/* Columna izquierda: Vista previa de cámara en vivo */}
            <div>
              <div
                style={{
                  position: 'relative',
                  width: '100%',
                  aspectRatio: '16 / 10',
                  borderRadius: '10px',
                  overflow: 'hidden',
                  background: '#0f172a',
                  border:
                    step === 'recording'
                      ? '2px solid #ef4444'
                      : '1px solid var(--line)',
                }}
              >
                <video
                  ref={videoRef}
                  autoPlay
                  playsInline
                  muted
                  style={{
                    width: '100%',
                    height: '100%',
                    objectFit: 'cover',
                    transform: 'scaleX(-1)',
                    display: cameraReady ? 'block' : 'none',
                  }}
                />
                {!cameraReady && (
                  <div
                    style={{
                      position: 'absolute',
                      inset: 0,
                      display: 'flex',
                      alignItems: 'center',
                      justifyContent: 'center',
                      padding: '16px',
                      textAlign: 'center',
                      fontSize: '13px',
                      color: '#cbd5e1',
                    }}
                  >
                    {cameraError || 'Activando cámara para calibración…'}
                  </div>
                )}

                {step === 'recording' && (
                  <div
                    style={{
                      position: 'absolute',
                      top: '10px',
                      left: '10px',
                      background: 'rgba(220, 38, 38, 0.9)',
                      color: '#fff',
                      padding: '4px 10px',
                      borderRadius: '999px',
                      fontSize: '11.5px',
                      fontWeight: 700,
                      display: 'flex',
                      alignItems: 'center',
                      gap: '6px',
                    }}
                  >
                    <span
                      style={{
                        width: '8px',
                        height: '8px',
                        borderRadius: '50%',
                        background: '#fff',
                      }}
                    />
                    GRABANDO · {stage.remainingTotalSec} s
                  </div>
                )}
              </div>

              {step === 'recording' && (
                <div style={{ marginTop: '10px' }}>
                  <div
                    style={{
                      height: '8px',
                      borderRadius: '999px',
                      background: 'var(--soft)',
                      overflow: 'hidden',
                      border: '1px solid var(--line)',
                    }}
                  >
                    <div
                      style={{
                        width: `${stage.progressPct}%`,
                        height: '100%',
                        background: stage.phase === 'static' ? '#38bdf8' : '#10b981',
                        transition: 'width 0.2s linear',
                      }}
                    />
                  </div>
                  <div
                    style={{
                      display: 'flex',
                      justifyContent: 'space-between',
                      fontSize: '11.5px',
                      color: 'var(--muted)',
                      marginTop: '6px',
                    }}
                  >
                    <span>{stage.headline}</span>
                    <span>{Math.min(BASELINE_TOTAL_SECONDS, Math.floor(elapsedSec))} / {BASELINE_TOTAL_SECONDS} s</span>
                  </div>
                </div>
              )}

              <p style={{ fontSize: '11.5px', color: 'var(--muted)', marginTop: '8px', lineHeight: 1.45 }}>
                Este clip breve solo sirve para medir tu referencia postural y se elimina automáticamente al terminar el cálculo.
              </p>
            </div>

            {/* Columna derecha: Guía VISUM + Foto de referencia */}
            <div style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
              {step === 'prep' && (
                <>
                  <p style={{ margin: 0, fontSize: '13.5px', lineHeight: 1.55, color: 'var(--ink)' }}>
                    “Antes de entrenar, ajustaremos la cámara, el sonido y tu postura. Así podremos comparar tus ejercicios con tu propia forma de comunicar, respetando tus características físicas y tu estilo natural.”
                  </p>
                  <div
                    style={{
                      display: 'grid',
                      gridTemplateColumns: '112px 1fr',
                      gap: '12px',
                      alignItems: 'center',
                      background: 'var(--soft)',
                      border: '1px solid var(--line)',
                      borderRadius: '10px',
                      padding: '12px',
                    }}
                  >
                    {/* eslint-disable-next-line @next/next/no-img-element */}
                    <img
                      src="/posture-baseline-reference.jpg"
                      alt="Referencia visual de postura inicial frente a cámara"
                      style={{
                        width: '112px',
                        height: '140px',
                        objectFit: 'cover',
                        borderRadius: '8px',
                        border: '1px solid var(--line)',
                      }}
                    />
                    <div style={{ fontSize: '12.5px', lineHeight: 1.5, color: 'var(--ink)' }}>
                      <div style={{ fontWeight: 700, marginBottom: '4px', fontSize: '12px', color: '#db6427' }}>
                        Encuadre sugerido
                      </div>
                      Ubica la cámara a la altura aproximada de los ojos, con el rostro y al menos hombros y torso visibles. Siéntate o ponte de pie en una posición estable y cómoda, y <strong>evita cambiar el ángulo o la distancia</strong> durante la sesión.
                    </div>
                  </div>
                </>
              )}

              {step === 'posture' && (
                <>
                  <p style={{ margin: 0, fontSize: '12px', color: 'var(--muted)', lineHeight: 1.45 }}>
                    Si lo prefieres por el tipo de entrevista, el ángulo de tu cámara o por comodidad y accesibilidad, puedes marcar qué zonas excluir de tu línea base:
                  </p>
                  <div
                    style={{
                      display: 'flex',
                      flexDirection: 'column',
                      gap: '8px',
                      fontSize: '12.5px',
                      lineHeight: 1.5,
                      color: 'var(--ink)',
                    }}
                  >
                    {BASELINE_POSTURE_GROUPS.map((group) => {
                      const isExcluded = excludedGroups.includes(group.id);
                      return (
                        <div
                          key={group.id}
                          style={{
                            background: isExcluded ? 'rgba(245, 158, 11, 0.06)' : 'var(--soft)',
                            padding: '10px 12px',
                            borderRadius: '8px',
                            border: isExcluded
                              ? '1px dashed rgba(245, 158, 11, 0.5)'
                              : '1px solid var(--line)',
                            opacity: isExcluded ? 0.8 : 1,
                            transition: 'opacity 0.15s ease, border-color 0.15s ease',
                          }}
                        >
                          <div
                            style={{
                              display: 'flex',
                              justifyContent: 'space-between',
                              alignItems: 'center',
                              gap: '10px',
                              flexWrap: 'wrap',
                              marginBottom: '4px',
                            }}
                          >
                            <strong>{group.title}</strong>
                            <label
                              style={{
                                display: 'inline-flex',
                                alignItems: 'center',
                                gap: '6px',
                                fontSize: '11.5px',
                                fontWeight: 600,
                                color: isExcluded ? '#f59e0b' : 'var(--muted)',
                                cursor: 'pointer',
                                userSelect: 'none',
                              }}
                            >
                              <input
                                type="checkbox"
                                checked={isExcluded}
                                onChange={() => handleToggleExcludedGroup(group.id)}
                                style={{
                                  width: '14px',
                                  height: '14px',
                                  accentColor: '#f59e0b',
                                  cursor: 'pointer',
                                }}
                              />
                              <span>{isExcluded ? 'Excluido de la línea base' : 'Excluir de la línea base'}</span>
                            </label>
                          </div>
                          <div style={{ color: isExcluded ? 'var(--muted)' : 'var(--ink)' }}>
                            {group.description}
                          </div>
                        </div>
                      );
                    })}
                  </div>

                  {allGroupsExcluded ? (
                    <div
                      role="status"
                      style={{
                        background: 'rgba(245, 158, 11, 0.1)',
                        border: '1px solid rgba(245, 158, 11, 0.35)',
                        borderRadius: '8px',
                        padding: '10px 12px',
                        fontSize: '12.5px',
                        lineHeight: 1.45,
                        color: 'var(--ink)',
                      }}
                    >
                      Marcaste todas las zonas como excluidas. Deja al menos una activa para registrar tu referencia o usa <strong>“Omitir calibración por hoy”</strong>.
                    </div>
                  ) : (
                    <div
                      style={{
                        background: 'rgba(56, 189, 248, 0.08)',
                        border: '1px solid rgba(56, 189, 248, 0.3)',
                        borderRadius: '8px',
                        padding: '10px 12px',
                        fontSize: '12.5px',
                        lineHeight: 1.45,
                      }}
                    >
                      <strong>Siguiente paso (~{BASELINE_TOTAL_SECONDS} s):</strong> mantén esta posición por {BASELINE_STATIC_SECONDS} segundos y luego responde con naturalidad durante {BASELINE_SPEAKING_SECONDS} segundos:
                      <div style={{ fontWeight: 700, marginTop: '4px', color: 'var(--ink)' }}>
                        “{BASELINE_PROMPT_QUESTION}”
                      </div>
                    </div>
                  )}
                </>
              )}

              {step === 'recording' && (
                <div style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
                  <div
                    style={{
                      padding: '14px',
                      borderRadius: '10px',
                      background:
                        stage.phase === 'static'
                          ? 'rgba(56, 189, 248, 0.12)'
                          : 'rgba(16, 185, 129, 0.12)',
                      border:
                        stage.phase === 'static'
                          ? '1px solid rgba(56, 189, 248, 0.4)'
                          : '1px solid rgba(16, 185, 129, 0.45)',
                    }}
                  >
                    <div
                      style={{
                        fontSize: '11.5px',
                        fontWeight: 700,
                        textTransform: 'uppercase',
                        letterSpacing: '0.05em',
                        color: stage.phase === 'static' ? '#38bdf8' : '#10b981',
                        marginBottom: '6px',
                      }}
                    >
                      {stage.headline}
                    </div>
                    {stage.phase === 'static' ? (
                      <p style={{ margin: 0, fontSize: '14px', lineHeight: 1.5, fontWeight: 600 }}>
                        {stage.instruction}
                      </p>
                    ) : (
                      <>
                        <p style={{ margin: '0 0 8px', fontSize: '16px', lineHeight: 1.4, fontWeight: 700, color: 'var(--ink)' }}>
                          “{BASELINE_PROMPT_QUESTION}”
                        </p>
                        <p style={{ margin: 0, fontSize: '13px', color: 'var(--muted)' }}>
                          {stage.instruction}
                        </p>
                      </>
                    )}
                  </div>

                  <p style={{ margin: 0, fontSize: '12px', color: 'var(--muted)', lineHeight: 1.45 }}>
                    No necesitas permanecer inmóvil: muévete y gesticula como lo haces normalmente al explicar una idea.
                  </p>
                </div>
              )}
            </div>
          </div>
        )}

        {/* Paso 4a: Analizando */}
        {step === 'analyzing' && (
          <div style={{ textAlign: 'center', padding: '36px 16px' }}>
            <div style={{ fontSize: '34px', marginBottom: '12px' }}>⏳</div>
            <p style={{ fontSize: '15px', fontWeight: 600, margin: '0 0 8px' }}>
              {statusLabel || 'Analizando tu postura de referencia…'}
            </p>
            <p style={{ fontSize: '12.5px', color: 'var(--muted)', margin: 0 }}>
              Esto suele tomar unos segundos. Si el servicio demora en iniciar, podrás avanzar igualmente a tu entrevista.
            </p>
          </div>
        )}

        {/* Paso 4b: Resultado (Ready / Pending híbrido / Failed) */}
        {step === 'result' && result && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: '14px' }}>
            <div
              style={{
                padding: '14px 16px',
                borderRadius: '10px',
                background:
                  result.status === 'ready'
                    ? 'rgba(16, 185, 129, 0.1)'
                    : result.status === 'pending'
                    ? 'rgba(56, 189, 248, 0.1)'
                    : 'rgba(245, 158, 11, 0.1)',
                border:
                  result.status === 'ready'
                    ? '1px solid rgba(16, 185, 129, 0.35)'
                    : result.status === 'pending'
                    ? '1px solid rgba(56, 189, 248, 0.35)'
                    : '1px solid rgba(245, 158, 11, 0.35)',
                fontSize: '13.5px',
                lineHeight: 1.55,
              }}
            >
              {result.message ||
                (result.status === 'ready'
                  ? 'Tu referencia corporal está registrada. Durante los ejercicios, VoxReady analizará cambios relevantes respecto de esta postura inicial y te entregará recomendaciones para comunicar con mayor claridad y presencia. Puedes moverte y gesticular naturalmente.'
                  : 'Puedes iniciar tu entrevista ahora.')}
            </div>

            {result.status === 'ready' && (
              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: '12px' }}>
                <div style={{ background: 'var(--soft)', padding: '12px', borderRadius: '8px', border: '1px solid var(--line)' }}>
                  <div style={{ fontSize: '11.5px', fontWeight: 700, color: '#10b981', marginBottom: '6px' }}>
                    ✓ Zonas calibradas
                  </div>
                  <div style={{ display: 'flex', flexWrap: 'wrap', gap: '6px' }}>
                    {(result.visibleZones || []).map((z) => (
                      <span
                        key={z}
                        style={{
                          fontSize: '12px',
                          padding: '3px 9px',
                          borderRadius: '999px',
                          background: 'rgba(16, 185, 129, 0.14)',
                          border: '1px solid rgba(16, 185, 129, 0.3)',
                          color: 'var(--ink)',
                        }}
                      >
                        {formatBaselineZoneLabel(z)}
                      </span>
                    ))}
                  </div>
                </div>

                {(result.excludedZones || []).length > 0 && (
                  <div style={{ background: 'var(--soft)', padding: '12px', borderRadius: '8px', border: '1px solid var(--line)' }}>
                    <div style={{ fontSize: '11.5px', fontWeight: 700, color: '#f59e0b', marginBottom: '6px' }}>
                      Zonas excluidas sin penalización
                    </div>
                    <div style={{ display: 'flex', flexWrap: 'wrap', gap: '6px' }}>
                      {(result.excludedZones || []).map((z) => (
                        <span
                          key={z}
                          style={{
                            fontSize: '12px',
                            padding: '3px 9px',
                            borderRadius: '999px',
                            background: 'rgba(245, 158, 11, 0.12)',
                            border: '1px solid rgba(245, 158, 11, 0.3)',
                            color: 'var(--ink)',
                          }}
                        >
                          {formatBaselineZoneLabel(z)}
                          {manualExcludedZoneSet.has(z) ? ' (por tu elección)' : ' (por encuadre)'}
                        </span>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            )}

            <p style={{ margin: 0, fontSize: '12px', color: 'var(--muted)' }}>
              Si la postura te resultó incómoda o quieres mejorar el encuadre, puedes reajustar la cámara y registrar una nueva referencia antes de comenzar.
            </p>
          </div>
        )}

        {/* Pie de acciones */}
        <div
          style={{
            marginTop: '20px',
            paddingTop: '14px',
            borderTop: '1px solid var(--line)',
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'center',
            flexWrap: 'wrap',
            gap: '10px',
          }}
        >
          <div style={{ display: 'flex', gap: '8px', alignItems: 'center', flexWrap: 'wrap' }}>
            {step === 'prep' && (
              <button type="button" className="btn ghost" onClick={handleBackToConsent}>
                ← Volver
              </button>
            )}
            {step === 'posture' && (
              <button type="button" className="btn ghost" onClick={() => setStep('prep')}>
                ← Atrás
              </button>
            )}
            {(step === 'prep' || step === 'posture') && (
              <button
                type="button"
                className="btn ghost"
                onClick={handleSkip}
                disabled={skipping}
                style={{ fontSize: '12px', color: 'var(--muted)' }}
              >
                {skipping ? 'Omitiendo…' : 'Omitir calibración por hoy'}
              </button>
            )}
            {step === 'result' && result?.status !== 'pending' && result?.canRetry !== false && (
              <button type="button" className="btn" onClick={handleRetry}>
                Ajustar cámara y repetir
              </button>
            )}
          </div>

          <div style={{ display: 'flex', gap: '10px', alignItems: 'center' }}>
            {step === 'prep' && (
              <button
                type="button"
                className="btn pri"
                onClick={() => setStep('posture')}
                disabled={!cameraReady && !cameraError}
              >
                Continuar a postura →
              </button>
            )}
            {step === 'posture' && (
              <button
                type="button"
                className="btn pri"
                onClick={handleStartRecording}
                disabled={!cameraReady || allGroupsExcluded}
              >
                Iniciar registro (~{BASELINE_TOTAL_SECONDS} s)
              </button>
            )}
            {step === 'recording' && (
              <button
                type="button"
                className={`btn ${stage.canFinishEarly ? 'pri' : 'ghost'}`}
                onClick={handleStopRecordingEarly}
                disabled={!stage.canFinishEarly}
                title={
                  stage.canFinishEarly
                    ? 'Finalizar grabación y analizar referencia'
                    : 'Habla unos segundos más para capturar una referencia estable'
                }
              >
                {stage.canFinishEarly ? 'Terminar y analizar →' : `Espera unos segundos… (${stage.remainingTotalSec} s)`}
              </button>
            )}
            {step === 'result' && (
              <button
                type="button"
                className="btn pri"
                onClick={
                  result?.status === 'failed'
                    ? handleSkip
                    : handleProceedToInterview
                }
                disabled={skipping}
              >
                {result?.status === 'failed'
                  ? 'Continuar sin calibración →'
                  : 'Iniciar entrevista →'}
              </button>
            )}
          </div>
        </div>
      </div>
    </div>
  );
};
