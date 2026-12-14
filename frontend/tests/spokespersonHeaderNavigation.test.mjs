import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import vm from 'node:vm';
import React from 'react';
import ts from 'typescript';

const require = createRequire(import.meta.url);
const source = readFileSync(new URL('../src/app/(spokesperson)/spokesperson/page.tsx', import.meta.url), 'utf8');
const compiled = ts.transpileModule(`${source}\nexport { SpokespersonContent };`, {
  compilerOptions: { module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX, esModuleInterop: true },
}).outputText;

// Exercise the actual page's header callbacks with controlled practice state.
// Media capture and backend calls belong to child views and are not mounted here.
function page(screen = 'u4', pendingNav = null, practiceEntry = null, actor = {}, reportReturnScreen = 'u6') {
  const values = [screen, '', 'u1', practiceEntry, 'session', 'scenario', pendingNav, null, reportReturnScreen];
  const changes = new Map();
  let stateIndex = 0;
  const routes = [];
  let logouts = 0;
  const mockReact = { ...React, useState: () => {
    const index = stateIndex++;
    return [values[index], value => changes.set(index, value)];
  } };
  const imports = {
    react: mockReact,
    'next/navigation': { useRouter: () => ({ push: route => routes.push(route) }) },
    '../../../context/AuthContext': { useAuth: () => ({
      user: { userId: 'preview', clientId: 'client', displayName: 'Vocero', initials: 'V', ...actor },
      logout: () => { logouts++; },
    }) },
  };
  const components = new Map();
  const compiledModule = { exports: {} };
  vm.runInNewContext(`(function(require,module,exports){${compiled}\n})`, { window: { scrollTo() {} } })(
    name => {
      if (name in imports) return imports[name];
      if (!name.includes('/components/')) return require(name);
      const componentName = name.split('/').at(-1);
      const component = () => null;
      components.set(componentName, component);
      return { [componentName]: component };
    }, compiledModule, compiledModule.exports,
  );
  const tree = compiledModule.exports.SpokespersonContent();
  const children = React.Children.toArray(tree.props.children);
  const header = children.find(child => child.type === components.get('PlatformHeader')).props;
  const modal = children.find(child => child.type === components.get('CancelExerciseModal')).props;
  const main = children.find(child => child.type === 'main');
  const views = React.Children.toArray(main.props.children);
  const view = name => views.find(child => child.type === components.get(name))?.props;
  return { header, modal, changes, routes, view, actorKey: compiledModule.exports.default().props.children.key, logouts: () => logouts };
}

test('active practice intercepts section, home and logout actions from the shared header', () => {
  for (const action of ['section', 'home', 'logout']) {
    const p = page();
    if (action === 'section') p.header.navigation.props.onNavigate('u7');
    if (action === 'home') p.header.onHome();
    if (action === 'logout') p.header.onLogout();
    const expected = action === 'logout' ? { type: 'logout' } : { type: 'screen', screen: action === 'home' ? 'u1' : 'u7', extra: undefined };
    assert.deepEqual({ ...p.changes.get(6) }, expected);
    assert.equal(p.changes.has(0), false);
    assert.equal(p.logouts(), 0);
    assert.deepEqual(p.routes, []);
  }
});

test('the full practice state is remounted when the actor or company changes', () => {
  const initial = page().actorKey;
  assert.notEqual(page('u1', null, null, { userId: 'other-user' }).actorKey, initial);
  assert.notEqual(page('u1', null, null, { clientId: 'other-company' }).actorKey, initial);
  assert.equal(page().actorKey, initial);
});

test('microlessons route to scenario detail without selecting a session', () => {
  const p = page('lesson');
  p.view('LessonView').onPracticeScenario('scenario-a');
  assert.equal(p.changes.get(0), 'u2');
  assert.equal(p.changes.has(7), false);
  const catalog = page('u2', null, p.changes.get(3)).view('ScenarioCatalog');
  assert.equal(catalog.initialScenarioId, 'scenario-a');
  assert.equal(catalog.scheduleId, undefined);
});

test('scheduled review carries the appointment into detail and consent waits for confirmed setup', () => {
  const p = page('u7');
  p.view('ProgressView').onReviewScenario({ id: 'schedule-a', status: 'scheduled', scenario: { id: 'scenario-a', available: true } });
  assert.equal(p.changes.get(0), 'u2');
  assert.equal(p.changes.has(7), false);
  const detail = page('u2', null, p.changes.get(3));
  const catalog = detail.view('ScenarioCatalog');
  assert.equal(catalog.initialScenarioId, 'scenario-a');
  assert.equal(catalog.scheduleId, 'schedule-a');
  catalog.onSelected({ sessionId: 'session-a', scenarioId: 'scenario-a' });
  assert.equal(detail.changes.get(0), 'u3');
  assert.equal(detail.changes.get(7).setup.sessionId, 'session-a');
});

test('unavailable appointments and entries belonging to a different actor are ignored', () => {
  const p = page('u7');
  p.view('ProgressView').onReviewScenario({ id: 'schedule-a', status: 'scheduled', scenario: { id: 'scenario-a', available: false } });
  assert.equal(p.changes.has(0), false);
  for (const actor of [{ userId: 'other', clientId: 'client' }, { userId: 'preview', clientId: 'other' }]) {
    const catalog = page('u2', null, { scenarioId: 'scenario-a', scheduleId: 'schedule-a', ...actor }).view('ScenarioCatalog');
    assert.equal(catalog.initialScenarioId, undefined);
    assert.equal(catalog.scheduleId, undefined);
  }
});

test('continuing a practice only clears the pending navigation', () => {
  const p = page('u4', { type: 'logout' });
  assert.equal(p.modal.isOpen, true);
  p.modal.onContinue();
  assert.equal(p.changes.get(6), null);
  assert.equal(p.changes.has(0), false);
  assert.equal(p.changes.has(7), false);
  assert.equal(p.logouts(), 0);
});

test('confirmed exits discard the selected practice before navigating or logging out', () => {
  const section = page('u4', { type: 'screen', screen: 'u7' });
  section.modal.onConfirmCancel();
  assert.equal(section.changes.get(7), null);
  assert.equal(section.changes.get(0), 'u7');
  const logout = page('u4', { type: 'logout' });
  logout.modal.onConfirmCancel();
  assert.equal(logout.changes.get(7), null);
  assert.equal(logout.logouts(), 1);
  assert.deepEqual(logout.routes, ['/login']);
});

test('outside an active practice the header navigates and logs out directly', () => {
  const p = page('u1');
  p.header.navigation.props.onNavigate('lesson');
  assert.equal(p.changes.get(0), 'lesson');
  assert.equal(p.changes.get(2), 'u1');
  p.header.onLogout();
  assert.equal(p.logouts(), 1);
  assert.deepEqual(p.routes, ['/login']);
  assert.equal(p.changes.has(6), false);
});

test('full Visum report returns to the view that opened it', () => {
  const history = page('u7');
  history.view('ProgressView').onNavigate('u8', 'history-session');
  assert.equal(history.changes.get(8), 'u7');
  assert.equal(history.changes.get(4), 'history-session');
  assert.equal(page('u8', null, null, {}, history.changes.get(8)).view('FullVisumReportView').returnScreen, 'u7');

  const completed = page('u6');
  completed.view('CoachReportView').onNavigate('u8', 'completed-session');
  assert.equal(completed.changes.get(8), 'u6');
  assert.equal(page('u8', null, null, {}, completed.changes.get(8)).view('FullVisumReportView').returnScreen, 'u6');
});
