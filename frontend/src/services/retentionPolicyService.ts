import { apiFetch } from './apiClient';
import type {
  MasterRetentionPolicyResponse,
  RetentionKeepMode,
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
};
