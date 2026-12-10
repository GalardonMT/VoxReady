import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import vm from 'node:vm';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import ts from 'typescript';
import { createScenarioStarter, createScheduledScenarioStarter } from '../src/services/scenarioStart.ts';

const require = createRequire(import.meta.url);
const scenario = {
  id: 'scenario-a', title: 'Escenario de prueba', context: 'Contexto completo', category: 'operational',
  difficulty: 'intermediate', audience: 'leadership', optics: 'empathetic', estimatedMinutes: 8,
  questionCount: 2, languages: ['es'], keyMessages: ['Mensaje clave'], redLines: ['No especular'],
};
const setup = { sessionId: 'session-a', scenarioId: scenario.id, questions: [{ text: 'Pregunta reservada' }] };
const tick = () => new Promise(resolve => setTimeout(resolve, 5));
const deferred = () => {
  let resolve, reject;
  const promise = new Promise((yes, no) => { resolve = yes; reject = no; });
  return { promise, resolve, reject };
};

function serviceFixture() {
  const calls = { list: [], detail: [], create: [], session: [], schedule: [] };
  return {
    calls,
    async listScenarios(filters) { calls.list.push(filters); return { items: [scenario], total: 30 }; },
    async getScenario(id, signal) { calls.detail.push({ id, signal }); return scenario; },
    async createSession(...args) { calls.create.push(args); return { sessionId: setup.sessionId, scenarioId: scenario.id }; },
    async getSession(...args) { calls.session.push(args); return setup; },
    async startSchedule(...args) { calls.schedule.push(args); return { sessionId: setup.sessionId, scenarioId: scenario.id, scheduleId: args[0] }; },
  };
}

function load(relative, imports, globals = {}) {
  const source = readFileSync(new URL(relative, import.meta.url), 'utf8');
  const compiled = ts.transpileModule(source, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX, esModuleInterop: true },
  }).outputText;
  const compiledModule = { exports: {} };
  vm.runInNewContext(`(function(require,module,exports){${compiled}\n})`, globals)(
    name => imports[name] ?? require(name), compiledModule, compiledModule.exports,
  );
  return compiledModule.exports;
}

function elements(tree) {
  if (!React.isValidElement(tree)) return [];
  return [tree, ...React.Children.toArray(tree.props.children).flatMap(elements)];
}
const words = node => typeof node === 'string' || typeof node === 'number'
  ? String(node) : React.isValidElement(node) ? React.Children.toArray(node.props.children).map(words).join('') : '';
function button(tree, label) {
  const found = elements(tree).find(node => node.type === 'button' && words(node) === label);
  assert.ok(found, `Missing button: ${label}`);
  return found;
}

// Exercise the real component's hooks, effects and callbacks, following the
// repository's VM test pattern. No DOM, media API, backend or external service.
function mount(name, props, service = serviceFixture()) {
  const hooks = [];
  const effects = [];
  let index = 0;
  const scrolls = [];
  let updates = 0;
  const react = {
    ...React,
    useState(initial) {
      const slot = index++;
      hooks[slot] ??= { value: typeof initial === 'function' ? initial() : initial };
      return [hooks[slot].value, value => {
        updates++;
        hooks[slot].value = typeof value === 'function' ? value(hooks[slot].value) : value;
      }];
    },
    useRef(initial) { const slot = index++; return hooks[slot] ??= { current: initial }; },
    useEffect(effect, deps) {
      const slot = index++;
      const previous = hooks[slot];
      if (!previous || deps.some((value, i) => !Object.is(value, previous.deps[i]))) {
        effects.push(() => {
          previous?.cleanup?.();
          hooks[slot] = { deps, cleanup: effect() };
        });
      }
    },
  };
  class ApiError extends Error { constructor(status) { super('Internal server detail'); this.problem = { status }; } }
  const imports = {
    react,
    './ScenarioCatalog.module.css': { __esModule: true, default: new Proxy({}, { get: (_target, key) => String(key) }) },
    './ScenarioDetailView.module.css': { __esModule: true, default: new Proxy({}, { get: (_target, key) => String(key) }) },
    './SpokespersonLoadingView': { SpokespersonLoadingView: ({ title }) => React.createElement('div', { role: 'status' }, title) },
    '../../context/I18nContext': { useI18n: () => ({ t: { L: { u2: { search: 'Buscar escenario' } } } }) },
    '../../context/AuthContext': { useAuth: () => ({ user: { userId: 'speaker', clientId: 'company', preferredLanguage: 'es' } }) },
    '../../services/sessionFlowService': { sessionFlowService: service },
    '../../services/scenarioStart': { createScenarioStarter, createScheduledScenarioStarter },
    '../../services/progressService': { progressService: { startSchedule: (...args) => service.startSchedule(...args) } },
    '../../services/apiClient': { ApiError },
    '../../services/masterTopicService': { masterTopicLabels: {
      category: { operational: 'Operativa' }, difficulty: { intermediate: 'Intermedio' },
      audience: { leadership: 'Dirección' }, optics: { empathetic: 'Empática' },
    } },
  };
  const globals = { AbortController, crypto, setTimeout, clearTimeout,
    window: { scrollY: 180, scrollTo: value => scrolls.push(value) } };
  const detailExports = load('../src/components/spokesperson/ScenarioDetailView.tsx', imports, globals);
  imports['./ScenarioDetailView'] = detailExports;
  const component = name === 'ScenarioDetailView' ? detailExports[name]
    : load('../src/components/spokesperson/ScenarioCatalog.tsx', imports, globals)[name];
  return {
    service, ApiError, scrolls, updates: () => updates,
    render() {
      index = 0;
      const tree = component(props);
      for (const node of elements(tree)) {
        if (typeof node.type === 'string' && typeof node.props.ref === 'function') node.props.ref({ focus() {} });
      }
      effects.splice(0).forEach(effect => effect());
      return tree;
    },
    unmount() { hooks.forEach(hook => hook?.cleanup?.()); },
  };
}

