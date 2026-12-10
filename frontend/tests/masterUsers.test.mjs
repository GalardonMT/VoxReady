import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import ts from 'typescript';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { invitationOrigin, buildInvitationUrl } from '../src/services/invitationUrl.ts';

const require = createRequire(import.meta.url);
const token = 'm'.repeat(43);
const link = `https://vox-ready.vercel.app/activate/#${token}`;

function load(path, imports = {}, globals = {}) {
  const compiled = ts.transpileModule(readFileSync(new URL(path, import.meta.url), 'utf8'), {
    compilerOptions: { module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX, esModuleInterop: true },
  }).outputText;
  const exports = {};
  new Function('require', 'exports', ...Object.keys(globals), compiled)(
    name => imports[name] ?? require(name), exports, ...Object.values(globals));
  return exports;
}

function elements(node) {
  return !React.isValidElement(node) ? [] : [node, ...React.Children.toArray(node.props.children).flatMap(elements)];
}
const flush = () => new Promise(setImmediate);
const matches = (node, text) => node.type === 'button' && renderToStaticMarkup(node).includes(text);

test('Usuarios has one destination for each role and preserves clients as its initial view', () => {
  let section = 'clients';
  const { UsersManagerView } = load('../src/components/master/UsersManagerView.tsx', {
    react: { ...React, useState: () => [section, value => { section = value; }] },
    '../../services/clientService': {},
    './ClientManagerView': { ClientManagerView: () => React.createElement('div', null, 'CLIENT_VIEW') },
    './ClientSpokespersonsView': {}, './PendingAccessView': {},
    './MasterUsersView': { MasterUsersView: () => React.createElement('div', null, 'MASTER_VIEW') },
    './UsersManagerView.module.css': {},
    '../common/LoadingView': { LoadingView: () => React.createElement('div') },
  });
  const first = UsersManagerView();
  const html = renderToStaticMarkup(first);
  assert.match(html, /Usuarios/);
  assert.match(html, /Clientes/);
  assert.match(html, /Voceros/);
  assert.match(html, /Maestros/);
  assert.match(html, /CLIENT_VIEW/);
  elements(first).find(node => matches(node, 'Maestros')).props.onClick();
  assert.match(renderToStaticMarkup(UsersManagerView()), /MASTER_VIEW/);
});

test('a company without an active administrator can invite either role from Voceros', () => {
  const company = { id: 'company', name: 'Empresa sin voceros', hasActiveAdmin: false };
  let values = ['spokespersons'];
  let index = 0;
  const hooks = { ...React, useEffect() {}, useState(initial) {
    const slot = index++;
    if (slot >= values.length) values.push(initial);
    return [values[slot], value => { values[slot] = typeof value === 'function' ? value(values[slot]) : value; }];
  } };
  const { PendingAccessView } = load('../src/components/master/PendingAccessView.tsx', {
    react: hooks,
    '../../services/pendingAccessService': {},
    '../../services/invitationUrl': {},
    '../common/LoadingView': { LoadingView: () => React.createElement('div', { role: 'status' }) },
  });
  const { UsersManagerView } = load('../src/components/master/UsersManagerView.tsx', {
    react: hooks,
    '../../services/clientService': {},
    './ClientManagerView': {}, './ClientSpokespersonsView': {},
    './PendingAccessView': { PendingAccessView }, './MasterUsersView': {},
    './UsersManagerView.module.css': {},
    '../common/LoadingView': { LoadingView: () => React.createElement('div') },
  });
  const Voceros = elements(UsersManagerView()).find(node => typeof node.type === 'function' && node.type.name === 'SpokespersonManagement').type;
  function render() { index = 0; return Voceros(); }
  values = [[company], '', false, true, '', 'select', 0];
  assert.equal(elements(render()).find(node => matches(node, 'Invitar vocero')).props.disabled, true);
  values[1] = company.id;
  const selected = render();
  assert.equal(elements(selected).find(node => matches(node, 'Ver voceros')).props.disabled, true);
  const invite = elements(selected).find(node => matches(node, 'Invitar vocero'));
  assert.equal(invite.props.disabled, false);
  invite.props.onClick();
  const panel = render();
  assert.equal(panel.type, PendingAccessView);
  assert.equal(panel.props.client, company);
  assert.equal(panel.props.initialRole, 'spokesperson');
  assert.equal(panel.props.backLabel, 'Volver a voceros');
  panel.props.onBack();
  assert.equal(values[5], 'select');
  assert.equal(values[2], true);
  assert.equal(values[6], 1);

  values = [[], 'spokesperson', '', false, true]; index = 0;
  let access = PendingAccessView(panel.props);
  const role = elements(access).find(node => node.type === 'select');
  assert.equal(role.props.value, 'spokesperson');
  assert.deepEqual(elements(role).filter(node => node.type === 'option').map(node => node.props.value), ['client_admin', 'spokesperson']);
  role.props.onChange({ target: { value: 'client_admin' } });
  index = 0; access = PendingAccessView(panel.props);
  assert.equal(elements(access).find(node => node.type === 'select').props.value, 'client_admin');
  assert.ok(elements(access).find(node => matches(node, 'Volver a voceros')));
});

