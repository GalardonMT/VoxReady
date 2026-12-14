import { apiFetch } from './apiClient';
import type {
  MasterRetentionPolicyResponse,
  RetentionAuditListResponse,
  RetentionKeepMode,
  RetentionSweepSummary,
} from '../types/api';

const base = '/api/master/clients';

export const retentionPolicyService = {
  getForClient(clientId: string): Promise<MasterRetentionPolicyResponse> {
    return apiFetch<MasterRetentionPolicyResponse>(
      `${base}/${encodeURIComponent(clientId)}/retention-policy`,
      { cache: 'no-store' },
    );
  },

  updateForClient(
    clientId: string,
    payload: { keep: RetentionKeepMode; termDays: number | null },
  ): Promise<MasterRetentionPolicyResponse> {
    return apiFetch<MasterRetentionPolicyResponse>(
      `${base}/${encodeURIComponent(clientId)}/retention-policy`,
      {
        method: 'PUT',
        body: JSON.stringify(payload),
      },
    );
  },

  runSweep(payload: {
    dryRun: boolean;
    clientId?: string | null;
    batchSize?: number;
  }): Promise<RetentionSweepSummary> {
    return apiFetch<RetentionSweepSummary>('/api/master/retention/run', {
      method: 'POST',
      body: JSON.stringify({
        dryRun: payload.dryRun,
        clientId: payload.clientId ?? null,
        batchSize: payload.batchSize ?? 50,
      }),
    });
  },

  listRuns(clientId?: string | null, limit: number = 15): Promise<RetentionAuditListResponse> {
    const params = new URLSearchParams();
    if (clientId) params.set('clientId', clientId);
    params.set('limit', String(limit));
    return apiFetch<RetentionAuditListResponse>(
      `/api/master/retention/runs?${params.toString()}`,
      { cache: 'no-store' },
    );
  },
};