test('opening and leaving detail preserves catalog filters, search, page and scroll without creating a session', async () => {
  const view = mount('ScenarioCatalog', { onSelected() { assert.fail('Must not navigate to consent'); } });
  view.render(); await tick();
  button(view.render(), 'Operativa').props.onClick();
  view.render(); await tick();
  elements(view.render()).find(node => node.type === 'input').props.onChange({ target: { value: 'servicio' } });
  view.render(); await new Promise(resolve => setTimeout(resolve, 270));
  button(view.render(), 'Siguiente').props.onClick();
  view.render(); await new Promise(resolve => setTimeout(resolve, 270));
  const requests = view.service.calls.list.length;
  button(view.render(), 'Ver escenario').props.onClick({ currentTarget: { focus() {} } });
  const detail = view.render();
  assert.equal(detail.props.scenarioId, scenario.id);
  assert.equal(view.service.calls.create.length, 0);
  assert.equal(view.service.calls.session.length, 0);
  detail.props.onBack();
  const catalog = view.render();
  assert.equal(elements(catalog).find(node => node.type === 'input').props.value, 'servicio');
  assert.match(button(catalog, 'Operativa').props.className, /on/);
  assert.match(words(catalog), /Página 2 de 4/);
  assert.equal(view.service.calls.list.length, requests);
  assert.equal(view.scrolls.at(-1).top, 180);
  view.unmount();
});

test('a catalog failure can be retried without changing filters or starting a practice', async () => {
  const service = serviceFixture();
  let attempts = 0;
  const list = service.listScenarios;
  service.listScenarios = async filters => {
    attempts++;
    if (attempts === 1) throw new Error('Internal SQL detail');
    return list(filters);
  };
  const view = mount('ScenarioCatalog', { onSelected() { assert.fail('Catalog retry started a practice'); } }, service);
  view.render(); await tick();
  assert.match(words(view.render()), /No se pudo cargar el catálogo/);
  assert.doesNotMatch(words(view.render()), /Internal SQL detail|Escenario de prueba/);
  button(view.render(), 'Reintentar').props.onClick(); view.render(); await tick();
  assert.ok(button(view.render(), 'Ver escenario'));
  assert.equal(attempts, 2);
  assert.equal(service.calls.create.length, 0);
  view.unmount();
});

test('detail fetches preparation only, escapes text and never displays question text', async () => {
  const service = serviceFixture();
  service.getScenario = async () => ({ ...scenario, context: '<img src=x onerror=alert(1)>', questions: setup.questions });
  const view = mount('ScenarioDetailView', { scenarioId: scenario.id, onBack() {}, onStart() {}, starting: false, startError: '' }, service);
  view.render(); await tick();
  const html = renderToStaticMarkup(view.render());
  assert.match(html, /Mensaje clave/);
  assert.match(html, /No especular/);
  assert.match(html, /&lt;img/);
  assert.doesNotMatch(html, /Pregunta reservada|<img/);
  assert.equal(service.calls.create.length, 0);
  assert.equal(service.calls.session.length, 0);
  assert.equal(button(view.render(), 'Empezar escenario').props.disabled, false);
  view.unmount();
});

