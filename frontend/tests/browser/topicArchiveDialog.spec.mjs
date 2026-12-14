import { test, expect } from '@playwright/test';

test('archive confirmation stays centered in the viewport', async ({ page }) => {
  await page.route('**/api/master/topics?status=all', route => route.fulfill({ json: { items: [{
    id: 'topic-1', name: 'Tema de prueba', context: 'Contexto', optics: 'empathetic', audience: 'leadership',
    status: 'active', questionCount: 2, scenarioCount: 1, clients: [],
  }] } }));
  await page.goto('/?topicCatalog');
  await page.getByRole('button', { name: /archivar/i }).click();
  const dialog = page.getByRole('dialog');
  await expect(dialog).toBeVisible();
  const rect = await dialog.boundingBox();
  const viewport = page.viewportSize();
  expect(rect).not.toBeNull();
  expect(viewport).not.toBeNull();
  expect(Math.abs(rect.x + rect.width / 2 - viewport.width / 2)).toBeLessThan(2);
  expect(Math.abs(rect.y + rect.height / 2 - viewport.height / 2)).toBeLessThan(2);
});
