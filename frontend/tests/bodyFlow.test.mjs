import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import vm from 'node:vm';
import React from 'react';
import ts from 'typescript';

const require = createRequire(import.meta.url);
const source = readFileSync(new URL('../src/app/(spokesperson)/spokesperson/page.tsx', import.meta.url), 'utf8');
const compiled = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX, esModuleInterop: true } }).outputText;
const componentNames = ['HomePracticeView', 'ScenarioCatalog', 'TechConsentView', 'BodyCalibrationView', 'LiveSessionView', 'AnalyzingView', 'CoachReportView', 'FullVisumReportView', 'ProgressView', 'LessonView', 'PrivacyDataView', 'CancelExerciseModal', 'PlatformHeader', 'SectionNavigation', 'ProtectedRoute'];
const components = Object.fromEntries(componentNames.map(name => [name, function Stub() {}]));
function mount() {
  const hooks = []; let index = 0;
  const exports = {};
  const user = { userId: 'owner', clientId: 'company' };
  const imports = name => {
    if (name === 'react') return { ...React, useState(value) { const i = index++; if (!(i in hooks)) hooks[i] = value; return [hooks[i], next => { hooks[i] = next; }]; } };
    if (name === 'next/navigation') return { useRouter: () => ({}) };
    if (name.endsWith('/AuthContext')) return { useAuth: () => ({ user }) };
    const match = componentNames.find(component => name.endsWith('/' + component));
    if (match) return { [match]: components[match] };
    if (name === 'lucide-react') return {};
    return require(name);
  };
  vm.runInNewContext(`(function(require,module,exports){${compiled}\n})`, { window: { scrollTo() {} } })(imports, { exports }, exports);
  const content = exports.default().props.children.type;
  const nodes = node => React.isValidElement(node) ? [node, ...React.Children.toArray(node.props.children).flatMap(nodes)] : [];
  return { render() { index = 0; return nodes(content()); }, find(name) { return this.render().find(node => node.type === components[name]); } };
}
for (const required of [true, false]) {
  test(`real spokesperson page routes ${required ? 'marked session through body preparation' : 'legacy session directly to interview'}`, () => {
    const page = mount();
    page.find('HomePracticeView').props.onNavigate('u2');
    const setup = { sessionId: 'actual-session', scenarioId: 'chosen-scenario', bodyCalibration: { required, enabled: true }, status: 'created' };
    page.find('ScenarioCatalog').props.onSelected(setup);
    assert.equal(page.find('LiveSessionView'), undefined);
    page.find('TechConsentView').props.onBegin();
    if (required) {
      assert.equal(page.find('LiveSessionView'), undefined);
      assert.equal(page.find('BodyCalibrationView').props.setup.sessionId, 'actual-session');
      page.find('BodyCalibrationView').props.onBegin();
    }
    assert.equal(page.find('LiveSessionView').props.sessionId, 'actual-session');
  });
}
test('cancel from body preparation returns to catalog and discards active setup', () => {
  const page = mount();
  page.find('HomePracticeView').props.onNavigate('u2');
  page.find('ScenarioCatalog').props.onSelected({ sessionId: 'one', bodyCalibration: { required: true } });
  page.find('TechConsentView').props.onBegin();
  page.find('BodyCalibrationView').props.onCancel();
  assert.ok(page.find('ScenarioCatalog'));
  assert.equal(page.find('BodyCalibrationView'), undefined);
  assert.equal(page.find('LiveSessionView'), undefined);
});
test('changed processing conditions return the actual page to technical consent', () => {
  const page = mount();
  page.find('HomePracticeView').props.onNavigate('u2');
  page.find('ScenarioCatalog').props.onSelected({ sessionId: 'one', bodyCalibration: { required: true } });
  page.find('TechConsentView').props.onBegin();
  page.find('BodyCalibrationView').props.onReviewConsent({ sessionId: 'one', retentionPolicy: { version: 'new-policy' }, bodyCalibration: { required: true } });
  assert.equal(page.find('TechConsentView').props.setup.retentionPolicy.version, 'new-policy');
  assert.equal(page.find('LiveSessionView'), undefined);
});