test('load failures show safe retry feedback and ignore responses after leaving detail', async () => {
  const service = serviceFixture();
  service.getScenario = async () => { throw new Error('SQL secret'); };
  const view = mount('ScenarioDetailView', { scenarioId: scenario.id, starting: false, startError: '', onBack() {}, onStart() {} }, service);
  view.render(); await tick();
  assert.match(words(view.render()), /No pudimos cargar/);
  assert.doesNotMatch(words(view.render()), /SQL secret/);
  const pending = deferred();
  let signal;
  service.getScenario = async (_id, abort) => { signal = abort; return pending.promise; };
  button(view.render(), 'Reintentar').props.onClick();
  view.render();
  view.unmount();
  const updates = view.updates();
  assert.equal(signal.aborted, true);
  pending.resolve(scenario); await tick();
  assert.equal(view.updates(), updates);
});

test('zero questions prevent starting; empty preparation lists are explicit', async () => {
  const service = serviceFixture();
  service.getScenario = async () => ({ ...scenario, questionCount: 0, keyMessages: [], redLines: [] });
  const view = mount('ScenarioDetailView', { scenarioId: scenario.id, starting: false, startError: '', onBack() {}, onStart() {} }, service);
  view.render(); await tick();
  assert.equal(button(view.render(), 'Empezar escenario').props.disabled, true);
  assert.match(words(view.render()), /No hay mensajes clave configurados/);
  assert.match(words(view.render()), /No hay líneas rojas configuradas/);
  view.unmount();
});

test('double clicks start one session and reach consent once', async () => {
  const service = serviceFixture();
  const pending = deferred();
  service.createSession = (...args) => { service.calls.create.push(args); return pending.promise; };
  const selected = [];
  const view = mount('ScenarioCatalog', { onSelected: value => selected.push(value) }, service);
  view.render(); await tick();
  button(view.render(), 'Ver escenario').props.onClick({ currentTarget: {} });
  const detail = view.render();
  detail.props.onStart(scenario); detail.props.onStart(scenario);
  assert.equal(service.calls.create.length, 1);
  assert.equal(view.render().props.starting, true);
  pending.resolve({ sessionId: setup.sessionId, scenarioId: scenario.id }); await tick();
  assert.deepEqual(selected, [setup]);
  view.unmount();
});

test('leaving during preparation prevents late navigation and further session requests', async () => {
  const service = serviceFixture();
  const pending = deferred();
  service.createSession = () => pending.promise;
  const view = mount('ScenarioCatalog', { onSelected() { assert.fail('Stale navigation'); } }, service);
  view.render(); await tick();
  button(view.render(), 'Ver escenario').props.onClick({ currentTarget: {} });
  view.render().props.onStart(scenario);
  view.unmount();
  const updates = view.updates();
  pending.resolve({ sessionId: setup.sessionId, scenarioId: scenario.id }); await tick();
  assert.equal(service.calls.session.length, 0);
  assert.equal(view.updates(), updates);
});

test('a scenario withdrawn before starting stays on detail with safe feedback', async () => {
  const service = serviceFixture();
  const view = mount('ScenarioCatalog', { onSelected() { assert.fail('Unavailable scenario reached consent'); } }, service);
  service.createSession = async () => { throw new view.ApiError(404); };
  view.render(); await tick();
  button(view.render(), 'Ver escenario').props.onClick({ currentTarget: {} });
  view.render().props.onStart(scenario); await tick();
  assert.match(view.render().props.startError, /ya no está disponible para tu empresa/);
  assert.equal(view.render().props.starting, false);
  assert.equal(service.calls.session.length, 0);
  view.unmount();
});

test('ambiguous POST failures reuse the idempotency key, scoped to request and starter instance', async () => {
  const service = serviceFixture();
  let fail = true;
  const create = service.createSession;
  service.createSession = async (...args) => {
    const result = await create(...args);
    if (fail) { fail = false; throw new Error('Lost response'); }
    return result;
  };
  let sequence = 0;
  const starter = createScenarioStarter(service, () => `key-${++sequence}`);
  await assert.rejects(starter.start(scenario.id, 'es'));
  assert.equal(await starter.start(scenario.id, 'es'), setup);
  assert.equal(service.calls.create[0][1], service.calls.create[1][1]);
  await createScenarioStarter(service, () => 'other-user-key').start(scenario.id, 'es');
  assert.equal(service.calls.create.at(-1)[1], 'other-user-key');
});

