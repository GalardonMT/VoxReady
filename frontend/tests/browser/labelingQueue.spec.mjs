import { test, expect } from '@playwright/test';
import { readFile } from 'node:fs/promises';

const id = number => `00000000-0000-4000-8000-${String(number).padStart(12, '0')}`;
const summary = number => ({ reviewId: id(1000 + number), reviewNo: 1, reviewerCode: 'EXP-TEST', submittedAt: '2026-12-07T16:00:00Z' });
const item = (number, status = 'pending') => ({
  caseId: id(number), caseNumber: String(number), status, queueReason: number % 2 ? 'critical' : 'routine',
  reasonDetail: {}, client: { code: 'CLI-TEST', displayName: 'Organización sintética' }, speakerCode: `VOC-${String(number).padStart(8, '0')}`,
  speakerName: `Vocero de prueba ${number}`, rubricVersionId: id(3000),
  scenario: { id: id(5000 + number), title: `Escenario de prueba ${number}` }, session: { startedAt: '2026-12-01T03:00:00Z', finishedAt: '2026-12-01T03:04:00Z', durationSeconds: 240 },
  report: { reportId: id(2000 + number), generatedAt: '2026-12-01T03:04:05Z', overallScore: number }, criticalAreas: [],
  lease: { state: status === 'pending' ? 'available' : 'not_claimable', ownerCode: null, expiresAt: null },
  latestReview: status === 'reviewed' ? summary(number) : null,
});
const detail = (value, { recordingAvailable = false, metricGroups = [] } = {}) => ({
  ...value, speakerId: id(6000 + Number(value.caseNumber)), contentRevision: 1, sourceStatus: 'complete', sourceIssues: [], snapshotSchemaVersion: 1,
  rubric: { rubricVersionId: id(3000), areas: ['expression', 'voice', 'coherence', 'empathy'].map((key, index) => ({
    areaId: id(4000 + index), areaKey: key, label: ['Expresión', 'Tono de voz', 'Coherencia', 'Empatía'][index], aiValue: 75, editable: true,
  })) }, metricGroups, recording: { availability: recordingAvailable ? 'available' : 'unavailable', durationSeconds: recordingAvailable ? 3 : 240 }, currentReview: value.latestReview,
});
const review = value => ({ ...summary(Number(value.caseNumber)), caseId: value.caseId, isCurrent: true,
  supersedesReviewId: null, contentRevision: 2, overallComment: 'Revisión sintética',
  rubricCorrections: ['expression', 'voice', 'coherence', 'empathy'].map(areaKey => ({ areaKey, aiValue: 75, correctedValue: 75, comment: null })), metricCorrections: [],
});

async function mockApi(page) {
  const state = { items: [...Array.from({ length: 23 }, (_, index) => item(index + 1)), ...Array.from({ length: 12 }, (_, index) => item(index + 101, 'reviewed'))],
    logs: [], saved: new Map(), fail: false, failDetail: false, beforeList: null, beforeSave: null, beforeClaim: null,
    recordingAvailable: false, metricGroups: [], reviewRequests: [], failSave: null, beforeScenario: null };
  await page.route('**/*', async route => {
    if (new URL(route.request().url()).hostname !== '127.0.0.1') return route.abort();
    return route.continue();
  });
  await page.route('https://recording.test.invalid/**', async route => {
    const data = await readFile(new URL('./fixtures/review-demo.webm', import.meta.url));
    const range = route.request().headers().range?.match(/^bytes=(\d+)-(\d*)$/);
    const start = range ? Number(range[1]) : 0;
    const end = range?.[2] ? Math.min(Number(range[2]), data.length - 1) : data.length - 1;
    return route.fulfill({ status: range ? 206 : 200, contentType: 'video/webm', body: data.subarray(start, end + 1),
      headers: { 'Accept-Ranges': 'bytes', 'Content-Length': String(end - start + 1),
        ...(range ? { 'Content-Range': `bytes ${start}-${end}/${data.length}` } : {}) },
    });
  });
  await page.route('**/api/**', async route => {
    const request = route.request();
    const url = new URL(request.url());
    const query = Object.fromEntries(url.searchParams);
    const method = request.method();
    state.logs.push({ path: url.pathname, method, ...query });
    const send = json => route.fulfill({ json });
    if (url.pathname === '/api/master/labeling-cases') {
      if (state.beforeList) await state.beforeList(query);
      if (state.fail && query.limit !== '1') return route.fulfill({ status: 503, json: { status: 503, code: 'DEPENDENCY_UNAVAILABLE', title: 'Error', detail: 'Fallo sintético de consulta' } });
      let rows = state.items.filter(value => value.status === query.status);
      const unfilteredTotal = rows.length;
      if (query.q) rows = rows.filter(value => [value.caseNumber, '#' + value.caseNumber].includes(query.q) || value.speakerCode.toLowerCase().includes(query.q.toLowerCase()) || value.speakerName.toLowerCase().includes(query.q.toLowerCase()) || value.client.displayName.toLowerCase().includes(query.q.toLowerCase()) || value.scenario.title.toLowerCase().includes(query.q.toLowerCase()));
      if (query.queueReason) rows = rows.filter(value => value.queueReason === query.queueReason);
      const ascending = ['date_asc', 'score_asc', 'speaker_asc'].includes(query.sort);
      rows.sort((a, b) => (Number(a.caseNumber) - Number(b.caseNumber)) * (ascending ? 1 : -1));
      const total = rows.length;
      const limit = Number(query.limit ?? 10), number = Number(query.page ?? 1);
      return send({ items: rows.slice((number - 1) * limit, number * limit), total, unfilteredTotal, limit, page: number, totalPages: Math.ceil(total / limit) });
    }
    const match = url.pathname.match(/^\/api\/master\/labeling-cases\/([^/]+)(?:\/(lease|reviews|recording-url|scenario))?$/);
    if (!match) return route.fulfill({ status: 404, json: { status: 404, detail: 'No synthetic endpoint' } });
    const value = state.items.find(value => value.caseId === match[1]);
    if (!value) return route.fulfill({ status: 404, json: { status: 404, detail: 'Caso sintético inexistente' } });
    if (match[2] === 'scenario') {
      if (state.beforeScenario) await state.beforeScenario();
      return send({ ...value.scenario, category: 'Crisis', difficulty: 'Media', estimatedMinutes: 15,
        context: 'Situación de prueba', optics: 'Óptica de prueba', audience: 'Público general',
        clientName: value.client.displayName, questions: [{ sequenceNo: 1, text: '¿Qué ocurrió?' }], redLines: ['No prometer plazos'] });
    }
    if (!match[2]) {
      if (state.failDetail) return route.fulfill({ status: 503, json: { status: 503, detail: 'Fallo sintético de detalle' } });
      return send(detail(value, state));
    }
    if (match[2] === 'recording-url') return send({ url: 'https://recording.test.invalid/review-demo.webm', expiresAt: new Date(Date.now() + 15 * 60 * 1000).toISOString(),
      contentType: 'video/webm', etag: 'synthetic-video-etag', blobVersionId: null, durationSeconds: 3 });
    if (match[2] === 'lease') {
      if (method === 'DELETE') return route.fulfill({ status: 204 });
      if (state.beforeClaim) await state.beforeClaim(value);
      return send({ caseId: value.caseId, leaseToken: 's'.repeat(32), leaseGeneration: state.logs.length,
        contentRevision: 1, expiresAt: new Date(Date.now() + 20 * 60 * 1000).toISOString(), serverTime: new Date().toISOString(), readOnly: false });
    }
    if (method === 'GET') return send({ items: state.saved.has(value.caseId) ? [state.saved.get(value.caseId)] : value.status === 'reviewed' ? [review(value)] : [], total: value.status === 'reviewed' ? 1 : 0 });
    const submitted = request.postDataJSON();
    state.reviewRequests.push(submitted);
    if (state.beforeSave) await state.beforeSave();
    if (state.failSave) return route.fulfill({ status: state.failSave, json: { status: state.failSave,
      code: state.failSave === 409 ? 'LEASE_EXPIRED' : 'DEPENDENCY_UNAVAILABLE', title: 'Error sintético', detail: 'Fallo sintético al guardar' } });
    const saved = { ...review(value), overallComment: submitted.overallComment,
      rubricCorrections: submitted.rubricCorrections.map(correction => ({
        areaKey: detail(value).rubric.areas.find(area => area.areaId === correction.areaId).areaKey,
        aiValue: 75, correctedValue: correction.correctedValue, comment: correction.comment,
      })),
    };
    value.status = 'reviewed'; value.latestReview = summary(Number(value.caseNumber)); state.saved.set(value.caseId, saved);
    return send(saved);
  });
  return state;
}