function masterView({ confirm = true, acknowledged = true, available = true, initialLink = '', items = [] } = {}) {
  const data = { masters: [{ id: 'actor', displayName: 'Maestro existente', email: 'actor@example.invalid' }],
    items, creationAvailable: available, activationAvailable: available };
  const values = [data, 'Nuevo maestro', acknowledged, false, true, '', '', initialLink, '', 0];
  let index = 0;
  const calls = [];
  const prompts = [];
  const copied = [];
  const { MasterUsersView } = load('../src/components/master/MasterUsersView.tsx', {
    react: { ...React, useEffect() {}, useState(initial) {
      const slot = index++;
      if (slot >= values.length) values.push(initial);
      return [values[slot], value => { values[slot] = typeof value === 'function' ? value(values[slot]) : value; }];
    } },
    '../../services/masterUserService': { masterUserService: {
      create: async (...args) => { calls.push(['create', ...args]); return { id: 'new', displayName: args[0], state: 'pending', role: 'master_config', clientId: null }; },
      invitation: async (...args) => { calls.push(['invitation', ...args]); return { activationPath: `/activate/#${token}`, expiresAt: '2027-01-01T00:00:00Z' }; },
    } },
    '../../services/invitationUrl': { invitationOrigin, buildInvitationUrl },
    './UsersManagerView.module.css': {},
    '../common/LoadingView': { LoadingView: () => React.createElement('div') },
  }, {
    window: { confirm: message => { prompts.push(message); return confirm; } },
    navigator: { clipboard: { writeText: async value => { copied.push(value); } } },
  });
  return { calls, prompts, copied, render() { index = 0; return MasterUsersView(); } };
}

test('master creation requires acknowledgement and explicit confirmation of global privileges', async () => {
  for (const options of [{ acknowledged: false }, { confirm: false }, { available: false }]) {
    const view = masterView(options);
    elements(view.render()).find(node => node.type === 'form').props.onSubmit({ preventDefault() {} });
    await flush();
    assert.deepEqual(view.calls, []);
  }
  const view = masterView();
  elements(view.render()).find(node => node.type === 'form').props.onSubmit({ preventDefault() {} });
  await flush();
  assert.deepEqual(view.calls, [['create', 'Nuevo maestro', true]]);
  assert.match(view.prompts[0], /todas las empresas/);
  assert.match(view.prompts[0], /crear otros maestros/);
  assert.match(renderToStaticMarkup(view.render()), /Acceso maestro pendiente creado/);
});

