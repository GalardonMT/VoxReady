import { test, expect } from '@playwright/test';

async function expectCentered(page, dialog) {
  const rect = await dialog.boundingBox();
  const viewport = page.viewportSize();
  expect(rect).not.toBeNull();
  expect(viewport).not.toBeNull();
  expect(Math.abs(rect.x + rect.width / 2 - viewport.width / 2)).toBeLessThan(2);
  expect(Math.abs(rect.y + rect.height / 2 - viewport.height / 2)).toBeLessThan(2);
}

test('client create, description and spokesperson forms open over the unchanged list', async ({ page }) => {
  const created = [];
  await page.route('**/api/master/**', route => {
    const url = new URL(route.request().url());
    if (url.pathname.endsWith('/spokespersons')) return route.fulfill({ json: { items: [], total: 0 } });
    if (url.pathname.endsWith('/clients') && route.request().method() === 'POST') {
      created.push(route.request().postDataJSON());
      return route.fulfill({ json: { id: 'client-2', name: created.at(-1).name, status: 'active', hasActiveAdmin: false } });
    }
    if (url.pathname.endsWith('/clients')) return route.fulfill({ json: { items: [{ id: 'client-1', name: 'Empresa de prueba', description: 'Descripción', status: 'active', hasActiveAdmin: true }], total: 1 } });
    return route.fulfill({ json: {} });
  });
  await page.goto('/?clientEditor');
  const list = page.getByRole('heading', { name: 'Empresas' });
  await expect(list).toBeVisible();
  const listY = (await list.boundingBox()).y;

  const createButton = page.getByRole('button', { name: /Nuevo cliente/ });
  await createButton.click();
  let dialog = page.getByRole('dialog', { name: 'Registrar cliente' });
  await expect(dialog).toBeVisible();
  await expectCentered(page, dialog);
  expect((await list.boundingBox()).y).toBe(listY);
  await expect.poll(() => page.evaluate(() => document.body.style.overflow)).toBe('hidden');
  await page.keyboard.press('Escape');
  await expect(dialog).toHaveCount(0);
  await expect(createButton).toBeFocused();

  const menu = page.getByLabel('Acciones para Empresa de prueba');
  await menu.click();
  await page.getByRole('button', { name: 'Editar descripción' }).click();
  dialog = page.getByRole('dialog', { name: 'Editar descripción de Empresa de prueba' });
  await expectCentered(page, dialog);
  expect((await list.boundingBox()).y).toBe(listY);
  await page.keyboard.press('Escape');
  await expect(menu).toBeFocused();

  await menu.click();
  await page.getByRole('button', { name: 'Gestionar voceros' }).click();
  dialog = page.getByRole('dialog', { name: 'Gestionar voceros' });
  await expectCentered(page, dialog);
  expect((await list.boundingBox()).y).toBe(listY);
  await page.keyboard.press('Escape');
  await expect(menu).toBeFocused();
  await expect.poll(() => page.evaluate(() => document.body.style.overflow)).toBe('');
  await createButton.click();
  await page.locator('#client-name').fill('Nueva empresa');
  await page.getByRole('dialog', { name: 'Registrar cliente' }).getByRole('button', { name: 'Guardar', exact: true }).click();
  await expect.poll(() => created.length).toBe(1);
  await expect(page.getByRole('dialog')).toHaveCount(0);
  await expect(createButton).toBeFocused();
});

test('schedule create and edit forms open over the unchanged calendar', async ({ page }) => {
  const created = [];
  const today = await page.evaluate(() => {
    const date = new Date();
    return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`;
  });
  await page.route(/\/(me\/(progress|schedule)|scenarios|microlessons\/recommendations|api\/sessions\/my)(\?|$)/, route => {
    const path = new URL(route.request().url()).pathname;
    if (path.endsWith('/me/progress')) return route.fulfill({ json: { lastN: 5, sessionsCount: 0, trendSessions: [], areas: [], recentSessions: [] } });
    if (path.endsWith('/me/schedule')) {
      if (route.request().method() === 'POST') { created.push(route.request().postDataJSON()); return route.fulfill({ json: { id: 'schedule-2', date: today, status: 'scheduled' } }); }
      return route.fulfill({ json: { dateFrom: today, dateTo: today, schedules: [{ id: 'schedule-1', date: today, status: 'scheduled', scenario: { id: 'scenario-1', title: 'Escenario de prueba', status: 'active', available: true }, sessionId: null }], sessions: [] } });
    }
    if (path.endsWith('/scenarios')) return route.fulfill({ json: { items: [{ id: 'scenario-1', title: 'Escenario de prueba' }], total: 1, page: 1, pageSize: 100 } });
    if (path.endsWith('/microlessons/recommendations')) return route.fulfill({ json: { items: [], total: 0 } });
    if (path.endsWith('/api/sessions/my')) return route.fulfill({ json: [] });
    return route.fulfill({ json: {} });
  });
  await page.goto('/?progressEditor');
  const calendar = page.getByLabel(/Calendario de/);
  await expect(calendar).toBeVisible();
  const calendarY = (await calendar.boundingBox()).y;
  const createButton = page.getByRole('button', { name: 'Agendar una práctica', exact: true });
  await createButton.click();
  let dialog = page.getByRole('dialog', { name: 'Agendar una práctica' });
  await expectCentered(page, dialog);
  expect((await calendar.boundingBox()).y).toBe(calendarY);
  await page.keyboard.press('Escape');
  await expect(createButton).toBeFocused();
  await page.getByRole('button', { name: 'Editar', exact: true }).click();
  dialog = page.getByRole('dialog', { name: 'Editar práctica' });
  await expectCentered(page, dialog);
  expect((await calendar.boundingBox()).y).toBe(calendarY);
  await page.keyboard.press('Escape');
  await expect(dialog).toHaveCount(0);
  await expect.poll(() => page.evaluate(() => document.body.style.overflow)).toBe('');
  await createButton.click();
  await page.getByRole('dialog', { name: 'Agendar una práctica' }).getByRole('button', { name: 'Agendar práctica' }).click();
  await expect.poll(() => created.length).toBe(1);
  expect(created[0]).toEqual({ date: today, scenarioId: 'scenario-1' });
  await expect(page.getByRole('dialog')).toHaveCount(0);
  await expect(createButton).toBeFocused();
});