const cards = page => page.getByRole('complementary', { name: 'Casos de etiquetado' }).getByRole('button').filter({ hasText: /^Caso #/ });
const editor = page => page.getByLabel('Observaciones del experto para reentrenamiento');
const search = page => page.getByRole('searchbox', { name: 'Buscar caso, vocero, empresa o escenario' });
const heading = (page, number) => page.getByRole('heading', { name: `Caso #${number}`, exact: true });

async function ready(page) {
  await page.goto('/');
  await expect(cards(page)).toHaveCount(10);
  await expect(editor(page)).toBeEnabled();
}

test('scenario detail opens centered from quality review without changing the active case', async ({ page }) => {
  const api = await mockApi(page);
  await ready(page);
  const selected = heading(page, 23);
  await expect(selected).toBeVisible();
  const card = page.getByRole('complementary', { name: 'Casos de etiquetado' }).getByRole('listitem').nth(1);
  await expect(card).toContainText('Vocero de prueba 22');
  await expect(card).not.toContainText('VOC-00000022');
  await expect(card).toContainText('Organización sintética');
  await expect(card).not.toContainText(id(5022));
  await expect(card.getByRole('button', { name: 'Ver detalle del escenario' })).toHaveCount(0);
  const review = page.getByRole('region', { name: 'Revisión del caso' });
  let releaseScenario;
  api.beforeScenario = () => new Promise(resolve => { releaseScenario = resolve; });
  await expect(review).toContainText(`ID del escenario: ${id(5023)}`);
  await expect(review).toContainText(`ID del vocero: ${id(6023)}`);
  await expect(review).toContainText('Empresa: Organización sintética');
  const trigger = review.locator('header').getByRole('button', { name: 'Ver detalle del escenario' });
  const sessionDate = review.getByText(/^Sesión ·/);
  const triggerBox = await trigger.boundingBox();
  const dateBox = await sessionDate.boundingBox();
  const headerBox = await review.locator('header').first().boundingBox();
  expect(triggerBox.y + triggerBox.height).toBeLessThan(dateBox.y);
  expect(Math.abs(triggerBox.x + triggerBox.width - headerBox.x - headerBox.width)).toBeLessThan(3);
  await trigger.click();
  const dialog = page.getByRole('dialog', { name: 'Escenario de prueba 23' });
  await expect(dialog).toBeVisible();
  await expect(dialog.getByRole('status')).toContainText('Cargando escenario…');
  await expect.poll(() => page.evaluate(() => document.body.style.overflow)).toBe('hidden');
  await expect(page.getByRole('list', { name: 'Casos pendientes de esta página' })).toHaveCSS('overflow-y', 'hidden');
  const box = await dialog.boundingBox();
  const viewport = page.viewportSize();
  expect(Math.abs(box.x + box.width / 2 - viewport.width / 2)).toBeLessThan(3);
  expect(Math.abs(box.y + box.height / 2 - viewport.height / 2)).toBeLessThan(3);
  await expect.poll(() => Boolean(releaseScenario)).toBe(true);
  releaseScenario();
  await expect(dialog).toContainText('¿Qué ocurrió?');
  await expect(dialog).toContainText('No prometer plazos');
  await expect(selected).toBeVisible();
  await expect(page.getByRole('region', { name: 'Revisión del caso' })).toContainText('Vocero de prueba 23');
  expect(api.logs.some(call => call.path === `/api/master/labeling-cases/${id(23)}/scenario`)).toBe(true);
  await dialog.getByRole('button', { name: 'Cerrar detalle del escenario' }).click();
  await expect(dialog).toHaveCount(0);
  await expect.poll(() => page.evaluate(() => document.body.style.overflow)).toBe('');
  await expect(page.getByRole('list', { name: 'Casos pendientes de esta página' })).toHaveCSS('overflow-y', 'auto');
  await search(page).fill('Vocero de prueba 22');
  await search(page).press('Enter');
  await expect(cards(page)).toHaveCount(1);
  await expect(cards(page).first()).toContainText('Caso #22');
});

test('written search finds cases by company name', async ({ page }) => {
  const api = await mockApi(page);
  api.items.find(value => value.caseNumber === '22').client.displayName = 'Empresa Álamo';
  await ready(page);
  await search(page).fill('Empresa Álamo');
  await search(page).press('Enter');
  await expect(cards(page)).toHaveCount(1);
  await expect(cards(page).first()).toContainText('Caso #22');
  await expect(cards(page).first()).toContainText('Empresa Álamo');
});

test('pagination, tabs, filters and refresh keep the case, draft and lease', async ({ page }) => {
  const api = await mockApi(page);
  await ready(page);
  await editor(page).fill('Mi corrección en curso');
  const detailCalls = api.logs.filter(call => call.path === `/api/master/labeling-cases/${id(23)}`).length;
  await page.getByRole('button', { name: 'Siguiente', exact: true }).click();
  await expect(page.getByText('Página 2 de 3')).toBeVisible();
  await expect(cards(page)).toHaveCount(10);
  await expect(heading(page, 23)).toBeVisible();
  await expect(editor(page)).toHaveValue('Mi corrección en curso');
  await expect(page.getByText(/Caso abierto fuera de los resultados/)).toBeVisible();
  await page.getByRole('button', { name: /^Revisadas / }).click();
  await expect(cards(page)).toHaveCount(10);
  await expect(heading(page, 23)).toBeVisible();
  await page.getByRole('button', { name: /^Pendientes / }).click();
  await expect(page.getByText('Página 2 de 3')).toBeVisible();
  await search(page).fill('#1');
  await search(page).press('Enter');
  await expect(cards(page)).toHaveCount(1);
  await expect(cards(page).first()).toContainText('Caso #1');
  await page.getByRole('button', { name: 'Actualizar cola', exact: true }).click();
  await expect(cards(page)).toHaveCount(1);
  await expect(editor(page)).toHaveValue('Mi corrección en curso');
  expect(api.logs.filter(call => call.method === 'DELETE')).toHaveLength(0);
  expect(api.logs.filter(call => call.path === `/api/master/labeling-cases/${id(23)}`)).toHaveLength(detailCalls);
});

test('switching cases asks before discarding; cancel keeps edits and undo removes the prompt', async ({ page }) => {
  const api = await mockApi(page);
  await ready(page);
  await editor(page).fill('Borrador');
  await cards(page).nth(1).click();
  const confirmation = page.getByRole('dialog', { name: 'Confirmar acción' });
  await expect(confirmation).toBeVisible();
  const bounds = await confirmation.boundingBox();
  const viewport = page.viewportSize();
  expect(Math.abs(bounds.x + bounds.width / 2 - viewport.width / 2)).toBeLessThan(3);
  expect(Math.abs(bounds.y + bounds.height / 2 - viewport.height / 2)).toBeLessThan(3);
  await expect(confirmation.getByRole('button', { name: 'Cancelar', exact: true })).toBeFocused();
  await page.keyboard.press('Escape');
  await expect(confirmation).toHaveCount(0);
  await expect(heading(page, 23)).toBeVisible();
  await expect(editor(page)).toHaveValue('Borrador');
  await cards(page).nth(1).click();
  await confirmation.getByRole('button', { name: 'Confirmar', exact: true }).click();
  await expect(heading(page, 22)).toBeVisible();
  await expect(editor(page)).toBeEnabled();
  await editor(page).fill('Deshacer'); await editor(page).fill('');
  await cards(page).nth(2).click();
  await expect(heading(page, 21)).toBeVisible();
  await expect(confirmation).toHaveCount(0);
  expect(api.logs.some(call => call.method === 'DELETE')).toBe(true);
});

test('mobile confirmation locks scrolling and Cancel preserves the draft', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  const api = await mockApi(page);
  await ready(page);
  await editor(page).fill('Borrador móvil');
  await cards(page).nth(1).click();
  const dialog = page.getByRole('dialog', { name: 'Confirmar acción' });
  await expect(dialog).toBeVisible();
  const box = await dialog.boundingBox();
  expect(Math.abs(box.x + box.width / 2 - 195)).toBeLessThan(3);
  expect(Math.abs(box.y + box.height / 2 - 422)).toBeLessThan(3);
  await expect.poll(() => page.evaluate(() => document.body.style.overflow)).toBe('hidden');
  await dialog.getByRole('button', { name: 'Cancelar', exact: true }).click();
  await expect(dialog).toHaveCount(0);
  await expect(editor(page)).toHaveValue('Borrador móvil');
  await expect.poll(() => page.evaluate(() => document.body.style.overflow)).toBe('');
  expect(api.logs.some(call => call.method === 'DELETE')).toBe(false);
});

test('server order, filter dates, independent tab drafts and clearing controls', async ({ page }) => {
  const api = await mockApi(page);
  await ready(page);
  await page.getByText('Mostrar filtros', { exact: true }).click();
  await page.getByRole('combobox', { name: 'Ordenar por', exact: true }).selectOption('score_asc');
  await expect(cards(page).first()).toContainText('Caso #1');
  await page.getByLabel('Desde', { exact: true }).fill('2026-12-07');
  await page.getByLabel('Hasta', { exact: true }).fill('2026-12-01');
  await expect(page.getByRole('complementary').getByRole('alert')).toContainText('La fecha final');
  await expect(cards(page)).toHaveCount(0);
  expect(api.logs.some(call => call.from === '2026-12-07' && call.to === '2026-12-01')).toBe(false);
  await page.getByLabel('Hasta', { exact: true }).fill('2026-12-08');
  await expect(cards(page)).toHaveCount(10);
  await expect.poll(() => api.logs.some(call => call.from === '2026-12-07' && call.to === '2026-12-08' && call.sort === 'score_asc')).toBe(true);
  await search(page).fill('#1'); await search(page).press('Enter');
  await expect(cards(page)).toHaveCount(1);
  await page.getByRole('button', { name: /^Revisadas / }).click();
  await expect(search(page)).toHaveValue('');
  await page.getByRole('button', { name: /^Pendientes / }).click();
  await expect(search(page)).toHaveValue('#1');
  await expect(page.getByRole('combobox', { name: 'Ordenar por', exact: true })).toHaveValue('score_asc');
  await page.getByRole('button', { name: 'Limpiar filtros', exact: true }).click();
  await expect(page.getByRole('combobox', { name: 'Ordenar por', exact: true })).toHaveValue('date_desc');
  await expect(page.getByLabel('Desde', { exact: true })).toHaveValue('');
  await expect(cards(page)).toHaveCount(10);
  await expect(page.getByText(/Fecha de sesión · Chile \(America\/Santiago\)/)).toBeVisible();
});

test('an old slow search never replaces the latest results', async ({ page }) => {
  const api = await mockApi(page);
  let release;
  const gate = new Promise(resolve => { release = resolve; });
  api.beforeList = async query => { if (query.q === 'lento') await gate; };
  await ready(page);
  await search(page).fill('lento');
  await expect.poll(() => api.logs.some(call => call.q === 'lento')).toBe(true);
  await search(page).fill('#1'); await search(page).press('Enter');
  await expect(cards(page)).toHaveCount(1);
  release();
  await expect(cards(page).first()).toContainText('Caso #1');
  await expect(heading(page, 23)).toBeVisible();
});

test('recover the last valid page after a queue shrinks, without reloading the open case', async ({ page }) => {
  const api = await mockApi(page);
  await ready(page);
  await editor(page).fill('Conservar');
  await page.getByRole('button', { name: 'Siguiente', exact: true }).click();
  await expect(page.getByText('Página 2 de 3')).toBeVisible();
  await page.getByRole('button', { name: 'Siguiente', exact: true }).click();
  await expect(cards(page)).toHaveCount(3);
  api.items = api.items.filter(value => value.status === 'reviewed' || Number(value.caseNumber) <= 7);
  const start = api.logs.length;
  await page.getByRole('button', { name: 'Actualizar cola', exact: true }).click();
  await expect(page.getByText('Página 1 de 1')).toBeVisible();
  await expect(cards(page)).toHaveCount(7);
  await expect(editor(page)).toHaveValue('Conservar');
  expect(api.logs.slice(start).filter(call => call.status === 'pending').map(call => call.page)).toEqual(['3', '1']);
});

test('query errors and empty searches hide stale cards and preserve the editor', async ({ page }) => {
  const api = await mockApi(page);
  await ready(page); await editor(page).fill('Conservar en error');
  api.fail = true;
  await page.getByRole('button', { name: 'Actualizar cola', exact: true }).click();
  await expect(page.getByRole('complementary').getByRole('alert')).toContainText('Fallo sintético');
  await expect(cards(page)).toHaveCount(0);
  await expect(editor(page)).toHaveValue('Conservar en error');
  api.fail = false;
  await page.getByRole('button', { name: 'Reintentar', exact: true }).click();
  await expect(cards(page)).toHaveCount(10);
  await search(page).fill('sin coincidencias'); await search(page).press('Enter');
  await expect(page.getByText('No hay casos que coincidan con los filtros.')).toBeVisible();
  await expect(page.getByRole('button', { name: /^Pendientes \(23\)/ })).toBeVisible();
  await expect(editor(page)).toHaveValue('Conservar en error');
});

test('saving refreshes both counts, retains the confirmed case and protects in-flight edits', async ({ page }) => {
  const api = await mockApi(page);
  let release;
  api.beforeSave = () => new Promise(resolve => { release = resolve; });
  await ready(page); await editor(page).fill('Observación confirmada');
  await page.getByRole('button', { name: /Confirmar \/ Guardar corrección/ }).click();
  await expect(editor(page)).toBeDisabled();
  await expect(cards(page).nth(1)).toBeDisabled();
  await page.getByRole('button', { name: /^Revisadas / }).click();
  await expect(page.getByRole('button', { name: /^Revisadas / })).toHaveAttribute('aria-pressed', 'true');
  await expect.poll(() => typeof release).toBe('function'); release();
  await expect(page.getByText('Revisión #1 confirmada. El caso pasó a Revisadas.')).toBeVisible();
  await expect(page.getByRole('button', { name: /^Pendientes \(22\)/ })).toBeVisible();
  await expect(page.getByRole('button', { name: /^Revisadas \(13\)/ })).toBeVisible();
  await expect(heading(page, 23)).toBeVisible();
  await expect(editor(page)).toHaveValue('Observación confirmada');
  await expect(editor(page)).toBeDisabled();
});

test('a target from quality opens directly even outside the first reviewed page', async ({ page }) => {
  const api = await mockApi(page);
  await page.goto(`/?target=${id(101)}`);
  await expect(heading(page, 101)).toBeVisible();
  await expect(page.getByRole('button', { name: /^Revisadas / })).toHaveAttribute('aria-pressed', 'true');
  await expect(cards(page)).toHaveCount(10);
  await expect(page.getByText(/Caso abierto fuera de los resultados/)).toBeVisible();
  expect(api.logs.some(call => call.path === `/api/master/labeling-cases/${id(101)}`)).toBe(true);
  expect(api.logs.filter(call => call.page && Number(call.page) > 1)).toHaveLength(0);
});

test('a late lease acquired after switching cases is released with its own token', async ({ page }) => {
  const api = await mockApi(page);
  let release;
  api.beforeClaim = value => value.caseNumber === '23' ? new Promise(resolve => { release = resolve; }) : Promise.resolve();
  await page.goto('/');
  await expect.poll(() => typeof release).toBe('function');
  await cards(page).nth(1).click();
  await expect(heading(page, 22)).toBeVisible();
  await expect(editor(page)).toBeEnabled();
  release();
  await expect.poll(() => api.logs.some(call => call.path === `/api/master/labeling-cases/${id(23)}/lease` && call.method === 'DELETE')).toBe(true);
  await expect(heading(page, 22)).toBeVisible();
});

test('a detail error offers retry instead of remaining in the loading state', async ({ page }) => {
  const api = await mockApi(page);
  await ready(page);
  api.failDetail = true;
  await cards(page).nth(1).click();
  await expect(page.getByRole('alert')).toContainText('Fallo sintético de detalle');
  api.failDetail = false;
  await page.getByRole('button', { name: 'Reintentar caso', exact: true }).click();
  await expect(heading(page, 22)).toBeVisible();
  await expect(editor(page)).toBeEnabled();
});

for (const [name, viewport] of [['desktop', { width: 1400, height: 1000 }], ['mobile', { width: 390, height: 844 }]]) {
  test(`T5 cards ${name}: full metadata, long text and bounded scrolling`, async ({ page }, testInfo) => {
    await page.setViewportSize(viewport);
    const api = await mockApi(page);
    const selected = api.items.find(value => value.caseNumber === '23');
    selected.scenario.title = 'Conferencia de prensa por incidente de ciberseguridad y comunicación de medidas de recuperación';
    selected.criticalAreas = [{ areaKey: 'coherence', label: 'Coherencia', value: 6 }, { areaKey: 'empathy', label: 'Nivel de empatía', value: 26 }];
    const unavailable = api.items.find(value => value.caseNumber === '22');
    unavailable.session.durationSeconds = null; unavailable.session.finishedAt = null; unavailable.report.overallScore = null;
    api.items.find(value => value.caseNumber === '21').scenario.title = 'Ciberseguridad'.repeat(12);
    await ready(page);
    const sidebar = page.getByRole('complementary', { name: 'Casos de etiquetado' });
    const list = page.getByRole('list', { name: 'Casos pendientes de esta página' });
    await expect(list.getByRole('listitem')).toHaveCount(10);
    await expect(cards(page).first()).toContainText('Vocero Vocero de prueba 23');
    await expect(cards(page).first()).not.toContainText('VOC-00000023');
    await expect(cards(page).first()).toContainText('Organización sintética');
    await expect(cards(page).first()).toContainText(selected.scenario.title);
    await expect(cards(page).first()).toContainText('Puntaje crítico · Coherencia, Nivel de empatía');
    await expect(cards(page).first()).toContainText('Puntaje IA');
    await expect(cards(page).first()).toContainText('Abierto');
    await expect(cards(page).first()).toHaveAttribute('aria-pressed', 'true');
    await expect(cards(page).nth(1)).toContainText('Sin duración');
    await expect(cards(page).nth(1)).toContainText('Sin puntaje');
    await expect(cards(page).nth(1)).toContainText('Fecha no disponible');
    expect(await sidebar.evaluate(element => element.scrollWidth <= element.clientWidth + 1)).toBe(true);
    expect(await cards(page).evaluateAll(elements => elements.every(element => element.scrollWidth <= element.clientWidth + 1))).toBe(true);
    expect(await list.evaluate(element => element.scrollHeight > element.clientHeight)).toBe(true);
    await sidebar.screenshot({ path: testInfo.outputPath(`tarjetas-${name}.png`), animations: 'disabled' });
    if (name === 'desktop') {
      await cards(page).first().screenshot({ path: testInfo.outputPath('tarjeta-seleccionada.png'), animations: 'disabled' });
      await page.evaluate(() => { document.documentElement.dataset.theme = 'dark'; });
      await cards(page).first().screenshot({ path: testInfo.outputPath('tarjeta-tema-oscuro.png'), animations: 'disabled' });
    }
  });
}

test('T5 cards support keyboard selection and show review dates in the reviewed queue', async ({ page }) => {
  await mockApi(page);
  await ready(page);
  await cards(page).first().focus();
  await page.keyboard.press('Tab');
  await expect(cards(page).nth(1)).toBeFocused();
  await page.keyboard.press('Enter');
  await expect(heading(page, 22)).toBeVisible();
  await expect(cards(page).nth(1)).toHaveAttribute('aria-pressed', 'true');
  await expect(cards(page).nth(1)).toContainText('Abierto');
  await page.getByRole('button', { name: /^Revisadas / }).click();
  await expect(cards(page).first()).toContainText('Revisado');
  await expect(cards(page).first()).toContainText('Revisión ·');
});

const layoutMetrics = () => [{ categoryKey: 'voice', label: 'Voz', metrics: [
  ['voice.diction_confidence', 'Confianza de dicción', 98.2, '%'],
  ['voice.filler_density', 'Densidad de muletillas', 1.3, '%'],
  ['voice.hesitation_pauses', 'Pausas de vacilación', 3, 'pausas'],
  ['voice.speech_rate', 'Ritmo de habla', 130, 'WPM'],
].map(([metricKey, label, aiValue, unit]) => ({ metricKey, label, aiValue, unit, categoryKey: 'voice', metricKind: 'observation',
  availability: 'available', precision: 1, mappingVersion: 1, observation: { valueType: 'decimal', canonicalUnit: unit,
    conversion: 'identity', technicalMin: 0, technicalMax: null }, editable: true, unavailableReason: null, publishedThresholds: {} })) }];

async function layoutReady(page) {
  const api = await mockApi(page);
  api.recordingAvailable = true;
  api.metricGroups = layoutMetrics();
  const selected = api.items.find(value => value.caseNumber === '23');
  selected.scenario.title = 'Conferencia de prensa por incidente de ciberseguridad y comunicación de medidas de recuperación';
  selected.criticalAreas = [{ areaKey: 'coherence', label: 'Coherencia', value: 6 }, { areaKey: 'empathy', label: 'Nivel de empatía', value: 26 }];
  await ready(page);
  await expect(page.locator('video')).toHaveJSProperty('videoWidth', 960);
  return api;
}

for (const [name, viewport, parallel] of [
  ['wide', { width: 1920, height: 1080 }, true],
  ['notebook', { width: 1366, height: 900 }, false],
  ['mobile', { width: 390, height: 844 }, false],
]) {
  test(`T6 layout ${name}: recording and calibration fit the available width`, async ({ page }, testInfo) => {
    await page.setViewportSize(viewport);
    await layoutReady(page);
    const recording = page.getByRole('region', { name: 'Grabación de la sesión', exact: true });
    const rubric = page.getByRole('region', { name: 'Evaluación y calibración', exact: true });
    const recordingBox = await recording.boundingBox(), rubricBox = await rubric.boundingBox();
    if (parallel) {
      expect(rubricBox.x - recordingBox.x - recordingBox.width).toBeGreaterThanOrEqual(23);
      expect(Math.abs(rubricBox.y - recordingBox.y)).toBeLessThan(2);
    } else {
      expect(rubricBox.y - recordingBox.y - recordingBox.height).toBeGreaterThanOrEqual(23);
      expect(Math.abs(rubricBox.x - recordingBox.x)).toBeLessThan(2);
    }
    await expect(rubric.getByRole('spinbutton')).toHaveCount(4);
    await expect(rubric.getByRole('textbox')).toHaveCount(4);
    await expect(page.getByRole('heading', { name: 'Métricas observadas', exact: true })).toBeVisible();
    const detail = page.getByRole('region', { name: 'Revisión del caso', exact: true });
    if (name === 'mobile') expect((await detail.boundingBox()).width).toBeGreaterThan(viewport.width * .7);
    expect(await detail.evaluate(element => element.scrollWidth <= element.clientWidth + 1)).toBe(true);
    expect(await page.getByRole('main').evaluate(element => element.scrollWidth <= element.clientWidth + 1)).toBe(true);
    expect(await rubric.getByRole('spinbutton').evaluateAll(inputs => inputs.every(input => {
      const inputBox = input.getBoundingClientRect(), fieldBox = input.parentElement.parentElement.getBoundingClientRect();
      return inputBox.left >= fieldBox.left && inputBox.right <= fieldBox.right;
    }))).toBe(true);
    await page.screenshot({ path: testInfo.outputPath(`revision-${name}.png`), fullPage: true, animations: 'disabled' });
    await page.getByRole('group', { name: 'Grabación y calibración', exact: true }).screenshot({
      path: testInfo.outputPath(`comparacion-${name}.png`), animations: 'disabled',
    });
  });
}

test('T6 resizing keeps the draft and lease, and wide canvas styling remains scoped', async ({ page }) => {
  await page.setViewportSize({ width: 1920, height: 1080 });
  const api = await layoutReady(page);
  await editor(page).fill('Borrador conservado al cambiar de tamaño');
  await page.getByRole('spinbutton', { name: 'Expresión', exact: true }).fill('80');
  await page.getByRole('textbox', { name: 'Justificación para Expresión', exact: true }).fill('Ajuste del experto');
  const calls = api.logs.filter(call => call.path === `/api/master/labeling-cases/${id(23)}` || call.path.endsWith('/recording-url')).length;
  const mainWidth = await page.getByRole('main').evaluate(element => element.getBoundingClientRect().width);
  const defaultWidth = await page.evaluate(() => {
    const other = document.createElement('main'); other.className = 'canvas'; document.body.append(other);
    const width = other.getBoundingClientRect().width; other.remove(); return width;
  });
  expect(mainWidth).toBeGreaterThan(defaultWidth);
  for (const viewport of [{ width: 1366, height: 900 }, { width: 390, height: 844 }]) {
    await page.setViewportSize(viewport);
    await expect(editor(page)).toHaveValue('Borrador conservado al cambiar de tamaño');
    await expect(page.getByRole('spinbutton', { name: 'Expresión', exact: true })).toHaveValue('80');
    await expect(page.getByRole('textbox', { name: 'Justificación para Expresión', exact: true })).toHaveValue('Ajuste del experto');
    const recording = await page.getByRole('region', { name: 'Grabación de la sesión', exact: true }).boundingBox();
    const rubric = await page.getByRole('region', { name: 'Evaluación y calibración', exact: true }).boundingBox();
    expect(rubric.y).toBeGreaterThan(recording.y + recording.height);
  }
  expect(api.logs.filter(call => call.path === `/api/master/labeling-cases/${id(23)}` || call.path.endsWith('/recording-url'))).toHaveLength(calls);
  expect(api.logs.filter(call => call.method === 'DELETE')).toHaveLength(0);
});

const recordingPlayer = page => page.getByRole('region', { name: 'Reproductor de grabación', exact: true });

for (const [name, viewport] of [
  ['wide', { width: 1920, height: 1080 }],
  ['notebook', { width: 1366, height: 900 }],
  ['mobile', { width: 390, height: 844 }],
  ['small-mobile', { width: 320, height: 740 }],
]) {
  test(`T7 complete and centered player controls at ${name}`, async ({ page }, testInfo) => {
    await page.setViewportSize(viewport);
    await layoutReady(page);
    const player = recordingPlayer(page);
    const controls = player.getByRole('group', { name: 'Controles de reproducción', exact: true });
    await expect(controls.getByRole('button')).toHaveCount(6);
    await expect(controls.getByRole('slider')).toHaveCount(2);
    const playerBox = await player.boundingBox(), videoBox = await player.locator('video').boundingBox();
    const controlsBox = await controls.boundingBox();
    expect(controlsBox.y).toBeGreaterThanOrEqual(videoBox.y + videoBox.height - 1);
    expect(Math.abs(controlsBox.x - videoBox.x)).toBeLessThan(1);
    expect(Math.abs(controlsBox.width - videoBox.width)).toBeLessThan(1);
    for (const control of await controls.locator('button, input').all()) {
      await expect(control).toBeVisible();
      await expect(control).toBeEnabled();
      const box = await control.boundingBox();
      expect(box.x).toBeGreaterThanOrEqual(playerBox.x);
      expect(box.x + box.width).toBeLessThanOrEqual(playerBox.x + playerBox.width + 1);
      expect(box.y).toBeGreaterThanOrEqual(controlsBox.y);
      expect(box.y + box.height).toBeLessThanOrEqual(controlsBox.y + controlsBox.height + 1);
    }
    const transport = await controls.getByRole('group', { name: 'Reproducción y tiempo' }).boundingBox();
    const settings = await controls.getByRole('group', { name: 'Sonido y visualización' }).boundingBox();
    if (name.includes('mobile')) {
      expect(settings.y).toBeGreaterThan(transport.y);
      for (const group of [transport, settings]) {
        expect(Math.abs(group.x + group.width / 2 - (playerBox.x + playerBox.width / 2))).toBeLessThan(1);
      }
    }
    expect(await player.evaluate(element => element.scrollWidth <= element.clientWidth + 1)).toBe(true);
    await player.screenshot({ path: testInfo.outputPath(`reproductor-${name}.png`), animations: 'disabled' });
  });
}

test('T7 playback, seeking, volume and speed work from compact controls', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await layoutReady(page);
  const player = recordingPlayer(page), video = player.locator('video');
  const timeline = player.getByRole('slider', { name: 'Posición de reproducción' });
  await player.getByRole('button', { name: 'Reproducir', exact: true }).click();
  await expect(video).toHaveJSProperty('paused', false);
  await player.getByRole('button', { name: 'Pausar', exact: true }).click();
  await expect(video).toHaveJSProperty('paused', true);
  await timeline.press('Home');
  await timeline.press('ArrowRight');
  await expect.poll(() => video.evaluate(element => element.currentTime)).toBeCloseTo(.1, 1);
  await player.getByRole('button', { name: 'Avanzar 5 segundos' }).click();
  await expect.poll(() => video.evaluate(element => element.currentTime)).toBeCloseTo(3, 1);
  await player.getByRole('button', { name: 'Retroceder 5 segundos' }).click();
  await expect.poll(() => video.evaluate(element => element.currentTime)).toBe(0);
  const rect = await timeline.boundingBox();
  await timeline.click({ position: { x: rect.width / 2, y: rect.height / 2 } });
  await expect.poll(() => video.evaluate(element => element.currentTime)).toBeCloseTo(1.5, 1);
  const volume = player.getByRole('slider', { name: 'Volumen', exact: true });
  await volume.press('Home');
  await expect(video).toHaveJSProperty('volume', 0);
  await expect(video).toHaveJSProperty('muted', true);
  await player.getByRole('button', { name: 'Activar sonido', exact: true }).click();
  await expect(volume).toHaveValue('1');
  await expect(video).toHaveJSProperty('volume', 1);
  await expect(video).toHaveJSProperty('muted', false);
  await volume.press('ArrowLeft');
  await expect(video).toHaveJSProperty('volume', .95);
  await player.getByRole('button', { name: 'Silenciar', exact: true }).click();
  await expect(video).toHaveJSProperty('muted', true);
  await player.getByRole('button', { name: 'Activar sonido', exact: true }).click();
  await expect(video).toHaveJSProperty('volume', .95);
  for (const rate of [1.25, 1.5, 2, .75, 1]) {
    await player.getByRole('button', { name: /^Velocidad de reproducción:/ }).click();
    await expect(video).toHaveJSProperty('playbackRate', rate);
  }
  // Native Space activates the focused button once, without the player's shortcut firing again.
  await player.getByRole('button', { name: 'Reproducir', exact: true }).press('Space');
  await expect(video).toHaveJSProperty('paused', false);
  await player.getByRole('button', { name: 'Pausar', exact: true }).press('Space');
  await expect(video).toHaveJSProperty('paused', true);
});

