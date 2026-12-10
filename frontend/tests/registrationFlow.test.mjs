import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import ts from 'typescript';

const require = createRequire(import.meta.url);
const invitationUrl = `https://voxready.example/activate/#${'x'.repeat(43)}`;

function load(relative, imports, globals = {}) {
  const compiled = ts.transpileModule(readFileSync(new URL(relative, import.meta.url), 'utf8'), {
    compilerOptions: { module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX, esModuleInterop: true },
  }).outputText;
  const exports = {};
  new Function('require', 'exports', ...Object.keys(globals), compiled)(
    name => imports[name] ?? require(name), exports, ...Object.values(globals));
  return exports;
}

const authConfig = load('../src/services/authConfig.ts', {
  '@azure/msal-browser': { PublicClientApplication: class {}, LogLevel: {} },
});

function elements(node) {
  if (Array.isArray(node)) return node.flatMap(elements);
  return !React.isValidElement(node) ? [] : [node, ...React.Children.toArray(node.props.children).flatMap(elements)];
}

const textOf = node => renderToStaticMarkup(node);
const flush = () => new Promise(resolve => setImmediate(resolve));

function activation({ role = 'client_admin', account = null, inProgress = 'none', rejectRedirect = false } = {}) {
  const calls = [];
  const states = [{ role, accountChoice: true, activationAvailable: true }, null,
    'Crea tu cuenta en Microsoft', '', false, false];
  let index = 0;
  const { default: Page } = load('../src/app/(auth)/activate/page.tsx', {
    react: { ...React, useEffect() {}, useState(initial) {
      const slot = index++;
      if (!(slot in states)) states[slot] = initial;
      return [states[slot], value => { states[slot] = value; }];
    } },
    'next/link': { __esModule: true, default: ({ children, ...props }) => React.createElement('a', props, children) },
    'next/image': { __esModule: true, default: () => null },
    '@azure/msal-react': { useMsal: () => ({ accounts: account ? [account] : [], inProgress,
      instance: { getActiveAccount: () => account, loginRedirect: async request => {
        calls.push(['redirect', request]);
        if (rejectRedirect) throw new Error('redirect failed');
      } } }) },
    '@azure/msal-browser': { InteractionStatus: { None: 'none' } },
    '../../../services/authConfig': { ...authConfig, isAzureConfigured: true },
    '../../../context/AuthContext': { useAuth: () => ({ refreshProfile: async () => { calls.push(['refresh']); } }) },
    '../../../services/accessDiagnosticStep': {},
    '../../../services/pendingAccessService': {
      completeInvitation: async (...args) => { calls.push(['activate', ...args]); },
    },
    './activation.module.css': {},
  }, { window: { location: { href: invitationUrl } } });
  return {
    calls,
    render() {
      index = 0;
      const flow = elements(Page()).find(node => typeof node.type === 'function' && node.type.name === 'EntraActivation');
      return flow.type();
    },
    click(label) {
      const button = elements(this.render()).find(node => node.type === 'button' && textOf(node).includes(label));
      assert.ok(button, `Missing button: ${label}`);
      button.props.onClick();
    },
  };
}

test('invitation registration requests account creation for each role and preserves the complete return URL', async () => {
  for (const role of ['client_admin', 'spokesperson', 'master_config']) {
    const view = activation({ role });
    view.click('Crear mi cuenta en Microsoft');
    await flush();
    assert.equal(view.calls.length, 1, 'Registration must not consume the invitation');
    const [, request] = view.calls[0];
    assert.equal(request.prompt, 'create');
    assert.deepEqual(request.scopes, authConfig.loginRedirectRequest.scopes);
    assert.equal(request.redirectStartPage, invitationUrl);
    assert.equal('extraQueryParameters' in request, false, 'Invitation secret stays out of identity-provider query parameters');
  }
});

test('existing accounts can explicitly choose sign-in without changing the regular login request', async () => {
  const view = activation();
  view.click('Ya tengo una cuenta de Microsoft');
  await flush();
  assert.equal(view.calls[0][1].prompt, 'select_account');
  assert.equal(view.calls[0][1].redirectStartPage, invitationUrl);
  assert.equal(authConfig.loginRedirectRequest.prompt, 'select_account');
});

test('a cached account does not remove the option to create a new account', async () => {
  const view = activation({ account: { username: 'existing@example.test' } });
  view.click('Crear mi cuenta en Microsoft');
  view.click('Cambiar cuenta de Microsoft');
  await flush();
  assert.deepEqual(view.calls.map(([, request]) => request.prompt), ['create', 'select_account']);
});

test('authentication controls are disabled while Microsoft is processing an interaction', () => {
  const view = activation({ inProgress: 'login' });
  const buttons = elements(view.render()).filter(node => node.type === 'button');
  assert.equal(buttons.length, 2);
  assert.ok(buttons.every(button => button.props.disabled));
});

test('a failed registration redirect reports an error and leaves the invitation unconsumed', async () => {
  const view = activation({ rejectRedirect: true });
  view.click('Crear mi cuenta en Microsoft');
  await flush();
  assert.match(textOf(view.render()), /No se pudo abrir Microsoft Entra/);
  assert.equal(view.calls.length, 1);
});
