import { ApiError, apiFetch, isAccessError } from './apiClient';
import { getBodyContinuity, getPostureReport, reportScore } from './postureReportModel';
import {
  describeRecordingAvailability,
  recordingUnavailableMessage,
} from './retentionPolicyRules';
import {
  CreateSessionResponse,
  RecordingUrlResponse,
  CoachReport,
  MultimodalAnalysisStep,
  TurnInterval,
  SessionHistoryItem,
  FullVisumReport
} from '../types/api';

export interface AzureReportResponse extends Partial<FullVisumReport> {
  session_id: string;
  status: string;
  message?: string;
  processed_at?: string;
  puntuacion_global?: {
    score_general?: number | null;
    score_comunicacion_verbal?: number | null;
    score_comunicacion_no_verbal?: number | null;
    score_estrategia_crisis?: number | null;
    score_empatia?: number | null;
    areas?: Record<string, number | null>;
  };
}

// Explicit null is authoritative; an absent alias may use a compatible source.
const firstScore = (...values: unknown[]) => reportScore(values.find(value => value !== undefined));
const roundedScore = (...values: unknown[]) => {
  const value = firstScore(...values);
  return value === null ? null : Math.round(value);
};
const textList = (value: unknown): string[] => Array.isArray(value) ? value.filter((item): item is string => typeof item === 'string' && item.trim().length > 0) : [];
const metricText = (value: unknown, suffix = '') => typeof value === 'number' && Number.isFinite(value) ? `${value}${suffix}` : 'no evaluable';
const record = (value: unknown): Record<string, unknown> => value !== null && typeof value === 'object' && !Array.isArray(value)
  ? value as Record<string, unknown> : {};

const DEFAULT_ANALYSIS_STEPS: MultimodalAnalysisStep[] = [
  { id: 'content', label: 'Contenido y coherencia de discurso', status: 'done' },
  { id: 'voice', label: 'Tono de voz y modulación acústica', status: 'done' },
  { id: 'image', label: 'Expresión visual y contacto visual', status: 'done' },
  { id: 'fusion', label: 'Fusión multimodal e índice de empatía', status: 'done' }
];

export interface QuestionMark {
  questionIndex: number;
  startMs: number;
  endMs: number | null;
}

