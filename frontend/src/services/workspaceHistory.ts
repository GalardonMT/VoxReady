export type WorkspaceId = 'spokesperson' | 'admin' | 'master';

export interface WorkspaceHistoryPayload<S extends string, M = undefined> {
  workspace: WorkspaceId;
  kind: 'guard' | 'entry';
  screen: S;
  meta?: M;
}

export interface HistoryLike {
  readonly state: unknown;
  pushState(data: unknown, unused: string, url?: string | URL | null): void;
  replaceState(data: unknown, unused: string, url?: string | URL | null): void;
}

export type PopstateDecision<S extends string, M = undefined> =
  | { action: 'rearm_guard'; screen: S }
  | { action: 'navigate'; screen: S; meta?: M };

export function extractWorkspaceNav<S extends string, M = undefined>(
  state: unknown,
  workspace: WorkspaceId,
): WorkspaceHistoryPayload<S, M> | null {
  if (!state || typeof state !== 'object') return null;
  const candidate = (state as Record<string, unknown>).voxreadyNav;
  if (!candidate || typeof candidate !== 'object') return null;
  const nav = candidate as Partial<WorkspaceHistoryPayload<S, M>>;
  if (nav.workspace !== workspace) return null;
  if (nav.kind !== 'guard' && nav.kind !== 'entry') return null;
  if (typeof nav.screen !== 'string' || !nav.screen) return null;
  return {
    workspace: nav.workspace,
    kind: nav.kind,
    screen: nav.screen,
    ...(nav.meta !== undefined ? { meta: nav.meta } : {}),
  };
}

export function mergeHistoryState<S extends string, M = undefined>(
  existingState: unknown,
  nav: WorkspaceHistoryPayload<S, M>,
): Record<string, unknown> {
  const base =
    existingState && typeof existingState === 'object'
      ? { ...(existingState as Record<string, unknown>) }
      : {};
  return {
    ...base,
    voxreadyNav: nav,
  };
}

/**
 * Ensures the workspace has a sentinel guard floor directly below the active
 * history entry so pressing Browser Back at the workspace home never falls
 * back to an expired external Microsoft Entra ID login URL.
 *
 * Idempotent under React StrictMode double-mounts and when returning from a
 * real Next.js subroute (e.g. /admin/voceros/detalle -> /admin?screen=a2).
 */
export function ensureWorkspaceHistoryFloor<S extends string, M = undefined>(
  historyApi: HistoryLike,
  options: {
    workspace: WorkspaceId;
    homeScreen: S;
    initialScreen: S;
    initialMeta?: M;
    homeUrl: string;
    currentUrl: string;
  },
): WorkspaceHistoryPayload<S, M> {
  const existing = extractWorkspaceNav<S, M>(historyApi.state, options.workspace);
  if (existing && existing.kind === 'entry') {
    return existing;
  }

  const guardPayload: WorkspaceHistoryPayload<S, M> = {
    workspace: options.workspace,
    kind: 'guard',
    screen: options.homeScreen,
  };
  const entryPayload: WorkspaceHistoryPayload<S, M> = {
    workspace: options.workspace,
    kind: 'entry',
    screen: options.initialScreen,
    ...(options.initialMeta !== undefined ? { meta: options.initialMeta } : {}),
  };

  historyApi.replaceState(mergeHistoryState(historyApi.state, guardPayload), '', options.homeUrl);
  historyApi.pushState(mergeHistoryState(historyApi.state, entryPayload), '', options.currentUrl);
  return entryPayload;
}

export function resolvePopstateDecision<S extends string, M = undefined>(
  eventState: unknown,
  options: {
    workspace: WorkspaceId;
    homeScreen: S;
  },
): PopstateDecision<S, M> {
  const nav = extractWorkspaceNav<S, M>(eventState, options.workspace);
  if (!nav || nav.kind === 'guard') {
    return {
      action: 'rearm_guard',
      screen: options.homeScreen,
    };
  }
  return {
    action: 'navigate',
    screen: nav.screen,
    ...(nav.meta !== undefined ? { meta: nav.meta } : {}),
  };
}

export function pushWorkspaceEntry<S extends string, M = undefined>(
  historyApi: HistoryLike,
  options: {
    workspace: WorkspaceId;
    screen: S;
    meta?: M;
    url: string;
  },
): void {
  const payload: WorkspaceHistoryPayload<S, M> = {
    workspace: options.workspace,
    kind: 'entry',
    screen: options.screen,
    ...(options.meta !== undefined ? { meta: options.meta } : {}),
  };
  historyApi.pushState(mergeHistoryState(historyApi.state, payload), '', options.url);
}

export function replaceWorkspaceEntry<S extends string, M = undefined>(
  historyApi: HistoryLike,
  options: {
    workspace: WorkspaceId;
    screen: S;
    meta?: M;
    url: string;
  },
): void {
  const payload: WorkspaceHistoryPayload<S, M> = {
    workspace: options.workspace,
    kind: 'entry',
    screen: options.screen,
    ...(options.meta !== undefined ? { meta: options.meta } : {}),
  };
  historyApi.replaceState(mergeHistoryState(historyApi.state, payload), '', options.url);
}
