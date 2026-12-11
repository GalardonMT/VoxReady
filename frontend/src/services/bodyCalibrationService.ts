import { apiFetch } from './apiClient';

export type BodyZone = 'head' | 'shoulders' | 'torso';
export type CapturePurpose = 'calibration' | 'recheck';
export interface BodyConfiguration {
  contractVersion: string | null;
  required: boolean;
  enabled: boolean;
  noticeVersion: string;
}
export interface BodyReference { id: string; revision: number }
export interface CurrentBodyReference { reference: BodyReference | null; activeRevision: number }
export interface BodyBinding { bindingStatus: 'pending' | 'fixed'; mode?: 'personal' | 'unavailable' }
export interface BodyEvaluation {
  status: 'valid' | 'partial' | 'unavailable';
  evaluationReceipt: string | null;
  excludedZones?: BodyZone[];
  measures?: Record<string, { status: 'observed' | 'unavailable'; reason: string | null }>;
}
export interface BodySample {
  phase: 'comfortable' | 'speaking'; sequenceNo: number; timestampMs: number; jpegBase64: string;
}
export type BodySelection =
  | { action: 'unavailable'; reason: 'user_skipped' }
  | { action: 'create_and_bind' | 'reuse'; evaluationReceipt: string; expectedActiveRevision: number };

const sessionPath = (id: string) => `/sessions/${encodeURIComponent(id)}`;
export const bodyCalibrationService = {
  current(signal?: AbortSignal) {
    return apiFetch<CurrentBodyReference>('/me/body-baselines/current', { signal, cache: 'no-store' });
  },
  binding(id: string, signal?: AbortSignal) {
    return apiFetch<BodyBinding>(`${sessionPath(id)}/body-reference`, { signal, cache: 'no-store' });
  },
  consent(id: string, policyVersion: string, noticeVersion: string, signal?: AbortSignal) {
    return apiFetch(`${sessionPath(id)}/consent`, { method: 'POST', signal, body: JSON.stringify({
      acceptRecording: true, acknowledgeDeletion: true, policyVersion,
      acceptBodyCalibrationProcessing: true, bodyCalibrationNoticeVersion: noticeVersion,
    }) });
  },
  evaluate(id: string, purpose: CapturePurpose, excludedZones: BodyZone[], samples: BodySample[], referenceId?: string, signal?: AbortSignal) {
    return apiFetch<BodyEvaluation>(`${sessionPath(id)}/body-calibration/evaluations`, {
      method: 'POST', signal, cache: 'no-store', body: JSON.stringify({
        purpose, captureId: crypto.randomUUID(),
        captureProtocolVersion: purpose === 'recheck' ? 'capture-seated-recheck-v3' : 'capture-seated-v1',
        excludedZones, samples, ...(purpose === 'recheck' ? { referenceId } : {}),
      }),
    });
  },
  confirm(id: string, selection: BodySelection, key: string, signal?: AbortSignal) {
    return apiFetch<BodyBinding>(`${sessionPath(id)}/body-reference`, {
      method: 'PUT', signal, cache: 'no-store', headers: { 'Idempotency-Key': key }, body: JSON.stringify(selection),
    });
  },
};
