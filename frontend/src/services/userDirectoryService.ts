import { apiFetch } from './apiClient';
import type { Role } from '../types/api';

export type UserOrder = 'name_asc' | 'name_desc' | 'created_desc' | 'created_asc';
export type AccountStatus = 'active' | 'suspended';
export type DirectoryScope = 'master' | 'client';
export interface DirectoryUser {
  id: string;
  displayName: string | null;
  email: string;
  role: Role;
  clientId: string | null;
  clientName: string | null;
  createdAt: string;
  preferredLanguage: 'es' | 'en' | 'pt';
  accountStatus: AccountStatus;
  companyStatus: AccountStatus;
  status: AccountStatus;
}
export interface UserDirectoryPage {
  items: DirectoryUser[];
  total: number;
  page: number;
  pageSize: number;
  totalPages: number;
}
export const userRoleLabels: Record<Role, string> = {
  master_config: 'Configurador maestro', client_admin: 'Administrador cliente', spokesperson: 'Vocero',
};

export const userDirectoryService = {
  list(scope: DirectoryScope, filters: { query: string; role: Role | ''; order: UserOrder; page: number }, signal?: AbortSignal) {
    const params = new URLSearchParams({ query: filters.query.trim(), order: filters.order, page: String(filters.page) });
    if (scope === 'master' && filters.role) params.set('role', filters.role);
    return apiFetch<UserDirectoryPage>(`/api/${scope}/users?${params}`, { signal, cache: 'no-store' });
  },
  setStatus(id: string, status: AccountStatus) {
    return apiFetch<{ id: string; accountStatus: AccountStatus }>(`/api/master/users/${encodeURIComponent(id)}/status`, {
      method: 'PATCH', body: JSON.stringify({ status }),
    });
  },
};
