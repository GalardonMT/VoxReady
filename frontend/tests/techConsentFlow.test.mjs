import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import vm from 'node:vm';
import React from 'react';
import ts from 'typescript';
import { es } from '../src/locales/es.ts';

const require = createRequire(import.meta.url);
const source = readFileSync(new URL('../src/components/spokesperson/TechConsentView.tsx', import.meta.url), 'utf8');
const compiled = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX, esModuleInterop: true },
}).outputText;
const setup = { sessionId: 'session-a', retentionPolicy: { version: '1.0', keep: 'full_recording', termDays: 30 } };
const deferred = () => {
  let resolve, reject;
  const promise = new Promise((yes, no) => { resolve = yes; reject = no; });
  return { promise, resolve, reject };
};

function mount(service, session = setup) {
  // Technical checks are supplied here. Device acquisition has its own tests;
  // this harness exercises the actual consent submission and lifecycle callbacks.
  const states = [true, true, true, true, true, null, [], [], '', '', 80, true, 55, true, setup.retentionPolicy, false, ''];
  const refs = [];
  const effects = [];
  const cleanups = [];
  let stateIndex = 0, refIndex = 0, updates = 0, began = 0, cancelled = 0;
  class ApiError extends Error { constructor(title) { super('Consent request failed'); this.problem = { title }; } }
  const imports = {
    react: { ...React,
      useState() {
        const i = stateIndex++;
        return [states[i], value => { updates++; states[i] = typeof value === 'function' ? value(states[i]) : value; }];
      },
      useRef(value) { return refs[refIndex++] ??= { current: value }; },
      useEffect(effect, deps) { if (!deps.length && !cleanups.length) effects.push(effect); },
    },
    '../../context/I18nContext': { useI18n: () => ({ t: es }) },
    '../../services/sessionFlowService': { sessionFlowService: service },
    '../../services/apiClient': { ApiError },
  };
  const compiledModule = { exports: {} };
  vm.runInNewContext(`(function(require,module,exports){${compiled}\n})`, {})(
    name => imports[name] ?? require(name), compiledModule, compiledModule.exports,
  );
  const elements = node => React.isValidElement(node)
    ? [node, ...React.Children.toArray(node.props.children).flatMap(elements)] : [];
  const words = node => typeof node === 'string' || typeof node === 'number' ? String(node)
    : React.isValidElement(node) ? React.Children.toArray(node.props.children).map(words).join('') : '';
  return {
    ApiError, began: () => began, cancelled: () => cancelled, updates: () => updates,
    render() {
      stateIndex = 0; refIndex = 0;
      const tree = compiledModule.exports.TechConsentView({ setup: session, onBegin() { began++; }, onCancel() { cancelled++; } });
      effects.splice(0).forEach(effect => cleanups.push(effect()));
      const buttons = elements(tree).filter(node => node.type === 'button');
      return {
        begin: buttons.find(node => words(node).includes('Comenzar sesión')).props,
        cancel: buttons.find(node => words(node) === 'Cancelar').props,
        checks: elements(tree).filter(node => node.type === 'input' && node.props.type === 'checkbox').map(node => node.props),
      };
    },
    unmount() { cleanups.forEach(cleanup => cleanup?.()); },
  };
}

test('cancel during submission prevents late navigation and state updates', async () => {
  const pending = deferred();
  const view = mount({ grantConsent: () => pending.promise });
  const controls = view.render();
  const request = controls.begin.onClick();
  controls.cancel.onClick(); view.unmount();
  const updates = view.updates();
  pending.resolve({ status: 'consented' }); await request;
  assert.equal(view.began(), 0);
  assert.equal(view.cancelled(), 1);
  assert.equal(view.updates(), updates);
});

test('consent double clicks submit once and successful acknowledgement starts once', async () => {
  const pending = deferred(); let calls = 0;
  const view = mount({ grantConsent: () => { calls++; return pending.promise; } });
  const { begin } = view.render();
  const first = begin.onClick(), second = begin.onClick();
  assert.equal(calls, 1);
  pending.resolve({ status: 'consented' }); await Promise.all([first, second]);
  assert.equal(view.began(), 1);
  view.unmount();
});

test('missing session cannot bypass recording consent even if technical checks passed', async () => {
  let calls = 0;
  const missing = mount({ grantConsent: async () => { calls++; } }, null);
  const { begin } = missing.render();
  assert.equal(begin.disabled, true);
  await begin.onClick();
  assert.equal(calls, 0);
  assert.equal(missing.began(), 0);
  missing.unmount();
});

test('a changed policy refreshes its version and requires renewed acknowledgements', async () => {
  let view;
  view = mount({
    grantConsent: async () => { throw new view.ApiError('policy_version_changed'); },
    getSession: async () => ({ ...setup, retentionPolicy: { ...setup.retentionPolicy, version: '2.0' } }),
  });
  await view.render().begin.onClick();
  const controls = view.render();
  assert.equal(controls.checks[0].checked, false);
  assert.equal(controls.checks[1].checked, false);
  assert.equal(controls.begin.disabled, true);
  assert.equal(view.began(), 0);
  view.unmount();
});

test('a cancelled policy refresh ignores late failures', async () => {
  const pending = deferred();
  let view;
  view = mount({
    grantConsent: async () => { throw new view.ApiError('policy_version_changed'); },
    getSession: () => pending.promise,
  });
  const controls = view.render();
  const request = controls.begin.onClick();
  await new Promise(resolve => setImmediate(resolve));
  controls.cancel.onClick(); view.unmount();
  const updates = view.updates();
  pending.reject(new Error('Policy reload failed')); await request;
  assert.equal(view.updates(), updates);
  assert.equal(view.began(), 0);
});
