import { apiFetch } from './apiClient';
import type {
  DeletionRequestScope,
  DeletionRequestStatus,
  MasterDeletionRequest,
  ProcessDeletionRequestPayload,
  SpokespersonDeletionRequest,
} from '../types/api';

export const deletionRequestService = {
  async listMine(): Promise<SpokespersonDeletionRequest[]> {
    const res = await apiFetch<{ items: SpokespersonDeletionRequest[]; total: number }>(
      '/me/deletion-requests',
      { cache: 'no-store' },
    );
    return res.items || [];
  },

  createMine(payload: {
    scope: DeletionRequestScope;
    sessionId?: string | null;
    reason?: string | null;
  }): Promise<SpokespersonDeletionRequest> {
    return apiFetch<SpokespersonDeletionRequest>('/me/deletion-requests', {
      method: 'POST',
      body: JSON.stringify({
        scope: payload.scope,
        sessionId: payload.sessionId ?? null,
        reason: payload.reason ?? null,
      }),
    });
  },

  async listForMaster(filters?: {
    status?: DeletionRequestStatus | 'all';
    clientId?: string | null;
    limit?: number;
  }): Promise<MasterDeletionRequest[]> {
    const params = new URLSearchParams();
    params.set('status', filters?.status || 'pending');
    if (filters?.clientId) params.set('clientId', filters.clientId);
    if (filters?.limit) params.set('limit', String(filters.limit));
    const res = await apiFetch<{ items: MasterDeletionRequest[]; total: number }>(
      `/api/master/deletion-requests?${params.toString()}`,
      { cache: 'no-store' },
    );
    return res.items || [];
  },

  processForMaster(
    requestId: string,
    payload: ProcessDeletionRequestPayload,
  ): Promise<MasterDeletionRequest> {
    return apiFetch<MasterDeletionRequest>(
      `/api/master/deletion-requests/${encodeURIComponent(requestId)}/process`,
      {
        method: 'POST',
        body: JSON.stringify({
          decision: payload.decision,
          resolutionNote: payload.resolutionNote ?? null,
        }),
      },
    );
  },
};