test('T7 shortcuts are scoped to the focused player and fullscreen tracks real browser state', async ({ page }, testInfo) => {
  await layoutReady(page);
  const player = recordingPlayer(page), video = player.locator('video');
  await player.press('ArrowRight');
  await expect.poll(() => video.evaluate(element => element.currentTime)).toBeCloseTo(3, 1);
  await player.press('ArrowLeft');
  await expect.poll(() => video.evaluate(element => element.currentTime)).toBe(0);
  await player.press('KeyM');
  await expect(video).toHaveJSProperty('muted', true);
  await player.press('KeyM');
  await expect(video).toHaveJSProperty('muted', false);
  await player.press('Space');
  await expect(video).toHaveJSProperty('paused', false);
  await player.press('Space');
  await expect(video).toHaveJSProperty('paused', true);
  await editor(page).fill('Texto libre');
  await editor(page).press('Space');
  await expect(editor(page)).toHaveValue('Texto libre ');
  await expect(video).toHaveJSProperty('paused', true);
  await player.getByRole('button', { name: 'Pantalla completa', exact: true }).click();
  await expect.poll(() => player.evaluate(element => document.fullscreenElement === element)).toBe(true);
  await expect(player.getByRole('button', { name: 'Salir de pantalla completa' })).toBeVisible();
  const controls = player.getByRole('group', { name: 'Controles de reproducción', exact: true });
  const controlsBox = await controls.boundingBox(), videoBox = await video.boundingBox();
  expect(controlsBox.y).toBeGreaterThanOrEqual(videoBox.y + videoBox.height - 1);
  expect(controlsBox.y + controlsBox.height).toBeLessThanOrEqual(1001);
  await player.screenshot({ path: testInfo.outputPath('reproductor-pantalla-completa.png'), animations: 'disabled' });
  await player.getByRole('button', { name: 'Salir de pantalla completa' }).click();
  await expect.poll(() => page.evaluate(() => document.fullscreenElement)).toBeNull();
  await expect(player.getByRole('button', { name: 'Pantalla completa', exact: true })).toBeVisible();
  await player.evaluate(element => { element.requestFullscreen = () => Promise.reject(new Error('Synthetic denial')); });
  await player.getByRole('button', { name: 'Pantalla completa', exact: true }).click();
  await expect(player.getByRole('button', { name: 'Salir de pantalla completa' })).toHaveCount(0);
});

