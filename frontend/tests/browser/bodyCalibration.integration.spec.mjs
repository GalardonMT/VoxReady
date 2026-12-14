import { test, expect } from '@playwright/test';
import { mkdir } from 'node:fs/promises';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';

const axeSource = fileURLToPath(new URL('../../node_modules/axe-core/axe.min.js', import.meta.url));

async function screenshot(page, testInfo, name) {
  const directory = process.env.T11_ARTIFACT_DIR || testInfo.outputDir;
  await mkdir(directory, { recursive: true });
  await page.screenshot({ path: join(directory, name), fullPage: true });
}

async function audit(page) {
  await page.addScriptTag({ path: axeSource });
  return page.evaluate(async () => {
    const result = await window.axe.run(document.querySelector('[aria-label="Preparación corporal"]'), {
      runOnly: { type: 'tag', values: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa'] },
    });
    return result.violations.map(issue => ({ id: issue.id, impact: issue.impact,
      targets: issue.nodes.map(node => ({ target: node.target.join(' '),
        text: document.querySelector(node.target[0])?.textContent?.trim().slice(0, 60),
        failure: node.failureSummary?.slice(0, 170) })) }));
  });
}

async function prepare(page, { reference = null } = {}) {
  const state = { fixed: false, evaluations: [], selections: [], consent: 0, routes: [] };
  await page.addInitScript(() => {
    window.__bodyTracks = [];
    navigator.mediaDevices.getUserMedia = async constraints => {
      if (constraints.audio !== false) throw Error('La calibración solicitó micrófono.');
      const canvas = document.createElement('canvas');
      canvas.width = 640; canvas.height = 360;
      const context = canvas.getContext('2d');
      context.fillStyle = '#345267'; context.fillRect(0, 0, 640, 360);
      context.fillStyle = '#efb58f'; context.fillRect(260, 90, 120, 185);
      const stream = canvas.captureStream(2);
      window.__bodyTracks.push(...stream.getTracks());
      return stream;
    };
    navigator.mediaDevices.enumerateDevices = async () => [
      { kind: 'videoinput', deviceId: 'synthetic-camera', label: 'Cámara simulada' },
    ];
  });
  await page.route('**/v1/**', async route => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    state.routes.push(`${request.method()} ${path}`);
    if (request.headers().authorization !== 'Bearer synthetic-body-browser-token')
      throw Error('La solicitud no usó el cliente autenticado.');
    if (path.endsWith('/body-baselines/current')) return route.fulfill({ json: {
      reference, activeRevision: reference?.revision ?? 0,
    } });
    if (path.endsWith('/consent')) {
      const body = request.postDataJSON();
      expect(body.acceptBodyCalibrationProcessing).toBe(true);
      expect(body.bodyCalibrationNoticeVersion).toBe('body-calibration-v1');
      state.consent += 1;
      return route.fulfill({ json: { status: 'consented' } });
    }
    if (path.endsWith('/body-calibration/evaluations')) {
      const body = request.postDataJSON();
      expect(body.samples.length).toBe(body.purpose === 'recheck' ? 50 : 70);
      expect(body.samples.every((sample, index) => sample.sequenceNo === index
        && sample.phase === (index < 20 ? 'comfortable' : 'speaking')
        && Math.abs(sample.timestampMs - index * 500) <= 150
        && typeof sample.jpegBase64 === 'string' && sample.jpegBase64.length > 0)).toBe(true);
      state.evaluations.push({ purpose: body.purpose, count: body.samples.length,
        excludedZones: body.excludedZones, protocol: body.captureProtocolVersion });
      return route.fulfill({ json: { status: 'partial', evaluationReceipt: 'synthetic-signed-receipt',
        measures: { head: { status: 'observed', reason: null }, shoulders: { status: 'observed', reason: null },
          torso: { status: 'unavailable', reason: 'not_detected' } } } });
    }
    if (path.endsWith('/body-reference')) {
      if (request.method() === 'PUT') {
        const body = request.postDataJSON();
        expect(request.headers()['idempotency-key']).toBeTruthy();
        state.selections.push(body);
        state.fixed = true;
      }
      return route.fulfill({ json: { bindingStatus: state.fixed ? 'fixed' : 'pending',
        mode: state.selections.at(-1)?.action === 'unavailable' ? 'unavailable' : 'personal' } });
    }
    throw Error(`Ruta de API inesperada: ${path}`);
  });
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  return { state, errors };
}

async function liveTracks(page) {
  return page.evaluate(() => window.__bodyTracks.filter(track => track.readyState === 'live').length);
}