export const sessionService = {
  /**
   * Crea una nueva sesión en el backend
   */
  async createSession(scenarioId: string = 'crisis-voceria-01'): Promise<CreateSessionResponse> {
    const defaultSessId = typeof crypto !== 'undefined' && crypto.randomUUID ? crypto.randomUUID() : `session-${Date.now()}`;
    try {
      const res = await apiFetch<{ session_id?: string; status?: string }>('/api/sessions', {
        method: 'POST',
        body: JSON.stringify({ scenario_id: scenarioId, tenant_id: 'tenant-voxready-dev' })
      });
      return {
        sessionId: res.session_id || defaultSessId,
        status: res.status || 'created',
        scenarioId,
        createdAt: new Date().toISOString()
      };
    } catch {
      return {
        sessionId: defaultSessId,
        status: 'created',
        scenarioId,
        createdAt: new Date().toISOString()
      };
    }
  },

  /**
   * Solicita una URL firmada SAS de Azure Blob Storage para subida directa (Zero-Proxy)
   */
  async getUploadUrl(sessionId: string, _extension: string = 'webm'): Promise<RecordingUrlResponse> {
    void _extension;
    try {
      const res = await apiFetch<{ upload_url: string; blob_name: string }>(
        `/api/sessions/${sessionId}/upload-url`,
        { method: 'POST' }
      );
      return {
        uploadUrl: res.upload_url,
        blobPath: res.blob_name || `recordings/${sessionId}.webm`,
        expiresAt: new Date(Date.now() + 30 * 60 * 1000).toISOString(),
        maxSizeBytes: 524288000
      };
    } catch (err) {
      if (isAccessError(err)) throw err;
      return {
        uploadUrl: `/api/sessions/${sessionId}/upload-url`,
        blobPath: `recordings/${sessionId}.webm`,
        expiresAt: new Date(Date.now() + 30 * 60 * 1000).toISOString(),
        maxSizeBytes: 524288000
      };
    }
  },

  /**
   * Sube el blob de video directamente a Azure Blob Storage con x-ms-blob-type: BlockBlob
   * con seguimiento real de progreso de carga (0% a 100%)
   */
  async uploadDirectToBlob(
    uploadUrl: string,
    videoBlob: Blob,
    onProgress?: (percent: number) => void
  ): Promise<void> {
    return new Promise<void>((resolve, reject) => {
      const xhr = new XMLHttpRequest();
      xhr.open('PUT', uploadUrl, true);
      xhr.setRequestHeader('x-ms-blob-type', 'BlockBlob');
      xhr.setRequestHeader('Content-Type', videoBlob.type || 'video/webm');

      if (xhr.upload && onProgress) {
        onProgress(5);
        xhr.upload.onprogress = (event) => {
          if (event.lengthComputable && event.total > 0) {
            const rawPercent = Math.round((event.loaded / event.total) * 100);
            onProgress(Math.min(rawPercent, 99));
          }
        };
      }

      xhr.onload = () => {
        if (xhr.status >= 200 && xhr.status < 300) {
          if (onProgress) onProgress(100);
          resolve();
        } else {
          reject(new Error(`Error en subida binaria a Blob Storage (${xhr.status}): ${xhr.responseText || xhr.statusText}`));
        }
      };

      xhr.onerror = () => {
        reject(new Error('Fallo de red durante la subida de la grabación.'));
      };

      xhr.ontimeout = () => {
        reject(new Error('Tiempo de espera agotado al subir la grabación.'));
      };

      xhr.send(videoBlob);
    });
  },

  /**
   * Finaliza la sesión y encola el análisis multimodal en Azure Service Bus
   */
  async finishSession(
    sessionId: string,
    blobName: string,
    scenarioId: string = 'crisis-voceria-01',
    tenantId: string = 'tenant-voxready-dev',
    turnsOrMarks: (TurnInterval | QuestionMark)[] = []
  ): Promise<boolean> {
    const finalBlobName = blobName || `recordings/${sessionId}.webm`;
    const formattedTurns: TurnInterval[] = [];
    const questionMarks: QuestionMark[] = [];

    turnsOrMarks.forEach((item, idx: number) => {
      if ('questionIndex' in item) {
        questionMarks.push(item as QuestionMark);
        const start = Math.round(Number(item.startMs) || 0);
        const end = Math.round(
          Number(item.endMs !== null && item.endMs !== undefined ? item.endMs : start + 5000)
        );
        formattedTurns.push({
          questionId: `q-${item.questionIndex + 1}`,
          sequenceNo: idx + 1,
          startOffsetMs: start,
          endOffsetMs: Math.max(end, start + 1000)
        });
      } else {
        formattedTurns.push(item as TurnInterval);
      }
    });

    try {
      await apiFetch(`/api/sessions/${sessionId}/finish`, {
        method: 'POST',
        body: JSON.stringify({
          blobPath: finalBlobName,
          video_blob_name: finalBlobName,
          scenario_id: scenarioId,
          tenant_id: tenantId,
          turns: formattedTurns,
          question_marks: questionMarks.length > 0 ? questionMarks : undefined
        })
      });
      return true;
    } catch (err: unknown) {
      if (isAccessError(err)) throw err;
      console.warn('Finish notification error:', err);
      throw err;
    }
  },

  /**
   * Consulta el progreso del análisis multimodal
   */
  async getAnalysisProgress(sessionId: string): Promise<MultimodalAnalysisStep[]> {
    try {
      const res = await apiFetch<{ status?: string }>(`/api/sessions/${sessionId}/report`);
      if (res && res.status === 'completed') {
        return DEFAULT_ANALYSIS_STEPS;
      }
      return [
        { id: 'content', label: 'Contenido y coherencia de discurso', status: 'done' },
        { id: 'voice', label: 'Tono de voz y modulación acústica', status: 'done' },
        { id: 'image', label: 'Expresión visual y contacto visual', status: 'running' },
        { id: 'fusion', label: 'Fusión multimodal e índice de empatía', status: 'pending' }
      ];
    } catch (error) {
      if (isAccessError(error)) throw error;
      return DEFAULT_ANALYSIS_STEPS;
    }
  },

  /**
   * Consulta el estado y progreso del reporte en Azure, gestionando HTTP 409 como análisis en curso
   */
  async getRawReport(sessionId: string): Promise<AzureReportResponse> {
    try {
      return await apiFetch<AzureReportResponse>(`/api/sessions/${sessionId}/report`);
    } catch (error) {
      const failure = error as { status?: number; problem?: { status?: number } } | null;
      // HTTP 409 Conflict: El análisis continúa ejecutándose en el worker
      if (failure?.status === 409 || failure?.problem?.status === 409) {
        return {
          session_id: sessionId,
          sessionId: sessionId,
          status: 'analyzing',
          message: 'El análisis multimodal está en curso...'
        } as AzureReportResponse;
      }
      throw error;
    }
  },

  /**
   * Obtiene el informe completo enriquecido con análisis de Visum y métricas técnicas detalladas
   */
  async getFullVisumReport(sessionId: string): Promise<FullVisumReport | null> {
    try {
      const raw = await this.getRawReport(sessionId);
      if (raw && (raw.status === 'completed' || raw.overallScore !== undefined)) {
        const full = { ...raw } as FullVisumReport;
        full.overallScore = firstScore(raw.overallScore, raw.puntuacion_global?.score_general);
        full.bodyContinuity = getBodyContinuity(raw);
        const posture = getPostureReport(raw);
        if (posture) {
          full.metrics = { ...full.metrics, vision: { ...full.metrics?.vision,
            shoulderStabilityScore: posture.score, bodySwayStd: null, bodyContinuity: full.bodyContinuity,
          } };
          if (full.metricsSummary) full.metricsSummary = { ...full.metricsSummary, shoulderStabilityScore: posture.score };
          if (full.dialogueTurns) full.dialogueTurns = full.dialogueTurns.map(turn => {
            const measured = turn.visionMetrics;
            return measured?.bodyContinuity ? { ...turn, visionMetrics: { ...measured,
              shoulderStabilityScore: reportScore(measured.bodyContinuity.bodyScore),
            } } : turn;
          });
        }
        full.areaScores = Array.isArray(raw.areaScores) ? raw.areaScores.map(area => ({ ...area, value: reportScore(area.value) }))
          : Object.entries(raw.puntuacion_global?.areas ?? {}).map(([area, value]) => ({ area, value: reportScore(value) }));
        full.narrative = {
          ...raw.narrative,
          strengths: textList(raw.narrative?.strengths), improvements: textList(raw.narrative?.improvements),
          crossSignal: typeof raw.narrative?.crossSignal === 'string' ? raw.narrative.crossSignal : '',
        };
        if (!full.durationSeconds) {
          const d = full.metrics?.audio?.duracionSegundos || full.metricsSummary?.durationSeconds;
          if (d) full.durationSeconds = d;
        }
        return full;
      }
      return null;
    } catch (e) {
      console.warn('Error fetching full visum report:', e);
      return null;
    }
  },

  /**
   * Obtiene el reporte final tipo coach transformando las métricas de Azure
   */
  async getCoachReport(sessionId: string, scenarioName?: string): Promise<CoachReport> {
    try {
      const raw = await this.getRawReport(sessionId);
      if (raw && (raw.status === 'completed' || raw.overallScore !== undefined || raw.puntuacion_global)) {
        const p = raw.puntuacion_global || {};
        const m = raw.metrics || {};
        const v = record(m.vision);
        const a = record(m.audio);
        const j = record(m.judge);

        const globalScore = roundedScore(raw.overallScore, p.score_general);
        
        // Extraer scores de las 4 áreas si están presentes en areaScores
        const areaMap: Record<string, number | null> = {};
        if (raw.areaScores && Array.isArray(raw.areaScores)) {
          raw.areaScores.forEach((as) => {
            areaMap[as.area] = as.value;
          });
        }

        const nonVerbalScore = roundedScore(areaMap['expression'], p.areas?.expression, p.score_comunicacion_no_verbal);
        const verbalScore = roundedScore(areaMap['voice'], p.areas?.voice, p.score_comunicacion_verbal);
        const coherenceScore = roundedScore(areaMap['coherence'], p.areas?.coherence, p.score_estrategia_crisis);
        const crisisScore = roundedScore(areaMap['empathy'], p.areas?.empathy, p.score_empatia);

        // Fortalezas y mejoras desde narrative o judge
        const narrative = (raw.narrative || {}) as { strengths?: string[]; improvements?: string[]; crossSignal?: string };
        const strengths = Array.isArray(narrative.strengths) ? textList(narrative.strengths) : textList(j.strengths);
        const improvements = Array.isArray(narrative.improvements) ? textList(narrative.improvements) : textList(j.weaknesses);
        const crossSignalQuote = narrative.crossSignal || (typeof j.executive_summary === 'string' ? j.executive_summary : '');

        // Métricas visuales legibles
        const eyePct = firstScore(v.eyeContactPct, v.eye_contact_percentage);
        const posture = getPostureReport(raw);
        const postureScore = posture ? posture.score : firstScore(v.shoulderStabilityScore, v.average_posture_score);
        const wpmVal = a.wpmGlobal ?? a.wpm;
        const fillersCount = a.fillerWordsCount ?? a.fillers_count ?? (Array.isArray(a.muletillasDetectadas) ? a.muletillasDetectadas.length : undefined);
        const pausesCount = a.pausasProlongadas ?? a.silence_pauses;
        const durationSecs = Number(a.duracionSegundos ?? a.duracion_segundos ?? raw.durationSeconds ?? 0);

        return {
          sessionId: raw.sessionId || raw.session_id || sessionId,
          scenarioName: raw.scenarioTitle || scenarioName || 'Incidente Corporativo y Vocería de Crisis',
          date: raw.generatedAt
            ? new Date(raw.generatedAt).toLocaleString('es-CL', { day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit', hour12: false })
            : raw.processed_at
            ? new Date(raw.processed_at).toLocaleString('es-CL', { day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit', hour12: false })
            : '',
          globalScore,
          bodyContinuity: getBodyContinuity(raw),
          scoringAvailability: raw.scoringAvailability,
          goodAspects: strengths,
          improveAspects: improvements,
          crossSignalQuote,
          recordingUrl: raw.recordingUrl ?? null,
          recordingAvailable: raw.recordingAvailable,
          recordingUnavailableReason: raw.recordingUnavailableReason ?? null,
          recordingExpiresAt: raw.recordingExpiresAt ?? null,
          retentionPolicy: raw.retentionPolicy ?? null,
          durationSeconds: durationSecs > 0 ? durationSecs : undefined,
          areas: [
            {
              name: 'Imagen / no verbal',
              channel: 'MediaPipe Vision',
              score: nonVerbalScore,
              criteria: `Contacto visual: ${metricText(eyePct, '%')} · Postura: ${metricText(postureScore, '%')}`
            },
            {
              name: 'Voz / prosodia',
              channel: 'Acústica Parakeet',
              score: verbalScore,
              criteria: `Velocidad: ${metricText(wpmVal, ' WPM')} · Muletillas: ${metricText(fillersCount)} · Pausas: ${metricText(pausesCount)}`
            },
            {
              name: 'Contenido y discurso',
              channel: 'Gemini 3.5 Juez',
              score: coherenceScore,
              criteria: 'Apego a mensajes clave y coherencia estratégica'
            },
            {
              name: 'Estrategia de crisis y empatía',
              channel: 'Fusión Multimodal',
              score: crisisScore,
              criteria: j.bridging_detected ? 'Técnica de bridging detectada' : 'Control y manejo de crisis'
            }
          ],
          metrics: m as Record<string, unknown>
        };
      }
    } catch (error) {
      throw error;
    }
    throw new Error('El informe de esta sesión aún no está disponible.');
  },

  /**
   * Obtiene una URL SAS de lectura temporal para reproducir la grabación de la sesión
   */
  async getPlaybackUrl(sessionId: string): Promise<string> {
    try {
      // 1. Probar desde getRawReport (si ya incluye estado de retención y recordingUrl prefirmada)
      try {
        const raw = await this.getRawReport(sessionId);
        if (raw && raw.recordingAvailable === false) {
          throw new Error(describeRecordingAvailability(raw).message);
        }
        if (raw && raw.recordingUrl) {
          return raw.recordingUrl;
        }
      } catch (errReport) {
        if (errReport instanceof Error && errReport.message.startsWith('Grabación no disponible')) {
          throw errReport;
        }
        console.warn('Aviso: getRawReport en getPlaybackUrl no retornó recordingUrl:', errReport);
      }
      // 2. Fallback al endpoint /recording-url
      const res = await apiFetch<{
        playback_url?: string;
        playbackUrl?: string | null;
        recordingAvailable?: boolean;
        recordingUnavailableReason?: 'metrics_only' | 'expired' | 'deleted' | 'storage_unconfigured' | null;
        session_id: string;
        message?: string;
      }>(`/api/sessions/${sessionId}/recording-url`, { cache: 'no-store' });
      if (res.recordingAvailable === false) {
        throw new Error(recordingUnavailableMessage(res.recordingUnavailableReason));
      }
      return res.playbackUrl || res.playback_url || '';
    } catch (error) {
      if (error instanceof ApiError && error.problem.status === 410) {
        throw new Error(
          error.problem.detail ||
            'La grabación no está disponible conforme a la política de retención vigente.',
        );
      }
      if (error instanceof Error && error.message.startsWith('Grabación no disponible')) {
        throw error;
      }
      console.warn('Error obteniendo URL de reproducción:', error);
      return '';
    }
  },

  /**
   * Obtiene el listado histórico de sesiones completadas del usuario autenticado
   */
  async getUserSessions(status: string = 'completed'): Promise<SessionHistoryItem[]> {
    const res = await apiFetch<SessionHistoryItem[]>(`/api/sessions/my?status=${encodeURIComponent(status)}`, { cache: 'no-store' });
    if (!Array.isArray(res)) throw new Error('El historial de sesiones no tiene el formato esperado.');
    return res;
  }
};