test('T7 shared player keeps initial position and autoplay props outside the labeling workspace', async ({ page }) => {
  await mockApi(page);
  await page.goto('/?player=resume');
  const player = recordingPlayer(page), video = player.locator('video');
  await expect(video).toHaveJSProperty('videoWidth', 960);
  await expect.poll(() => video.evaluate(element => element.currentTime)).toBeCloseTo(1, 1);
  await page.getByRole('button', { name: 'Acción ajena al reproductor' }).press('Space');
  await expect(video).toHaveJSProperty('paused', true);
  await page.getByRole('textbox', { name: 'Campo ajeno al reproductor' }).fill('M F');
  await expect(video).toHaveJSProperty('muted', false);
  await page.goto('/?player=auto');
  // Autoplay with audio is allowed after a user gesture in this same browser tab.
  await expect(recordingPlayer(page).locator('video')).toHaveJSProperty('paused', false);
});

test('T8 complete review keeps video and draft across pagination, validates and confirms the correction', async ({ page }) => {
  const api = await layoutReady(page);
  const player = recordingPlayer(page), video = player.locator('video');
  const timeline = player.getByRole('slider', { name: 'Posición de reproducción' });
  await timeline.press('Home'); await timeline.press('ArrowRight');
  await expect.poll(() => video.evaluate(element => element.currentTime)).toBeCloseTo(.1, 1);
  await editor(page).fill('Calibración completa con evidencia observada');
  const score = page.getByRole('spinbutton', { name: 'Expresión', exact: true });
  await score.fill('80');
  await page.getByRole('button', { name: /Confirmar \/ Guardar corrección/ }).click();
  await expect(page.getByText('Justifica el cambio respecto de la propuesta IA.', { exact: true })).toBeVisible();
  expect(api.reviewRequests).toHaveLength(0);
  await page.getByRole('textbox', { name: 'Justificación para Expresión', exact: true }).fill('Claridad sostenida durante la respuesta');
  await page.getByRole('button', { name: 'Siguiente', exact: true }).click();
  await expect(page.getByText('Página 2 de 3')).toBeVisible();
  await expect(score).toHaveValue('80');
  await expect.poll(() => video.evaluate(element => element.currentTime)).toBeCloseTo(.1, 1);
  const ticketCalls = api.logs.filter(call => call.path.endsWith('/recording-url')).length;
  await search(page).fill('VOC-00000023'); await search(page).press('Enter');
  await expect(cards(page)).toHaveCount(1);
  await expect(cards(page).first()).toContainText('Caso #23');
  expect(api.logs.filter(call => call.path.endsWith('/recording-url'))).toHaveLength(ticketCalls);
  await page.getByRole('button', { name: /Confirmar \/ Guardar corrección/ }).click();
  await expect(page.getByText('Revisión #1 confirmada. El caso pasó a Revisadas.', { exact: true })).toBeVisible();
  expect(api.reviewRequests).toHaveLength(1);
  expect(api.reviewRequests[0].rubricCorrections).toContainEqual({ areaId: id(4000), correctedValue: 80, comment: 'Claridad sostenida durante la respuesta' });
  expect(api.reviewRequests[0].overallComment).toBe('Calibración completa con evidencia observada');
  await expect(score).toHaveValue('80');
  await expect(score).toBeDisabled();
  await page.getByRole('button', { name: /^Revisadas / }).click();
  await search(page).fill('VOC-00000023'); await search(page).press('Enter');
  await expect(cards(page)).toHaveCount(1);
  await expect(cards(page).first()).toContainText('Revisión ·');
  await expect(cards(page).first()).toContainText('Abierto');
  expect(api.items.find(value => value.caseNumber === '23').status).toBe('reviewed');
  await expect(heading(page, 23)).toBeVisible();
});

