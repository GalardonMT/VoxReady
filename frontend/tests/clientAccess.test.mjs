import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import ts from 'typescript';
import { es } from '../src/locales/es.ts';
import { invitationOrigin, buildInvitationUrl } from '../src/services/invitationUrl.ts';

const require = createRequire(import.meta.url);
const token = 'x'.repeat(43);
const path = `/activate/#${token}`;

function load(relative, imports) {
  const compiled = ts.transpileModule(readFileSync(new URL(relative, import.meta.url), 'utf8'), {
    compilerOptions: { module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX, esModuleInterop: true },
  }).outputText;
  const exports = {};
  new Function('require', 'exports', compiled)(name => imports[name] ?? require(name), exports);
  return exports;
}

async function configured(value, run) {
  const previous = process.env.NEXT_PUBLIC_INVITATION_BASE_URL;
  if (value === undefined) delete process.env.NEXT_PUBLIC_INVITATION_BASE_URL;
  else process.env.NEXT_PUBLIC_INVITATION_BASE_URL = value;
  try { await run(); }
  finally {
    if (previous === undefined) delete process.env.NEXT_PUBLIC_INVITATION_BASE_URL;
    else process.env.NEXT_PUBLIC_INVITATION_BASE_URL = previous;
  }
}

test('invitations default to Vercel and preserve the secret in the fragment', () => configured(undefined, () => {
  const url = new URL(buildInvitationUrl(path));
  assert.equal(url.origin, 'https://vox-ready.vercel.app');
  assert.equal(url.pathname, '/activate/');
  assert.equal(url.hash, `#${token}`);
  assert.equal(url.search, '');
}));

test('a company domain or explicit local environment replaces the default', async () => {
  for (const origin of ['https://entrenamiento.empresa.cl/', 'http://localhost:3000', 'http://127.0.0.1:3000']) {
    await configured(origin, () => assert.equal(buildInvitationUrl(path), `${new URL(origin).origin}${path}`));
  }
});

test('invalid origins and foreign activation paths are rejected', async () => {
  for (const origin of ['invalid', 'http://empresa.cl', 'https://user:password@empresa.cl',
    'https://empresa.cl/portal', 'https://empresa.cl?next=other', 'https://empresa.cl/#secret']) {
    await configured(origin, () => assert.throws(invitationOrigin, /NEXT_PUBLIC_INVITATION_BASE_URL/));
  }
  for (const foreign of ['https://other.test/activate/', '//other.test/activate/', '/login/', '/activate/#invalid']) {
    assert.throws(() => buildInvitationUrl(foreign, 'https://empresa.cl'), /ruta de activación/);
  }
});

function manager(clients) {
  let slot = 0;
  const { ClientManagerView } = load('../src/components/master/ClientManagerView.tsx', {
    react: { ...React, useState: initial => {
      const index = slot++;
      return [index === 0 ? clients : index === 1 ? false : initial, () => {}];
    },
      useEffect() {}, useMemo: fn => fn(), useCallback: fn => fn },
    '../../context/I18nContext': { useI18n: () => ({ t: es }) },
    '../../services/apiClient': { ApiError: class extends Error {} },
    '../../services/clientService': { clientService: {} },
    '../../services/clientRules': {},
    './ClientSpokespersonsView': {}, './ClientRetentionPolicyView': {}, './PendingAccessView': {},
    './ClientSpokespersonsView': {}, './PendingAccessView': {},
    '../common/LoadingView': { LoadingView: () => React.createElement('div') },
  });
  return renderToStaticMarkup(React.createElement(ClientManagerView));
}

test('both spokesperson actions remain disabled until the API confirms an active administrator', () => {
  for (const hasActiveAdmin of [false, undefined]) {
    const html = manager([{ id: 'company', name: 'Empresa', status: 'active', hasActiveAdmin }]);
    for (const label of ['Ver voceros', 'Gestionar voceros']) {
      const actual = [...html.matchAll(/<button\b[^>]*>[\s\S]*?<\/button>/g)].map(item => item[0]).find(item => item.includes(label));
      assert.ok(actual);
      assert.match(actual, /disabled=""/);
      assert.match(actual, /aria-describedby="client-activation-company"/);
    }
    assert.match(html, /El administrador cliente debe activar su acceso/);
    const access = [...html.matchAll(/<button\b[^>]*>[\s\S]*?<\/button>/g)].find(item => item[0].includes('Accesos pendientes'))[0];
    assert.doesNotMatch(access, /disabled/);
  }
});

test('an activated administrator enables both actions even before the first spokesperson exists', () => {
  const html = manager([{ id: 'company', name: 'Empresa', status: 'active', hasActiveAdmin: true }]);
  for (const label of ['Ver voceros', 'Gestionar voceros']) {
    const actual = [...html.matchAll(/<button\b[^>]*>[\s\S]*?<\/button>/g)].find(item => item[0].includes(label))[0];
    assert.doesNotMatch(actual, /disabled|aria-describedby/);
  }
  assert.doesNotMatch(html, /El administrador cliente debe activar su acceso/);
  assert.match(html, />Actualizar<\/button>/);
});

function elements(node) {
  return !React.isValidElement(node) ? [] : [node, ...React.Children.toArray(node.props.children).flatMap(elements)];
}

function pending() {
  const items = [{ id: 'access', role: 'client_admin', displayName: 'Administrador', state: 'pending', accountChoice: true }];
  const states = [items, 'client_admin', '', false, true, '', '', '', { client_admin: true, spokesperson: true }];
  let index = 0;
  let calls = 0;
  const { PendingAccessView } = load('../src/components/master/PendingAccessView.tsx', {
    react: { ...React, useEffect() {}, useState(initial) {
      const slot = index++;
      if (slot >= states.length) states.push(initial);
      return [states[slot], value => { states[slot] = typeof value === 'function' ? value(states[slot]) : value; }];
    } },
    '../../services/invitationUrl': { invitationOrigin, buildInvitationUrl },
    '../../services/pendingAccessService': { pendingAccessService: { invitation: async () => {
      calls++;
      return { activationPath: path, expiresAt: '2026-12-10T00:00:00Z', accountChoice: true };
    } } },
    '../common/LoadingView': { LoadingView: () => React.createElement('div', { role: 'status' }) },
  });
  function render() {
    index = 0;
    return PendingAccessView({ client: { id: 'company', name: 'Empresa' }, onBack() {} });
  }
  return { render, calls: () => calls };
}

test('the pending access screen generates a Vercel link and never needs the current browser origin', () => configured(undefined, async () => {
  const view = pending();
  const button = elements(view.render()).find(node => node.type === 'button' && renderToStaticMarkup(node).includes('Generar enlace'));
  button.props.onClick();
  await new Promise(setImmediate);
  assert.equal(view.calls(), 1);
  const link = elements(view.render()).find(node => node.type === 'input' && node.props.readOnly);
  assert.equal(link.props.value, `https://vox-ready.vercel.app${path}`);
}));

test('an invalid invitation domain does not issue or replace a backend invitation', () => configured('https://empresa.cl/path', async () => {
  const view = pending();
  elements(view.render()).find(node => node.type === 'button' && renderToStaticMarkup(node).includes('Generar enlace')).props.onClick();
  await new Promise(setImmediate);
  assert.equal(view.calls(), 0);
  assert.match(renderToStaticMarkup(view.render()), /NEXT_PUBLIC_INVITATION_BASE_URL/);
}));