test('failure after session creation retries the existing session without another POST', async () => {
  const service = serviceFixture();
  const get = service.getSession;
  let fail = true;
  service.getSession = async (...args) => {
    if (fail) { fail = false; throw new Error('Read failed'); }
    return get(...args);
  };
  const starter = createScenarioStarter(service);
  await assert.rejects(starter.start(scenario.id, 'es'));
  assert.equal(await starter.start(scenario.id, 'es'), setup);
  assert.equal(service.calls.create.length, 1);
});

test('unexpected scenario or session identifiers never advance to consent', async () => {
  for (const value of [{ ...setup, scenarioId: 'other-scenario' }, { ...setup, sessionId: 'other-session' }, { ...setup, questions: [] }]) {
    const service = serviceFixture();
    service.getSession = async () => value;
    await assert.rejects(createScenarioStarter(service).start(scenario.id, 'es'));
  }
  const service = serviceFixture();
  service.createSession = async () => ({ sessionId: 'other', scenarioId: 'other-scenario' });
  await assert.rejects(createScenarioStarter(service).start(scenario.id, 'es'));
  assert.equal(service.calls.session.length, 0);
});

test('detail service requests private data without caching and rejects incomplete responses', async () => {
  const calls = [];
  let response = scenario;
  const { sessionFlowService } = load('../src/services/sessionFlowService.ts', {
    './apiClient': { apiFetch: async (...args) => { calls.push(args); return response; } },
  });
  assert.equal(await sessionFlowService.getScenario('id/with slash'), scenario);
  assert.equal(calls[0][0], '/scenarios/id%2Fwith%20slash');
  assert.equal(calls[0][1].cache, 'no-store');
  response = { ...scenario, keyMessages: undefined };
  await assert.rejects(sessionFlowService.getScenario(scenario.id), /no está disponible/);
});

test('microlesson entry opens detail immediately without creating a session', () => {
  const view = mount('ScenarioCatalog', { initialScenarioId: scenario.id, onSelected() { assert.fail('Early consent'); } });
  assert.equal(view.render().props.scenarioId, scenario.id);
  assert.equal(view.service.calls.create.length, 0);
  assert.equal(view.service.calls.schedule.length, 0);
  view.unmount();
});

test('scheduled entry opens detail first and starts only the linked appointment on confirmation', async () => {
  const selected = [];
  const view = mount('ScenarioCatalog', { initialScenarioId: scenario.id, scheduleId: 'schedule-a', onSelected: value => selected.push(value) });
  const detail = view.render();
  assert.equal(detail.props.scenarioId, scenario.id);
  assert.equal(view.service.calls.schedule.length, 0);
  detail.props.onStart(scenario); detail.props.onStart(scenario);
  await tick();
  assert.deepEqual(view.service.calls.schedule, [['schedule-a', scenario.id]]);
  assert.equal(view.service.calls.create.length, 0);
  assert.deepEqual(selected, [setup]);
  view.unmount();
});

test('leaving scheduled detail for the catalog removes the appointment context', async () => {
  const view = mount('ScenarioCatalog', { initialScenarioId: scenario.id, scheduleId: 'schedule-a', onSelected() {} });
  view.render().props.onBack();
  view.render(); await tick();
  button(view.render(), 'Ver escenario').props.onClick({ currentTarget: {} });
  view.render().props.onStart(scenario); await tick();
  assert.equal(view.service.calls.schedule.length, 0);
  assert.equal(view.service.calls.create.length, 1);
  view.unmount();
});

test('scheduled retry reuses its session and never falls back to an unrelated practice', async () => {
  const service = serviceFixture();
  const get = service.getSession;
  let fail = true;
  service.getSession = async (...args) => {
    if (fail) { fail = false; throw new Error('Read failed'); }
    return get(...args);
  };
  const starter = createScheduledScenarioStarter(service, service, 'schedule-a');
  await assert.rejects(starter.start(scenario.id, 'es'));
  assert.equal(await starter.start(scenario.id, 'es'), setup);
  assert.equal(service.calls.schedule.length, 1);
  assert.equal(service.calls.create.length, 0);
  service.startSchedule = async () => ({ sessionId: setup.sessionId, scenarioId: scenario.id, scheduleId: 'other-schedule' });
  await assert.rejects(createScheduledScenarioStarter(service, service, 'schedule-a').start(scenario.id, 'es'));
});

test('schedule start sends the reviewed scenario and retains compatibility without a body', async () => {
  const calls = [];
  const { progressService } = load('../src/services/progressService.ts', {
    './apiClient': { apiFetch: async (...args) => { calls.push(args); return {}; } },
  });
  await progressService.startSchedule('schedule/one', scenario.id);
  await progressService.startSchedule('schedule/one');
  assert.equal(calls[0][0], '/me/schedule/schedule%2Fone/start');
  assert.equal(calls[0][1].method, 'POST');
  assert.deepEqual(JSON.parse(calls[0][1].body), { scenarioId: scenario.id });
  assert.equal(calls[1][1].body, undefined);
});


