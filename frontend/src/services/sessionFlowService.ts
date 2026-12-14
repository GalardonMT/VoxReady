import { apiFetch, getAccessToken } from './apiClient';
import type { BodyBaselineZone } from '../types/api';

export interface BaselineUploadUrlResponse {
  uploadUrl: string;
  blobPath: string;
  expiresAt: string;
  maxSizeBytes: number;
}

export interface BaselineAnalyzeResponse {
  sessionId: string;
  status: 'ready' | 'pending' | 'failed' | 'skipped' | 'none';
  qualityStatus?: 'good' | 'partial' | 'poor' | null;
  durationSeconds?: number | null;
  framesAnalyzed?: number | null;
  visibleZones?: BodyBaselineZone[];
  excludedZones?: BodyBaselineZone[];
  fallbackToAsync?: boolean;
  canRetry?: boolean;
  canContinueWithoutBaseline?: boolean;
  errorMessage?: string | null;
  message?: string;
}

export interface CatalogScenario {
  id: string;
  title: string;
  context: string;
  category: 'health' | 'reputational' | 'operational';
  audience: string;
  difficulty: 'basic' | 'intermediate' | 'hard';
  estimatedMinutes: number;
  questionCount: number;
  languages: string[];
}

export interface ScenarioPage {
  items: CatalogScenario[];
  page: number;
  pageSize: number;
  total: number;
}

export interface ScenarioDetail extends CatalogScenario {
  optics: 'empathetic' | 'formal' | 'technical';
  keyMessages: string[];
  redLines: string[];
}

export interface FollowUpPolicy {
  difficulty: 'basic' | 'intermediate' | 'hard';
  enabled: boolean;
  maxPerBaseQuestion: number;
  pressureLevel: string;
}

export interface SessionSetup {
  sessionId: string;
  scenarioId: string;
  status: string;
  difficulty?: 'basic' | 'intermediate' | 'hard';
  followUpPolicy?: FollowUpPolicy;
  questions: { id: string; sequenceNo: number; text: string }[];
  retentionPolicy: { version: string; keep: 'full_recording' | 'metrics_only'; termDays: number | null };
}

export const sessionFlowService = {
  listScenarios(filters: { category?: string; q?: string; page?: number; pageSize?: number } = {}) {
    const query = new URLSearchParams();
    if (filters.category) query.set('category', filters.category);
    if (filters.q) query.set('q', filters.q);
    query.set('page', String(filters.page ?? 1));
    query.set('pageSize', String(filters.pageSize ?? 20));
    return apiFetch<ScenarioPage>(`/scenarios?${query}`);
  },
  async getScenario(id: string, signal?: AbortSignal): Promise<ScenarioDetail> {
    const detail = await apiFetch<ScenarioDetail>(`/scenarios/${encodeURIComponent(id)}`, { signal, cache: 'no-store' });
    if (!detail || typeof detail.id !== 'string' || !detail.id ||
        typeof detail.title !== 'string' || typeof detail.context !== 'string' ||
        !['health', 'reputational', 'operational'].includes(detail.category) ||
        !['basic', 'intermediate', 'hard'].includes(detail.difficulty) ||
        typeof detail.audience !== 'string' ||
        !Number.isFinite(detail.estimatedMinutes) || detail.estimatedMinutes <= 0 ||
        !Number.isInteger(detail.questionCount) || detail.questionCount < 0 ||
        !Array.isArray(detail.languages) || !detail.languages.every(item => typeof item === 'string') ||
        !['empathetic', 'formal', 'technical'].includes(detail.optics) ||
        !Array.isArray(detail.keyMessages) || !detail.keyMessages.every(item => typeof item === 'string') ||
        !Array.isArray(detail.redLines) || !detail.redLines.every(item => typeof item === 'string')) {
      throw new Error('El detalle del escenario no está disponible.');
    }
    return detail;
  },
  createSession(scenarioId: string, idempotencyKey: string, language: string) {
    return apiFetch<{ sessionId: string; scenarioId: string; status: string; questionCount: number }>('/sessions', {
      method: 'POST',
      headers: { 'Idempotency-Key': idempotencyKey },
      body: JSON.stringify({ scenarioId, language })
    });
  },
  getSession(id: string, signal?: AbortSignal) {
    return apiFetch<SessionSetup>(`/sessions/${encodeURIComponent(id)}`, { signal, cache: 'no-store' });
  },
  async prepareSession(scenarioId: string, idempotencyKey: string, language: string) {
    await sessionFlowService.getScenario(scenarioId);
    const created = await sessionFlowService.createSession(scenarioId, idempotencyKey, language);
    const setup = await sessionFlowService.getSession(created.sessionId);
    if (!setup.questions.length) throw new Error('La sesión no tiene preguntas disponibles.');
    return setup;
  },
  grantConsent(id: string, policyVersion: string) {
    return apiFetch<{ sessionId: string; status: string; consentId: string }>(`/sessions/${encodeURIComponent(id)}/consent`, {
      method: 'POST',
      body: JSON.stringify({ acceptRecording: true, acknowledgeDeletion: true, policyVersion })
    });
  },
  getBaselineUploadUrl(id: string, contentType: string = 'video/webm') {
    return apiFetch<BaselineUploadUrlResponse>(`/sessions/${encodeURIComponent(id)}/baseline/upload-url`, {
      method: 'POST',
      body: JSON.stringify({ contentType })
    });
  },
  async uploadBaselineClip(uploadUrl: string, clipBlob: Blob): Promise<void> {
    const isAzureSas = uploadUrl.includes('.blob.core.windows.net/');
    const headers: Record<string, string> = {
      'Content-Type': clipBlob.type || 'video/webm',
    };
    if (isAzureSas) {
      headers['x-ms-blob-type'] = 'BlockBlob';
    } else {
      const token = await getAccessToken();
      if (token) headers['Authorization'] = `Bearer ${token}`;
    }
    const response = await fetch(uploadUrl, {
      method: 'PUT',
      headers,
      body: clipBlob,
    });
    if (!response.ok) {
      throw new Error(`No se pudo subir el clip de calibración (HTTP ${response.status}).`);
    }
  },
  analyzeBaseline(
    id: string,
    payload: {
      blobPath?: string;
      durationSeconds?: number;
      staticPhaseSeconds?: number;
      speakingPhaseSeconds?: number;
      waitTimeoutSeconds?: number;
      excludedZones?: BodyBaselineZone[];
    } = {},
  ) {
    return apiFetch<BaselineAnalyzeResponse>(`/sessions/${encodeURIComponent(id)}/baseline/analyze`, {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },
  skipBaseline(id: string) {
    return apiFetch<{ sessionId: string; status: 'skipped'; message?: string }>(
      `/sessions/${encodeURIComponent(id)}/baseline/skip`,
      { method: 'POST' },
    );
  },
  getBaseline(id: string) {
    return apiFetch<BaselineAnalyzeResponse>(`/sessions/${encodeURIComponent(id)}/baseline`, {
      cache: 'no-store',
    });
  }
};
