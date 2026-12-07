import { apiFetch } from './apiClient';
import type { FailedSessionsResponse, ReEvaluateResponse } from './sessionRescueModel';

export interface ListFailedSessionsParams {
  reconcile?: boolean;
  retryableOnly?: boolean;
  limit?: number;
  offset?: number;
}

export const sessionRescueService = {
  async listFailedSessions(
    params: ListFailedSessionsParams = {},
    signal?: AbortSignal,
  ): Promise<FailedSessionsResponse> {
    const query = new URLSearchParams();
    query.set('reconcile', String(params.reconcile ?? true));
    if (params.retryableOnly) query.set('retryableOnly', 'true');
    if (params.limit !== undefined) query.set('limit', String(params.limit));
    if (params.offset !== undefined) query.set('offset', String(params.offset));
    return apiFetch<FailedSessionsResponse>(`/api/master/failed-sessions?${query.toString()}`, {
      signal,
    });
  },

  async reEvaluateSession(sessionId: string): Promise<ReEvaluateResponse> {
    return apiFetch<ReEvaluateResponse>(
      `/api/master/sessions/${encodeURIComponent(sessionId)}/re-evaluate`,
      { method: 'POST' },
    );
  },
};