test('UUID casing differences prepare the first attempt without a second click', async () => {
  const scenarioId = 'aabbccdd-1234-4abc-8def-abcdef123456';
  const sessionId = '10203040-aabb-4ccd-8eef-123456abcdef';
  for (const selected of [scenarioId, scenarioId.toUpperCase()]) {
    for (const stored of [scenarioId, scenarioId.toUpperCase()]) {
      let posts = 0, reads = 0;
      const service = {
        async createSession() { posts++; return { sessionId, scenarioId }; },
        async getSession(id) {
          reads++;
          assert.equal(id, sessionId);
          return { sessionId: sessionId.toUpperCase(), scenarioId: stored, questions: [{ text: 'Reserved' }] };
        },
      };
      const result = await createScenarioStarter(service).start(selected, 'es');
      assert.equal(result.scenarioId, stored);
      assert.equal(posts, 1);
      assert.equal(reads, 1);
    }
  }
});

test('equivalent scenario UUID casing shares the pending request and recovery state', async () => {
  const scenarioId = 'aabbccdd-1234-4abc-8def-abcdef123456';
  const sessionId = '10203040-aabb-4ccd-8eef-123456abcdef';
  const created = deferred(); let posts = 0, reads = 0, keys = 0;
  const starter = createScenarioStarter({
    createSession() { posts++; return created.promise; },
    async getSession() {
      reads++;
      if (reads === 1) throw new Error('Read failed');
      return { sessionId, scenarioId, questions: [{ text: 'Reserved' }] };
    },
  }, () => `key-${++keys}`);
  const first = starter.start(scenarioId.toUpperCase(), 'es');
  const concurrent = starter.start(scenarioId, 'es');
  const outcomes = Promise.allSettled([first, concurrent]);
  created.resolve({ sessionId, scenarioId });
  await outcomes;
  assert.equal(concurrent, first);
  await assert.rejects(first, /Read failed/);
  await starter.start(scenarioId, 'es');
  assert.equal(posts, 1);
  assert.equal(reads, 2);
  assert.equal(keys, 1);
});

test('scheduled UUID casing preserves the appointment identity on the first attempt', async () => {
  const scheduleId = 'abcdef01-1234-4abc-8def-abcdef123456';
  const scenarioId = 'aabbccdd-1234-4abc-8def-abcdef123456';
  const sessionId = '10203040-aabb-4ccd-8eef-123456abcdef';
  let posts = 0;
  const starter = createScheduledScenarioStarter({
    async getSession() { return { sessionId, scenarioId, questions: [{ text: 'Reserved' }] }; },
  }, {
    async startSchedule(id, selected) {
      posts++;
      assert.equal(id, scheduleId.toUpperCase());
      assert.equal(selected, scenarioId.toUpperCase());
      return { scheduleId, scenarioId, sessionId };
    },
  }, scheduleId.toUpperCase());
  await starter.start(scenarioId.toUpperCase(), 'es');
  assert.equal(posts, 1);
});

test('case tolerance never accepts a different UUID or changes opaque identifier semantics', async () => {
  const scenarioId = 'aabbccdd-1234-4abc-8def-abcdef123456';
  const sessionId = '10203040-aabb-4ccd-8eef-123456abcdef';
  for (const value of [
    { sessionId, scenarioId: 'aabbccdd-1234-4abc-8def-abcdef123457' },
    { sessionId: '10203040-aabb-4ccd-8eef-123456abcdee', scenarioId },
  ]) {
    await assert.rejects(createScenarioStarter({
      async createSession() { return { sessionId, scenarioId }; },
      async getSession() { return { ...value, questions: [{ text: 'Reserved' }] }; },
    }).start(scenarioId, 'es'));
  }
  await assert.rejects(createScenarioStarter({
    async createSession() { return { sessionId: 'session-a', scenarioId: 'SCENARIO-A' }; },
    async getSession() { assert.fail('Different opaque IDs must not continue'); },
  }).start('scenario-a', 'es'));
  await assert.rejects(createScheduledScenarioStarter({
    async createSession() { return { sessionId, scenarioId }; },
    async getSession() { return { sessionId, scenarioId, questions: [{ text: 'Reserved' }] }; },
  }, {
    async startSchedule() { return { scheduleId: 'other-appointment', sessionId, scenarioId }; },
  }, 'expected-appointment').start(scenarioId, 'es'));
});
