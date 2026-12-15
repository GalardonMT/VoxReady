import test from 'node:test';
import assert from 'node:assert/strict';
import {
  ensureWorkspaceHistoryFloor,
  extractWorkspaceNav,
  mergeHistoryState,
  pushWorkspaceEntry,
  replaceWorkspaceEntry,
  resolvePopstateDecision,
} from '../src/services/workspaceHistory.ts';

class FakeHistory {
  constructor(initialEntries) {
    this.stack = initialEntries.map((entry) => ({ ...entry }));
    this.index = this.stack.length - 1;
  }

  get state() {
    return this.stack[this.index]?.state ?? null;
  }

  get url() {
    return this.stack[this.index]?.url ?? '';
  }

  pushState(data, _unused, url) {
    this.stack = this.stack.slice(0, this.index + 1);
    this.stack.push({ state: data, url: String(url ?? this.url) });
    this.index = this.stack.length - 1;
  }

  replaceState(data, _unused, url) {
    this.stack[this.index] = { state: data, url: String(url ?? this.url) };
  }

  back() {
    if (this.index > 0) this.index -= 1;
    return this.state;
  }
}

test('initializes sentinel guard floor above external login and stays idempotent on remount', () => {
  const history = new FakeHistory([
    { state: null, url: 'https://example.ciamlogin.com/expired' },
    { state: { __NA: true }, url: '/spokesperson' },
  ]);

  const entry = ensureWorkspaceHistoryFloor(history, {
    workspace: 'spokesperson',
    homeScreen: 'u1',
    initialScreen: 'u1',
    homeUrl: '/spokesperson',
    currentUrl: '/spokesperson',
  });

  assert.equal(entry.kind, 'entry');
  assert.equal(entry.screen, 'u1');
  assert.equal(history.stack.length, 3);
  assert.equal(history.state.__NA, true);
  assert.equal(extractWorkspaceNav(history.stack[1].state, 'spokesperson')?.kind, 'guard');
  assert.equal(extractWorkspaceNav(history.stack[2].state, 'spokesperson')?.kind, 'entry');

  // StrictMode second mount or returning from subroute must not duplicate entries.
  const second = ensureWorkspaceHistoryFloor(history, {
    workspace: 'spokesperson',
    homeScreen: 'u1',
    initialScreen: 'u1',
    homeUrl: '/spokesperson',
    currentUrl: '/spokesperson',
  });
  assert.equal(second.screen, 'u1');
  assert.equal(history.stack.length, 3);
});

test('navigates back through previous internal screens and re-arms guard at home instead of hitting Microsoft login', () => {
  const history = new FakeHistory([
    { state: null, url: 'https://example.ciamlogin.com/expired' },
    { state: { __NA: true }, url: '/spokesperson' },
  ]);

  ensureWorkspaceHistoryFloor(history, {
    workspace: 'spokesperson',
    homeScreen: 'u1',
    initialScreen: 'u1',
    homeUrl: '/spokesperson',
    currentUrl: '/spokesperson',
  });

  // u1 -> u7 -> u8 (report with sessionId)
  pushWorkspaceEntry(history, {
    workspace: 'spokesperson',
    screen: 'u7',
    url: '/spokesperson',
  });
  pushWorkspaceEntry(history, {
    workspace: 'spokesperson',
    screen: 'u8',
    meta: { sessionId: 'sess-99', fullReportReturnScreen: 'u7' },
    url: '/spokesperson',
  });

  // Back #1: u8 -> u7
  const back1 = resolvePopstateDecision(history.back(), { workspace: 'spokesperson', homeScreen: 'u1' });
  assert.deepEqual(back1, { action: 'navigate', screen: 'u7' });

  // Back #2: u7 -> u1
  const back2 = resolvePopstateDecision(history.back(), { workspace: 'spokesperson', homeScreen: 'u1' });
  assert.deepEqual(back2, { action: 'navigate', screen: 'u1' });

  // Back #3 at home (u1): hits sentinel guard -> re-arms guard, never reaches index 0 (ciamlogin.com)
  const back3 = resolvePopstateDecision(history.back(), { workspace: 'spokesperson', homeScreen: 'u1' });
  assert.deepEqual(back3, { action: 'rearm_guard', screen: 'u1' });
  assert.equal(history.index, 1);
  assert.notEqual(history.url, 'https://example.ciamlogin.com/expired');
});

test('replaceWorkspaceEntry prevents Back from re-entering transient analyzing screen', () => {
  const history = new FakeHistory([{ state: { __NA: true }, url: '/spokesperson' }]);
  ensureWorkspaceHistoryFloor(history, {
    workspace: 'spokesperson',
    homeScreen: 'u1',
    initialScreen: 'u1',
    homeUrl: '/spokesperson',
    currentUrl: '/spokesperson',
  });
  pushWorkspaceEntry(history, { workspace: 'spokesperson', screen: 'u2', url: '/spokesperson' });
  pushWorkspaceEntry(history, { workspace: 'spokesperson', screen: 'u4', url: '/spokesperson' });
  // u4 -> u5 (replace) -> u6 (replace)
  replaceWorkspaceEntry(history, { workspace: 'spokesperson', screen: 'u5', url: '/spokesperson' });
  replaceWorkspaceEntry(history, {
    workspace: 'spokesperson',
    screen: 'u6',
    meta: { sessionId: 'sess-1' },
    url: '/spokesperson',
  });

  // Back from u6 goes directly to u2, skipping u5 and u4 completely.
  const prev = resolvePopstateDecision(history.back(), { workspace: 'spokesperson', homeScreen: 'u1' });
  assert.deepEqual(prev, { action: 'navigate', screen: 'u2' });
});

test('mergeHistoryState preserves Next.js internal state properties and isolates workspaces', () => {
  const merged = mergeHistoryState(
    { __NA: true, tree: ['admin'] },
    { workspace: 'admin', kind: 'entry', screen: 'a2' },
  );
  assert.equal(merged.__NA, true);
  assert.deepEqual(merged.tree, ['admin']);
  assert.equal(extractWorkspaceNav(merged, 'admin')?.screen, 'a2');
  assert.equal(extractWorkspaceNav(merged, 'spokesperson'), null);
});
