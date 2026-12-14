import { test, expect } from '@playwright/test';
import { mkdir } from 'node:fs/promises';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';

const axeSource = fileURLToPath(new URL('../../node_modules/axe-core/axe.min.js', import.meta.url));
const personal = {
  sessionId: 'synthetic-report', status: 'completed', overallScore: 68,
  areaScores: [{ area: 'expression', value: 65 }, { area: 'voice', value: 70 },
    { area: 'coherence', value: 75 }, { area: 'empathy', value: 60 }],
  narrative: { strengths: [], improvements: [], crossSignal: '' },
  bodyContinuity: { referenceId: 'private-reference-id', referenceRevision: 5,
    policyFingerprint: 'private-policy-hash', userExcludedZones: ['torso'],
    global: { status: 'partial', bodyScore: 75, evaluatedZones: ['head'],
      zones: { head: { status: 'valid', score: 75 },
        shoulders: { status: 'unavailable', score: null, reason: 'not_detected' },
        torso: { status: 'unavailable', score: null, reason: 'user_excluded' } } } },
  metrics: { vision: { shoulderStabilityScore: 75, eyeContactPct: 66 }, audio: { wpmGlobal: 120 } },
};

async function setup(page, report) {
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  await page.route('**/v1/**', route => {
    const request = route.request();
    expect(request.headers().authorization).toBe('Bearer synthetic-report-browser-token');
    expect(new URL(request.url()).pathname).toBe('/v1/api/sessions/synthetic-report/report');
    return route.fulfill({ json: report });
  });
  return errors;
}

async function snapshot(page, testInfo, name) {
  const directory = process.env.T11_ARTIFACT_DIR || testInfo.outputDir;
  await mkdir(directory, { recursive: true });
  await page.screenshot({ path: join(directory, name), fullPage: true });
}

async function audit(page) {
  await page.addScriptTag({ path: axeSource });
  return page.evaluate(async () => {
    const result = await window.axe.run(document.querySelector('main'), {
      runOnly: { type: 'tag', values: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa'] },
    });
    return result.violations.map(issue => ({ id: issue.id, impact: issue.impact,
      targets: issue.nodes.map(node => ({ target: node.target.join(' '),
        text: document.querySelector(node.target[0])?.textContent?.trim().slice(0, 85),
        failure: node.failureSummary?.slice(0, 170) })) }));
  });
}

test('informe completo distingue evaluada, excluida y no observable sin mostrar IDs', async ({ page }, testInfo) => {
  const errors = await setup(page, personal);
  await page.goto('/');
  const card = page.getByRole('region', { name: 'Postura corporal' });
  await expect(card).toBeVisible();
  await expect(card).toContainText('75 / 100');
  await expect(card).toContainText('Excluida por ti');
  await expect(card).toContainText('No se pudo evaluar');
  await expect(card).not.toContainText('private-reference-id');
  await expect(card).not.toContainText('private-policy-hash');
  await snapshot(page, testInfo, 'informe-completo-desktop-1440.png');
  await page.setViewportSize({ width: 375, height: 812 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await snapshot(page, testInfo, 'informe-completo-mobile-375.png');
  expect(await audit(page)).toEqual([]);
  await page.getByRole('button', { name: /Detalles de la sesión/ }).click();
  await expect(page.getByText('Postura', { exact: false }).first()).toBeVisible();
  await page.waitForFunction(() => {
    const button = [...document.querySelectorAll('button')].find(item => item.textContent?.includes('Detalles de la sesión'));
    return button && getComputedStyle(button).backgroundColor === 'rgb(169, 68, 20)';
  });
  expect(await audit(page)).toEqual([]);
  expect(errors).toEqual([]);
});

test('informe coach usa el mismo estado por zona y conserva nota global observada', async ({ page }, testInfo) => {
  const errors = await setup(page, personal);
  await page.setViewportSize({ width: 768, height: 900 });
  await page.goto('/?view=coach');
  const card = page.getByRole('region', { name: 'Postura corporal' });
  await expect(card).toBeVisible();
  await expect(card).toContainText('Excluida por ti');
  await expect(card).toContainText('No se pudo evaluar');
  await snapshot(page, testInfo, 'informe-coach-tablet-768.png');
  expect(await audit(page)).toEqual([]);
  expect(errors).toEqual([]);
});

test('ausencia corporal y puntajes nulos permanecen no evaluables', async ({ page }) => {
  const errors = await setup(page, { ...personal, overallScore: null,
    areaScores: [{ area: 'expression', value: null }],
    bodyContinuity: { userExcludedZones: [], global: { status: 'unavailable', bodyScore: null,
      reason: 'insufficient_quality', zones: {} } }, metrics: { vision: { shoulderStabilityScore: null } } });
  await page.goto('/');
  const card = page.getByRole('region', { name: 'Postura corporal' });
  await expect(card).toContainText('No evaluable');
  await expect(card).not.toContainText('75 / 100');
  expect(errors).toEqual([]);
});

test('tarjeta e informe conservan contraste en modo oscuro', async ({ page }) => {
  const errors = await setup(page, personal);
  await page.goto('/');
  await expect(page.getByRole('region', { name: 'Postura corporal' })).toBeVisible();
  await page.evaluate(() => document.documentElement.setAttribute('data-theme', 'dark'));
  await page.waitForFunction(() => getComputedStyle(document.body).backgroundColor === 'rgb(21, 25, 29)');
  expect(await audit(page)).toEqual([]);
  await page.goto('/?view=coach');
  await expect(page.getByRole('region', { name: 'Postura corporal' })).toBeVisible();
  await page.evaluate(() => document.documentElement.setAttribute('data-theme', 'dark'));
  await page.waitForFunction(() => getComputedStyle(document.body).backgroundColor === 'rgb(21, 25, 29)');
  expect(await audit(page)).toEqual([]);
  expect(errors).toEqual([]);
});
