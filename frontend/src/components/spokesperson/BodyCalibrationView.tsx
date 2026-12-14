'use client';

import React, { useCallback, useEffect, useRef, useState } from 'react';
import { sessionFlowService, type SessionSetup } from '../../services/sessionFlowService';
import { bodyEvaluationFeedback } from '../../services/bodyPreparationFeedback';
import { ApiError } from '../../services/apiClient';
import { bodyCalibrationService as service, type BodyEvaluation, type BodySelection, type BodyZone, type CapturePurpose, type CurrentBodyReference } from '../../services/bodyCalibrationService';
import { BODY_SPEECH_TEXT, captureBodySamples, captureWait, readBodyFrame, type BodyCaptureProgress } from '../../services/bodyCapture';
import styles from './BodyCalibrationView.module.css';

interface Props { setup: SessionSetup; onBegin: () => void; onCancel: () => void; onReviewConsent?: (setup: SessionSetup) => void }
type Evaluation = BodyEvaluation & { action: 'create_and_bind' | 'reuse' };

export function BodyCalibrationView(props: Props) {
  return <BodyPreparation key={props.setup.sessionId} {...props} />;
}

function BodyPreparation({ setup, onBegin, onCancel, onReviewConsent }: Props) {
  const [current, setCurrent] = useState<CurrentBodyReference>({ reference: null, activeRevision: 0 });
  const [loaded, setLoaded] = useState(false);
  const [referenceLoaded, setReferenceLoaded] = useState(false);
  const [sameContext, setSameContext] = useState(false);
  const [newCamera, setNewCamera] = useState(false);
  const [cameras, setCameras] = useState<MediaDeviceInfo[]>([]);
  const [cameraId, setCameraId] = useState(() => {
    try { return localStorage.getItem('voxready_selected_camera') || ''; } catch { return ''; }
  });
  const [retry, setRetry] = useState(0);
  const [busy, setBusy] = useState(true);
  const [cameraActive, setCameraActive] = useState(false);
  const [accepted, setAccepted] = useState(false);
  const [excluded, setExcluded] = useState<BodyZone[]>([]);
  const [evaluation, setEvaluation] = useState<Evaluation | null>(null);
  const [fixed, setFixed] = useState(false);
  const [confirmPending, setConfirmPending] = useState(false);
  const [stage, setStage] = useState<'idle' | 'countdown' | 'capturing' | 'processing'>('idle');
  const [countdown, setCountdown] = useState(3);
  const [progress, setProgress] = useState<BodyCaptureProgress | null>(null);
  const [error, setError] = useState('');
  const video = useRef<HTMLVideoElement>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const stream = useRef<MediaStream | null>(null);
  const mounted = useRef(false);
  const operation = useRef<AbortController | null>(null);
  const pending = useRef(false);
  const confirmation = useRef<{ selection: BodySelection; key: string } | null>(null);
  const enabled = setup.bodyCalibration?.enabled === true && setup.bodyCalibration.contractVersion === 'body-reference-v1';

  const releaseCamera = useCallback(() => {
    stream.current?.getTracks().forEach(track => track.stop());
    stream.current = null;
    if (video.current) video.current.srcObject = null;
  }, []);

  const activateCamera = useCallback(async (signal: AbortSignal, selectedId?: string) => {
    if (stream.current?.getVideoTracks().some(track => track.readyState === 'live')) return;
    let cameraId = selectedId;
    if (cameraId === undefined) {
      try { cameraId = localStorage.getItem('voxready_selected_camera') || ''; } catch { cameraId = ''; }
    }
    const acquired = await navigator.mediaDevices.getUserMedia({
      audio: false, video: { width: { ideal: 1280 }, height: { ideal: 720 }, ...(cameraId ? { deviceId: { exact: cameraId } } : {}) },
    });
    if (signal.aborted || !mounted.current) { acquired.getTracks().forEach(track => track.stop()); return; }
    stream.current = acquired;
    acquired.getVideoTracks().forEach(track => track.addEventListener('ended', () => {
      if (!mounted.current || stream.current !== acquired) return;
      releaseCamera(); setCameraActive(false);
      if (confirmation.current) return;
      operation.current?.abort(); pending.current = false;
      setBusy(false); setStage('idle'); setProgress(null); setEvaluation(null); setSameContext(false);
      setError('La cámara se desconectó. Conéctala o selecciona otra y repite la captura.');
    }, { once: true }));
    if (!video.current) { releaseCamera(); return; }
    video.current.srcObject = acquired;
    try {
      await video.current.play();
      if (!signal.aborted && mounted.current) {
        setCameraActive(true);
        const devices = await navigator.mediaDevices.enumerateDevices();
        if (!signal.aborted && mounted.current) setCameras(devices.filter(device => device.kind === 'videoinput'));
      }
      else if (stream.current === acquired) releaseCamera();
    } catch (cause) { if (stream.current === acquired) releaseCamera(); throw cause; }
  }, [releaseCamera]);

  useEffect(() => {
    mounted.current = true;
    heading.current?.focus();
    const controller = new AbortController();
    operation.current = controller;
    pending.current = true;
    async function initialize() {
      try {
        if (!enabled) throw new Error('La preparación corporal de esta sesión no está disponible. Vuelve al catálogo e inténtalo más tarde.');
        const binding = await service.binding(setup.sessionId, controller.signal);
        if (controller.signal.aborted) return;
        if (binding.bindingStatus === 'fixed') { setFixed(true); setLoaded(true); setError(''); return; }
        setLoaded(true);
        const reference = await service.current(controller.signal);
        if (controller.signal.aborted) return;
        setCurrent(reference); setReferenceLoaded(true); setError('');
        await activateCamera(controller.signal);
      } catch (cause) {
        if (!controller.signal.aborted) setError(cause instanceof Error ? cause.message : 'No se pudo preparar la cámara.');
      } finally {
        if (!controller.signal.aborted) { pending.current = false; setBusy(false); }
      }
    }
    void initialize();
    const interrupt = () => { operation.current?.abort(); releaseCamera(); };
    const resume = (event: PageTransitionEvent) => { if (event.persisted) { setBusy(true); setRetry(value => value + 1); } };
    window.addEventListener('pagehide', interrupt);
    window.addEventListener('pageshow', resume);
    return () => {
      mounted.current = false; controller.abort(); operation.current?.abort(); releaseCamera();
      window.removeEventListener('pagehide', interrupt);
      window.removeEventListener('pageshow', resume);
    };
  }, [setup.sessionId, enabled, retry, activateCamera, releaseCamera]);

  const ready = fixed || Boolean(evaluation?.evaluationReceipt) || confirmPending;
  const capturing = stage !== 'idle';
  const speaking = stage === 'capturing' && progress?.phase === 'speaking';

  function startOperation() {
    if (pending.current || !mounted.current) return null;
    const controller = new AbortController();
    operation.current = controller; pending.current = true; setBusy(true); setError('');
    return controller;
  }
  function finishOperation(controller: AbortController) {
    if (mounted.current && operation.current === controller && !controller.signal.aborted) {
      pending.current = false; setBusy(false); setStage('idle'); setProgress(null);
    }
  }
  async function handleFailure(cause: unknown, controller: AbortController) {
    if (controller.signal.aborted) return;
    const detail = cause instanceof ApiError ? cause.problem.detail as unknown : null;
    const code = cause instanceof ApiError ? cause.problem.code || (detail && typeof detail === 'object' && 'code' in detail ? String(detail.code) : '') : '';
    if (code === 'CONSENT_REQUIRED') {
      setAccepted(false); setEvaluation(null); confirmation.current = null; setConfirmPending(false);
      try {
        const refreshed = await sessionFlowService.getSession(setup.sessionId, controller.signal);
        if (controller.signal.aborted) return;
        if (onReviewConsent) { releaseCamera(); onReviewConsent(refreshed); return; }
      } catch { /* Keep a clear recovery instruction if the policy cannot be refreshed. */ }
      if (!controller.signal.aborted) setError('Las condiciones cambiaron. Cancela y vuelve a la comprobación técnica para revisarlas.');
      return;
    }
    setError(cause instanceof Error ? cause.message : 'No se pudo completar la preparación.');
  }
  async function changeCamera(selectedId: string) {
    stopCapture(); setCameraId(selectedId); setNewCamera(true); setSameContext(false);
    try { localStorage.setItem('voxready_selected_camera', selectedId); } catch { /* Only browser preference. */ }
    const controller = startOperation(); if (!controller) return;
    try { await activateCamera(controller.signal, selectedId); }
    catch (cause) { await handleFailure(cause, controller); }
    finally { finishOperation(controller); }
  }
  async function capture(purpose: CapturePurpose) {
    const controller = startOperation();
    if (!controller) return;
    let samples: Awaited<ReturnType<typeof captureBodySamples>> = [];
    try {
      if (!accepted) throw new Error('Acepta el aviso de procesamiento antes de continuar.');
      if (purpose === 'recheck' && !sameContext) throw new Error('Confirma que sigues sentado con la misma cámara y disposición, o vuelve a registrar tu postura.');
      if (excluded.length === 3) throw new Error('Deja al menos una zona disponible o continúa sin evaluación corporal.');
      setEvaluation(null); confirmation.current = null; setConfirmPending(false);
      await service.consent(setup.sessionId, setup.retentionPolicy.version, setup.bodyCalibration!.noticeVersion, controller.signal);
      if (controller.signal.aborted) return;
      await activateCamera(controller.signal, cameraId);
      if (controller.signal.aborted) return;
      setStage('countdown');
      for (let seconds = 3; seconds > 0; seconds--) {
        setCountdown(seconds); await captureWait(1000, controller.signal);
      }
      setStage('capturing');
      samples = await captureBodySamples({ purpose, signal: controller.signal,
        frame: () => readBodyFrame(video.current!), onProgress: setProgress });
      if (controller.signal.aborted) return;
      setStage('processing'); releaseCamera(); setCameraActive(false);
      const result = await service.evaluate(setup.sessionId, purpose, [...excluded], samples, current.reference?.id, controller.signal);
      if (controller.signal.aborted) return;
      if (result.status === 'unavailable' || !result.evaluationReceipt) throw new Error(bodyEvaluationFeedback(result));
      setEvaluation({ ...result, action: purpose === 'calibration' ? 'create_and_bind' : 'reuse' });
    } catch (cause) {
      await handleFailure(cause, controller);
    } finally {
      samples.length = 0;
      if (operation.current === controller) { releaseCamera(); if (mounted.current) setCameraActive(false); }
      finishOperation(controller);
    }
  }

  function stopCapture() {
    operation.current?.abort(); releaseCamera(); pending.current = false;
    setCameraActive(false); setBusy(false); setStage('idle'); setProgress(null); setEvaluation(null); setError('');
  }
  async function begin(skip = false) {
    const controller = startOperation();
    if (!controller) return;
    releaseCamera(); setCameraActive(false);
    try {
      if (!fixed) {
        if (!confirmation.current) {
          if (!accepted) throw new Error('Acepta el aviso de procesamiento antes de continuar.');
          if (skip) {
            await service.consent(setup.sessionId, setup.retentionPolicy.version, setup.bodyCalibration!.noticeVersion, controller.signal);
            if (controller.signal.aborted) return;
          }
          if (!skip && !evaluation?.evaluationReceipt) throw new Error('Comprueba tu postura antes de continuar.');
          confirmation.current = { key: crypto.randomUUID(), selection: skip ? { action: 'unavailable', reason: 'user_skipped' } : {
            action: evaluation!.action, evaluationReceipt: evaluation!.evaluationReceipt!, expectedActiveRevision: current.activeRevision,
          } };
          setConfirmPending(true);
        }
        const result = await service.confirm(setup.sessionId, confirmation.current.selection, confirmation.current.key, controller.signal);
        if (controller.signal.aborted) return;
        if (result.bindingStatus !== 'fixed') throw new Error('No se pudo confirmar la preparación. Vuelve a intentarlo.');
        setFixed(true);
      }
      if (!controller.signal.aborted) { releaseCamera(); onBegin(); }
    } catch (cause) {
      if (controller.signal.aborted) return;
      const code = cause instanceof ApiError ? cause.problem.code : undefined;
      if (code === 'BODY_REFERENCE_LOCKED') {
        try {
          const binding = await service.binding(setup.sessionId, controller.signal);
          if (!controller.signal.aborted && binding.bindingStatus === 'fixed') { setFixed(true); confirmation.current = null; setConfirmPending(false); return; }
        } catch { /* Keep the original error available for retry. */ }
      }
      if (['EVALUATION_EXPIRED', 'BODY_RECEIPT_INVALID', 'ACTIVE_REFERENCE_CHANGED', 'BODY_RECHECK_REQUIRED'].includes(code ?? '')) {
        confirmation.current = null; setConfirmPending(false); setEvaluation(null);
        setReferenceLoaded(false); setSameContext(false);
        try {
          const reference = await service.current(controller.signal);
          if (!controller.signal.aborted) { setCurrent(reference); setReferenceLoaded(true); }
        } catch { /* Retry remains available. */ }
      }
      await handleFailure(cause, controller);
    } finally { finishOperation(controller); }
  }

  const reuse = Boolean(current.reference) && !newCamera;
  let title = reuse ? 'Comprueba tu postura' : 'Encuentra una posición cómoda';
  let instruction = reuse ? 'Mantén la misma cámara y posición: 10 segundos cómodo y 15 hablando.' : 'Relaja los hombros y mira hacia la cámara: 10 segundos cómodo y 25 hablando.';
  if (stage === 'countdown') { title = 'Encuentra una posición cómoda'; instruction = 'Comenzaremos enseguida.'; }
  if (stage === 'capturing') {
    title = speaking ? 'Habla con naturalidad · Paso 2 de 2' : 'Tu postura cómoda · Paso 1 de 2';
    instruction = speaking ? 'Lee o explica el siguiente texto a tu ritmo.' : 'Respira con naturalidad y mantén una posición cómoda.';
  }
  if (stage === 'processing') { title = 'Comprobando tu postura'; instruction = 'Calculando las medidas y su calidad…'; }
  if (ready) { title = 'Tu preparación está lista'; instruction = evaluation ? bodyEvaluationFeedback(evaluation) : 'Ya puedes continuar con el escenario.'; }

  return <section className={styles.preparation} aria-label="Preparación corporal">
    <h1 ref={heading} tabIndex={-1}>Prepara tu postura</h1>
    <p className={styles.intro}>Siéntate cómodo y coloca la cámara a la altura de tus ojos.</p>
    <div className={styles.grid}>
      <div className={styles.cameraCard}>
        <div className={styles.camera}>
          <video ref={video} autoPlay muted playsInline aria-label="Vista previa de tu cámara" />
          {!cameraActive && <div className={styles.empty}><strong>Tu cámara, en grande</strong>Deja visibles el rostro, los hombros y el torso que puedas mostrar cómodamente.</div>}
          <span className={styles.cameraState}>{cameraActive ? 'Cámara activa' : 'Cámara apagada'}</span>
        </div>
        <div className={styles.cameraFoot}><p>Puedes adaptar las indicaciones a tu comodidad y moverte de forma natural.</p>
          {!ready && <button type="button" className={styles.cameraButton} disabled={busy || !loaded} onClick={async () => {
            const controller = startOperation(); if (!controller) return;
            try { await activateCamera(controller.signal, cameraId); } catch { if (!controller.signal.aborted) setError('No se pudo activar la cámara seleccionada. Revisa los permisos o selecciona otra cámara.'); }
            finally { finishOperation(controller); }
          }}>{cameraActive ? 'Cámara activada' : 'Activar cámara'}</button>}
        </div>
        {!fixed && <label className={styles.cameraSelect}>Cámara<select aria-label="Cámara" value={cameraId} disabled={confirmPending || (busy && !capturing)} onChange={event => void changeCamera(event.target.value)}>
          <option value="">Cámara predeterminada</option>
          {cameraId && !cameras.some(device => device.deviceId === cameraId) && <option value={cameraId}>Cámara seleccionada</option>}
          {cameras.map((device, index) => <option key={device.deviceId} value={device.deviceId}>{device.label || `Cámara ${index + 1}`}</option>)}
        </select></label>}
      </div>
      <div className={styles.card} aria-busy={busy}>
        <div className={styles.step}><h2>{title}</h2><span className={styles.clock} aria-hidden="true">{stage === 'countdown' ? countdown : stage === 'capturing' ? progress?.remaining : ''}</span></div>
        <p role="status" aria-live="polite" className={speaking ? styles.centered : undefined}>{!loaded && !error ? 'Preparando la sesión…' : instruction}</p>
        {speaking && <><p className={styles.speech}>{BODY_SPEECH_TEXT}</p><p className={styles.gesture}>Puedes acompañarte con gestos si te resulta cómodo.</p></>}
        {progress && <progress aria-label="Avance de la captura" max={progress.total} value={progress.elapsed} />}
        {!ready && !capturing && loaded && <>
          <label className={styles.consent}><input type="checkbox" checked={accepted} disabled={busy} onChange={event => setAccepted(event.target.checked)} />Acepto procesar las imágenes para guardar mis medidas corporales. Las imágenes se descartan al terminar.</label>
          {reuse && <label className={styles.consent}><input type="checkbox" checked={sameContext} disabled={busy} onChange={event => setSameContext(event.target.checked)} />Sigo sentado, con la misma cámara y una disposición similar.</label>}
          <fieldset className={styles.exclusions} disabled={busy}><legend>Si prefieres excluir una zona</legend>
            {(['head', 'shoulders', 'torso'] as const).map((zone, index) => <label key={zone}><input type="checkbox" checked={excluded.includes(zone)} onChange={event => setExcluded(previous => event.target.checked ? [...previous, zone] : previous.filter(item => item !== zone))} />{['Cabeza', 'Hombros', 'Tronco'][index]}</label>)}
          </fieldset>
        </>}
        <div className={styles.actions}>
          {!ready && !capturing && loaded && <button type="button" className={styles.primary} disabled={busy || !referenceLoaded} onClick={() => void capture(reuse ? 'recheck' : 'calibration')}>{reuse ? 'Comprobar postura · 25 s' : 'Registrar postura · 35 s'}</button>}
          {ready && <button type="button" className={styles.primary} disabled={busy} onClick={() => void begin()}>{busy ? 'Comenzando…' : 'Comenzar escenario'}</button>}
          {!fixed && !capturing && loaded && (current.reference || ready) && !confirmPending && <button type="button" className={styles.secondary} disabled={busy} onClick={() => void capture('calibration')}>Volver a registrar mi postura</button>}
          {capturing && <button type="button" className={styles.secondary} onClick={stopCapture}>Detener</button>}
          {!ready && !capturing && loaded && <button type="button" className={styles.secondary} disabled={busy} onClick={() => void begin(true)}>Continuar sin evaluación corporal</button>}
          {(!loaded || !referenceLoaded) && !fixed && error && enabled && <button type="button" className={styles.secondary} disabled={busy} onClick={() => { setBusy(true); setError(''); setRetry(value => value + 1); }}>Volver a intentar</button>}
          <button type="button" className={styles.cancel} onClick={() => { operation.current?.abort(); releaseCamera(); onCancel(); }}>Cancelar</button>
        </div>
        {error && <p role="alert" className={styles.error}>{error}</p>}
      </div>
    </div>
  </section>;
}