for (const failure of [409, 503]) {
  test(`T8 failed save ${failure} preserves the correction and leaves the case pending`, async ({ page }) => {
    const api = await mockApi(page); api.failSave = failure;
    await ready(page);
    await editor(page).fill('Conservar ante conflicto o interrupción');
    await page.getByRole('spinbutton', { name: 'Expresión', exact: true }).fill('80');
    await page.getByRole('textbox', { name: 'Justificación para Expresión', exact: true }).fill('Justificación conservada');
    await page.getByRole('button', { name: /Confirmar \/ Guardar corrección/ }).click();
    await expect(page.getByRole('alert').filter({ hasText: failure === 409 ? 'Tus cambios no se descartaron' : 'Fallo sintético al guardar' })).toBeVisible();
    await expect(editor(page)).toHaveValue('Conservar ante conflicto o interrupción');
    await expect(page.getByRole('spinbutton', { name: 'Expresión', exact: true })).toHaveValue('80');
    await expect(page.getByRole('textbox', { name: 'Justificación para Expresión', exact: true })).toHaveValue('Justificación conservada');
    expect(api.items.find(value => value.caseNumber === '23').status).toBe('pending');
    expect(api.saved.size).toBe(0);
  });
}

test('T8 renewing recording access after a playback error restores position and keeps the correction', async ({ page }) => {
  const api = await layoutReady(page);
  await editor(page).fill('Borrador durante la renovación de acceso');
  const player = recordingPlayer(page), video = player.locator('video');
  await player.getByRole('slider', { name: 'Posición de reproducción' }).press('ArrowRight');
  await expect.poll(() => video.evaluate(element => element.currentTime)).toBeCloseTo(.1, 1);
  const calls = api.logs.filter(call => call.path.endsWith('/recording-url')).length;
  await video.evaluate(element => element.dispatchEvent(new Event('error')));
  await expect.poll(() => api.logs.filter(call => call.path.endsWith('/recording-url')).length).toBeGreaterThan(calls);
  await expect.poll(() => player.locator('video').evaluate(element => element.currentTime)).toBeCloseTo(.1, 1);
  await expect(editor(page)).toHaveValue('Borrador durante la renovación de acceso');
  expect(api.logs.filter(call => call.method === 'DELETE')).toHaveLength(0);
});