test('generating or replacing an invitation warns before issuing the token', async () => {
  const item = { id: 'pending', displayName: 'Persona', state: 'expired', expiresAt: '2026-01-01T00:00:00Z' };
  const denied = masterView({ items: [item], confirm: false });
  elements(denied.render()).find(node => matches(node, 'Reemplazar enlace')).props.onClick();
  await flush();
  assert.deepEqual(denied.calls, []);
  const allowed = masterView({ items: [item] });
  elements(allowed.render()).find(node => matches(node, 'Reemplazar enlace')).props.onClick();
  await flush();
  assert.deepEqual(allowed.calls, [['invitation', 'pending', true]]);
  assert.match(allowed.prompts[0], /anterior quedará invalidado/);
  assert.equal(elements(allowed.render()).find(node => node.type === 'input' && node.props.readOnly).props.value, link);
});

test('sharing is manual and cancellation never copies a privileged invitation', async () => {
  for (const confirm of [false, true]) {
    const view = masterView({ confirm, initialLink: link });
    elements(view.render()).find(node => matches(node, 'Copiar para compartir')).props.onClick();
    await flush();
    assert.deepEqual(view.copied, confirm ? [link] : []);
    assert.match(view.prompts[0], /persona autorizada/);
    assert.deepEqual(view.calls, []);
  }
});

test('the master service never accepts a client or role assignment from the form', async () => {
  const calls = [];
  const { masterUserService } = load('../src/services/masterUserService.ts', {
    './apiClient': { apiFetch: async (...args) => { calls.push(args); return {}; } },
  });
  await masterUserService.create(' Persona ', true);
  await masterUserService.invitation('id/one', true);
  assert.deepEqual(JSON.parse(calls[0][1].body), { displayName: 'Persona', acknowledgeGlobalAccess: true });
  assert.equal(calls[1][0], '/api/master/users/masters/pending-accesses/id%2Fone/invitation');
  assert.deepEqual(JSON.parse(calls[1][1].body), { acknowledgeGlobalAccess: true });
});

test('the recipient sees the master scope and must confirm before activation', async () => {
  for (const confirmed of [false, true]) {
    const values = [{ role: 'master_config', accountChoice: true, activationAvailable: true }, null, 'Invitación', '', false, false];
    let index = 0;
    let activated = 0;
    let refreshed = 0;
    const selected = { username: 'new@example.invalid' };
    const { default: Page } = load('../src/app/(auth)/activate/page.tsx', {
      react: { ...React, useEffect() {}, useState(initial) {
        const slot = index++;
        if (slot >= values.length) values.push(initial);
        return [values[slot], value => { values[slot] = value; }];
      } },
      'next/link': ({ href, children }) => React.createElement('a', { href }, children),
      'next/image': () => React.createElement('span'),
      '@azure/msal-react': { useMsal: () => ({ instance: { getActiveAccount: () => selected,
        acquireTokenSilent: async request => { assert.equal(request.account, selected); return { accessToken: 'verified-test-token' }; } }, accounts: [selected], inProgress: 'none' }) },
      '@azure/msal-browser': { InteractionStatus: { None: 'none' } },
      '../../../services/authConfig': { isAzureConfigured: true, loginRequest: {}, loginRedirectRequest: {} },
      '../../../context/AuthContext': { useAuth: () => ({ refreshProfile: async () => { refreshed++; } }) },
      '../../../services/accessDiagnosticStep': { accessDiagnosticStep: task => task() },
      '../../../services/pendingAccessService': { completeInvitation: async (secret, bearer, acknowledgement) => {
        assert.equal(secret, token); assert.equal(bearer, 'verified-test-token'); assert.equal(acknowledgement, true); activated++;
      } },
      './activation.module.css': {},
    }, { window: { confirm: () => confirmed, location: { hash: `#${token}`, pathname: '/activate/' }, history: { replaceState() {} } } });
    const recipient = elements(Page()).find(node => typeof node.type === 'function' && node.type.name === 'EntraActivation').type;
    index = 0;
    const view = recipient();
    assert.match(renderToStaticMarkup(view), /Acceso de configurador maestro/);
    assert.match(renderToStaticMarkup(view), /administrar todas las empresas/);
    elements(view).find(node => matches(node, 'Activar acceso')).props.onClick();
    await flush();
    assert.equal(activated, confirmed ? 1 : 0);
    assert.equal(refreshed, confirmed ? 1 : 0);
  }
});
