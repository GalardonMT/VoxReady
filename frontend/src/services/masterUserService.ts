import { apiFetch } from './apiClient';
import type { PendingAccess } from './pendingAccessService';

export type MasterInvitation = Omit<PendingAccess, 'role' | 'clientId'> & { role: 'master_config'; clientId: null };
export type MasterUsers = {
  masters: Array<{ id: string; displayName: string; email: string }>;
  items: MasterInvitation[];
  creationAvailable: boolean;
  activationAvailable: boolean;
};
const base = '/api/master/users/masters';
export const masterUserService = {
  list() { return apiFetch<MasterUsers>(base); },
  create(displayName: string, acknowledgeGlobalAccess: boolean) {
    return apiFetch<MasterInvitation>(`${base}/pending-accesses`, {
      method: 'POST', body: JSON.stringify({ displayName: displayName.trim(), acknowledgeGlobalAccess }),
    });
  },
  invitation(id: string, acknowledgeGlobalAccess: boolean) {
    return apiFetch<{ activationPath: string; expiresAt: string }>(`${base}/pending-accesses/${encodeURIComponent(id)}/invitation`, {
      method: 'POST', body: JSON.stringify({ acknowledgeGlobalAccess }),
    });
  },
};
