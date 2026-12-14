import type { BodySample, CapturePurpose } from './bodyCalibrationService';

export const BODY_SPEECH_TEXT = 'Para organizar una tarea en equipo, propongo tres pasos: primero, escuchar las ideas de todos; después, elegir una solución clara; y finalmente, revisar juntos el resultado para aprender y mejorar en el siguiente intento.';
export const bodyCapturePlan = (purpose: CapturePurpose) => ({ comfortableSeconds: 10, totalSeconds: purpose === 'calibration' ? 35 : 25 });

export function captureWait(ms: number, signal: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    if (signal.aborted) { reject(new DOMException('Captura detenida.', 'AbortError')); return; }
    const aborted = () => { clearTimeout(timer); reject(new DOMException('Captura detenida.', 'AbortError')); };
    const timer = setTimeout(() => { signal.removeEventListener('abort', aborted); resolve(); }, Math.max(0, ms));
    signal.addEventListener('abort', aborted, { once: true });
  });
}

export async function readBodyFrame(video: HTMLVideoElement): Promise<string> {
  const stream = video.srcObject as MediaStream | null;
  if (!video.videoWidth || !stream?.getVideoTracks().some(track => track.readyState === 'live')) {
    throw new Error('La cámara dejó de entregar imagen. Vuelve a activarla.');
  }
  const scale = Math.min(1, 640 / Math.max(video.videoWidth, video.videoHeight), Math.sqrt(307200 / (video.videoWidth * video.videoHeight)));
  const canvas = document.createElement('canvas');
  canvas.width = Math.floor(video.videoWidth * scale); canvas.height = Math.floor(video.videoHeight * scale);
  try {
    canvas.getContext('2d')!.drawImage(video, 0, 0, canvas.width, canvas.height);
    const blob = await new Promise<Blob | null>(resolve => canvas.toBlob(resolve, 'image/jpeg', 0.82));
    if (!blob || blob.size > 65536) throw new Error('Reduce el detalle del fondo y vuelve a intentarlo.');
    return await new Promise<string>((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(String(reader.result).split(',')[1]);
      reader.onerror = () => reject(new Error('No se pudo leer la imagen de la cámara.'));
      reader.readAsDataURL(blob);
    });
  } finally { canvas.width = canvas.height = 0; }
}

export interface BodyCaptureProgress { phase: BodySample['phase']; remaining: number; elapsed: number; total: number }
export async function captureBodySamples(options: {
  purpose: CapturePurpose; signal: AbortSignal; frame: () => Promise<string>;
  onProgress: (progress: BodyCaptureProgress) => void;
  now?: () => number; wait?: typeof captureWait; isHidden?: () => boolean;
}): Promise<BodySample[]> {
  const { purpose, signal, frame, onProgress, now = () => performance.now(), wait = captureWait, isHidden = () => document.hidden } = options;
  const { comfortableSeconds, totalSeconds } = bodyCapturePlan(purpose);
  const samples: BodySample[] = [];
  const started = now();
  try {
    for (let index = 0; index < totalSeconds * 2; index++) {
      const target = started + index * 500;
      do { await wait(target - now(), signal); } while (now() < target);
      if (signal.aborted) throw new DOMException('Captura detenida.', 'AbortError');
      if (isHidden()) throw new Error('Mantén esta pestaña visible durante la captura y vuelve a intentarlo.');
      const timestampMs = Math.round(now() - started);
      if (Math.abs(timestampMs - index * 500) > 150) throw new Error('La cámara no mantuvo el ritmo necesario. Cierra otras aplicaciones y repite.');
      const phase = index < comfortableSeconds * 2 ? 'comfortable' : 'speaking';
      onProgress({ phase, remaining: Math.ceil(((phase === 'comfortable' ? comfortableSeconds : totalSeconds) * 1000 - timestampMs) / 1000), elapsed: timestampMs / 1000, total: totalSeconds });
      samples.push({ phase, sequenceNo: index, timestampMs, jpegBase64: await frame() });
    }
    await wait(started + totalSeconds * 1000 - now(), signal);
    if (signal.aborted || isHidden()) throw new Error('La captura se interrumpió. Vuelve a intentarlo.');
    return samples;
  } catch (error) { samples.length = 0; throw error; }
}
