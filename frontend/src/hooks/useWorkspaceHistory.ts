'use client';

import { useCallback, useEffect, useRef } from 'react';
import {
  ensureWorkspaceHistoryFloor,
  pushWorkspaceEntry,
  replaceWorkspaceEntry,
  resolvePopstateDecision,
  type WorkspaceId,
} from '../services/workspaceHistory';

interface UseWorkspaceHistoryOptions<S extends string, M = undefined> {
  workspace: WorkspaceId;
  homeScreen: S;
  currentScreen: S;
  currentMeta?: M;
  /** Optional custom URL builder for a screen (e.g. `/admin?screen=${screen}`). */
  buildUrl?: (screen: S) => string;
  /** Called on browser Back/Forward when transitioning to another screen. */
  onRestore: (screen: S, meta?: M) => void;
  /**
   * Optional interceptor before applying a popstate navigation.
   * Return `false` to cancel the transition (the hook re-pushes currentScreen
   * so browser history stays aligned while a confirmation dialog is shown).
   */
  onBeforePop?: (targetScreen: S, targetMeta?: M) => boolean;
}

export function useWorkspaceHistory<S extends string, M = undefined>({
  workspace,
  homeScreen,
  currentScreen,
  currentMeta,
  buildUrl,
  onRestore,
  onBeforePop,
}: UseWorkspaceHistoryOptions<S, M>) {
  const currentScreenRef = useRef<S>(currentScreen);
  const currentMetaRef = useRef<M | undefined>(currentMeta);
  const buildUrlRef = useRef(buildUrl);
  const onRestoreRef = useRef(onRestore);
  const onBeforePopRef = useRef(onBeforePop);

  useEffect(() => {
    currentScreenRef.current = currentScreen;
    currentMetaRef.current = currentMeta;
    buildUrlRef.current = buildUrl;
    onRestoreRef.current = onRestore;
    onBeforePopRef.current = onBeforePop;
  });

  const resolveUrl = useCallback((screen: S) => {
    if (buildUrlRef.current) return buildUrlRef.current(screen);
    return `${window.location.pathname}${window.location.search}`;
  }, []);

  useEffect(() => {
    if (typeof window === 'undefined') return;

    const normalizePath = (p: string) => p.replace(/\/+$/, '') || '/';
    const workspacePathname = normalizePath(window.location.pathname);

    const initialScreen = currentScreenRef.current;
    const restored = ensureWorkspaceHistoryFloor<S, M>(window.history, {
      workspace,
      homeScreen,
      initialScreen,
      initialMeta: currentMetaRef.current,
      homeUrl: resolveUrl(homeScreen),
      currentUrl: resolveUrl(initialScreen),
    });

    if (restored.screen !== initialScreen) {
      onRestoreRef.current(restored.screen, restored.meta);
    }

    const handlePopState = (event: PopStateEvent) => {
      // Allow real Next.js route transitions (e.g. Forward to /admin/voceros/detalle) untouched.
      if (normalizePath(window.location.pathname) !== workspacePathname) {
        return;
      }

      const decision = resolvePopstateDecision<S, M>(event.state, {
        workspace,
        homeScreen,
      });

      const targetScreen = decision.screen;
      const targetMeta = decision.action === 'navigate' ? decision.meta : undefined;

      if (onBeforePopRef.current && !onBeforePopRef.current(targetScreen, targetMeta)) {
        pushWorkspaceEntry<S, M>(window.history, {
          workspace,
          screen: currentScreenRef.current,
          meta: currentMetaRef.current,
          url: resolveUrl(currentScreenRef.current),
        });
        return;
      }

      if (decision.action === 'rearm_guard') {
        pushWorkspaceEntry<S, M>(window.history, {
          workspace,
          screen: homeScreen,
          url: resolveUrl(homeScreen),
        });
        if (currentScreenRef.current !== homeScreen) {
          onRestoreRef.current(homeScreen, undefined);
        }
        return;
      }

      onRestoreRef.current(targetScreen, targetMeta);
    };

    window.addEventListener('popstate', handlePopState);
    return () => {
      window.removeEventListener('popstate', handlePopState);
    };
  }, [workspace, homeScreen, resolveUrl]);

  const pushScreen = useCallback(
    (screen: S, meta?: M) => {
      if (typeof window === 'undefined') return;
      const sameScreen = currentScreenRef.current === screen;
      const sameMeta = JSON.stringify(currentMetaRef.current ?? null) === JSON.stringify(meta ?? null);
      if (sameScreen && sameMeta) return;
      pushWorkspaceEntry<S, M>(window.history, {
        workspace,
        screen,
        meta,
        url: resolveUrl(screen),
      });
    },
    [workspace, resolveUrl],
  );

  const replaceScreen = useCallback(
    (screen: S, meta?: M) => {
      if (typeof window === 'undefined') return;
      replaceWorkspaceEntry<S, M>(window.history, {
        workspace,
        screen,
        meta,
        url: resolveUrl(screen),
      });
    },
    [workspace, resolveUrl],
  );

  return { pushScreen, replaceScreen };
}
