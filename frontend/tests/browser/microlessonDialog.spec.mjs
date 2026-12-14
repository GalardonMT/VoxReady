import { test, expect } from '@playwright/test';

test('micro lesson editor opens over the list without moving it and restores scrolling on close', async ({ page }) => {
  await page.route('**/api/master/microlessons**', route => route.fulfill({ json: {
    items: route.request().url().includes('/clients') ? [{ id: 'client-1', name: 'Empresa', status: 'active' }] : [],
  } }));
  await page.goto('/?microEditor');
  const create = page.getByRole('button', { name: '＋ Nueva microlección', exact: true });
  await expect(create).toBeEnabled();
  const list = page.getByRole('region', { name: 'Microlecciones', exact: true });
  const before = await list.boundingBox();
  await create.click();
  const dialog = page.getByRole('dialog', { name: 'Crear microlección' });
  await expect(dialog).toBeVisible();
  const box = await dialog.boundingBox();
  const viewport = page.viewportSize();
  expect(Math.abs(box.x + box.width / 2 - viewport.width / 2)).toBeLessThan(3);
  expect(Math.abs(box.y + box.height / 2 - viewport.height / 2)).toBeLessThan(3);
  expect((await list.boundingBox()).y).toBe(before.y);
  await expect.poll(() => page.evaluate(() => document.body.style.overflow)).toBe('hidden');
  await dialog.getByLabel('Título *', { exact: true }).fill('Contenido de prueba');
  await dialog.getByRole('button', { name: 'Cerrar', exact: true }).click();
  await expect(dialog).toHaveCount(0);
  await expect(create).toBeFocused();
  await expect.poll(() => page.evaluate(() => document.body.style.overflow)).toBe('');
  await create.click();
  await expect(dialog).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(dialog).toHaveCount(0);
});

test('assignment dialog keeps the list in place and confirmation cancels without closing it', async ({ page }) => {
  const assignment = { id: 'assignment-1', userId: 'person-1', userDisplayName: 'Vocero de prueba', userEmail: 'vocero@example.invalid',
    status: 'assigned', sortOrder: 1, assignedAt: '2026-12-01T12:00:00Z' };
  await page.route('**/api/master/microlessons**', route => {
    const url = route.request().url();
    const items = url.includes('/spokespersons') ? [] : url.includes('/assignments') ? [assignment]
      : url.includes('/clients') ? [{ id: 'client-1', name: 'Empresa', status: 'active' }]
        : [{ id: 'lesson-1', title: 'Microlección de prueba', clientId: 'client-1', clientName: 'Empresa', status: 'active' }];
    return route.fulfill({ json: { items } });
  });
  await page.goto('/?microEditor');
  const trigger = page.getByRole('button', { name: 'Asignar voceros', exact: true });
  await expect(trigger).toBeEnabled();
  const list = page.getByRole('region', { name: 'Microlecciones', exact: true });
  const before = await list.boundingBox();
  await trigger.click();
  const dialog = page.getByRole('dialog', { name: 'Asignar voceros', exact: true });
  await expect(dialog).toBeVisible();
  await expect(dialog).toContainText('Vocero de prueba');
  expect((await list.boundingBox()).y).toBe(before.y);
  const box = await dialog.boundingBox();
  const viewport = page.viewportSize();
  expect(Math.abs(box.x + box.width / 2 - viewport.width / 2)).toBeLessThan(3);
  expect(Math.abs(box.y + box.height / 2 - viewport.height / 2)).toBeLessThan(3);
  await dialog.getByRole('button', { name: 'Archivar asignación', exact: true }).click();
  const confirm = page.getByRole('dialog', { name: 'Confirmar acción' });
  await expect(confirm).toBeVisible();
  await confirm.getByRole('button', { name: 'Cancelar', exact: true }).click();
  await expect(dialog).toBeVisible();
  await expect.poll(() => page.evaluate(() => document.body.style.overflow)).toBe('hidden');
  await dialog.getByRole('button', { name: 'Cerrar', exact: true }).click();
  await expect(dialog).toHaveCount(0);
  await expect(trigger).toBeFocused();
  await expect.poll(() => page.evaluate(() => document.body.style.overflow)).toBe('');
});