test('primera referencia: 10 s cómoda, 25 s hablando y escenario solo tras confirmar', async ({ page }, testInfo) => {
  test.setTimeout(65000);
  const { state, errors } = await prepare(page);
  await page.goto('/');
  const register = page.getByRole('button', { name: 'Registrar postura · 35 s' });
  await expect(register).toBeVisible();
  await expect(page.getByText('Cámara activa', { exact: true }).first()).toBeVisible();
  await page.setViewportSize({ width: 1440, height: 900 });
  await screenshot(page, testInfo, 'calibracion-desktop-1440.png');
  expect(await audit(page)).toEqual([]);
  await page.getByRole('checkbox', { name: /Acepto procesar las imágenes/ }).check();
  await page.getByRole('checkbox', { name: 'Tronco' }).check();
  await register.click();
  await expect(page.getByRole('heading', { name: 'Habla con naturalidad · Paso 2 de 2' })).toBeVisible({ timeout: 17000 });
  await expect(page.getByText('Para organizar una tarea en equipo, propongo tres pasos:', { exact: false })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Comenzar escenario' })).toHaveCount(0);
  await expect(page.getByRole('button', { name: 'Comenzar escenario' })).toBeVisible({ timeout: 30000 });
  expect(await liveTracks(page)).toBe(0);
  expect(state.evaluations).toEqual([{ purpose: 'calibration', count: 70,
    excludedZones: ['torso'], protocol: 'capture-seated-v1' }]);
  await page.getByRole('button', { name: 'Comenzar escenario' }).click();
  await expect(page.getByRole('heading', { name: 'Entrevista iniciada' })).toBeVisible();
  expect(state.selections.at(-1)?.action).toBe('create_and_bind');
  expect(errors).toEqual([]);
});

test('reutilización: 10 s cómoda, 15 s hablando y elección explícita de zona', async ({ page }, testInfo) => {
  test.setTimeout(55000);
  const { state, errors } = await prepare(page, { reference: { id: 'stored-reference', revision: 3 } });
  await page.setViewportSize({ width: 768, height: 900 });
  await page.goto('/');
  const check = page.getByRole('button', { name: 'Comprobar postura · 25 s' });
  await expect(check).toBeVisible();
  await screenshot(page, testInfo, 'comprobacion-tablet-768.png');
  expect(await audit(page)).toEqual([]);
  await page.getByRole('checkbox', { name: /Acepto procesar las imágenes/ }).check();
  await page.getByRole('checkbox', { name: /Sigo sentado/ }).check();
  await page.getByRole('checkbox', { name: 'Cabeza' }).check();
  await check.click();
  await expect(page.getByRole('heading', { name: 'Habla con naturalidad · Paso 2 de 2' })).toBeVisible({ timeout: 17000 });
  await expect(page.getByRole('button', { name: 'Comenzar escenario' })).toBeVisible({ timeout: 20000 });
  expect(state.evaluations).toEqual([{ purpose: 'recheck', count: 50,
    excludedZones: ['head'], protocol: 'capture-seated-recheck-v3' }]);
  expect(await liveTracks(page)).toBe(0);
  await page.getByRole('button', { name: 'Comenzar escenario' }).click();
  await expect(page.getByRole('heading', { name: 'Entrevista iniciada' })).toBeVisible();
  expect(state.selections.at(-1)?.action).toBe('reuse');
  expect(errors).toEqual([]);
});

test('móvil: continuar sin postura no envía imágenes y permite avanzar', async ({ page }, testInfo) => {
  const { state, errors } = await prepare(page);
  await page.setViewportSize({ width: 375, height: 812 });
  await page.goto('/');
  await expect(page.getByRole('button', { name: 'Registrar postura · 35 s' })).toBeVisible();
  await expect(page.getByText('Cámara activa', { exact: true }).first()).toBeVisible();
  await screenshot(page, testInfo, 'calibracion-mobile-375.png');
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  expect(await audit(page)).toEqual([]);
  await page.keyboard.press('Tab');
  expect(await page.evaluate(() => ['BUTTON', 'INPUT', 'SELECT'].includes(document.activeElement.tagName))).toBe(true);
  await page.getByRole('checkbox', { name: /Acepto procesar las imágenes/ }).check();
  await page.getByRole('button', { name: 'Continuar sin evaluación corporal' }).focus();
  await page.keyboard.press('Enter');
  await expect(page.getByRole('heading', { name: 'Entrevista iniciada' })).toBeVisible();
  expect(state.evaluations).toEqual([]);
  expect(state.selections).toEqual([{ action: 'unavailable', reason: 'user_skipped' }]);
  expect(await liveTracks(page)).toBe(0);
  expect(await page.evaluate(() => Object.keys(localStorage).every(key => !/image|jpeg|frame|sample|video|audio/i.test(key)))).toBe(true);
  expect(errors).toEqual([]);
});

test('preparación corporal conserva contraste en modo oscuro', async ({ page }) => {
  const { errors } = await prepare(page);
  await page.goto('/');
  await expect(page.getByRole('button', { name: 'Registrar postura · 35 s' })).toBeVisible();
  await page.evaluate(() => document.documentElement.setAttribute('data-theme', 'dark'));
  await page.waitForFunction(() => getComputedStyle(document.body).backgroundColor === 'rgb(21, 25, 29)');
  expect(await audit(page)).toEqual([]);
  expect(errors).toEqual([]);
});
