import { test, expect } from '@playwright/test';

async function prepare(page) {
  const topic = { id: 'topic-1', name: 'Crisis de prueba', context: 'Contexto de prueba', optics: 'empathetic', audience: 'leadership',
    status: 'active', keyMessages: ['Informar con claridad'], redLines: ['No prometer plazos'], scenarios: [],
    questions: [{ id: 'q-1', text: '¿Qué ocurrió?', status: 'active' }, { id: 'q-2', text: '¿Qué harán?', status: 'active' }] };
  const saved = [];
  await page.route('**/api/master/**', route => {
    const request = route.request();
    if (request.url().includes('/clients')) return route.fulfill({ json: { items: [{ id: 'client-1', name: 'Empresa de prueba' }] } });
    if (request.method() === 'POST' || request.method() === 'PUT') saved.push(request.postDataJSON());
    return route.fulfill({ json: topic });
  });
  await page.goto('/?topicEditor=topic-1');
  await expect(page.locator('#topic-name')).toHaveValue(topic.name);
  return saved;
}

test('topic sections preserve edits and reveal an invalid field when saved while closed', async ({ page }) => {
  const saved = await prepare(page);
  await expect(page.locator('details[open]')).toHaveCount(1);
  const info = page.locator('details').filter({ has: page.locator('#topic-name') });
  await page.locator('#topic-name').fill('Tema actualizado');
  await info.locator('summary').click();
  await page.getByRole('button', { name: 'Guardar tema', exact: true }).click();
  await expect.poll(() => saved.length).toBe(1);
  expect(saved[0].name).toBe('Tema actualizado');
  await info.locator('summary').click();
  await page.locator('#topic-name').fill('');
  await info.locator('summary').click();
  await page.getByRole('button', { name: 'Guardar tema', exact: true }).click();
  await expect(page.locator('#topic-name')).toBeVisible();
  await expect(page.locator('#topic-name')).toBeFocused();
  expect(saved.length).toBe(1);
});

test('scenario sections keep question order, show a review and reveal missing questions', async ({ page }) => {
  const saved = await prepare(page);
  await page.getByText('4. Escenarios asociados', { exact: true }).click();
  await page.getByRole('button', { name: '+ Crear Escenario', exact: true }).click();
  const form = page.getByRole('form', { name: 'Crear escenario', exact: true });
  await form.locator('#scenario-title').fill('Escenario de prueba');
  await form.getByRole('button', { name: 'Sanitaria', exact: true }).click();
  await form.getByRole('button', { name: 'Intermedio', exact: true }).click();
  await form.locator('#scenario-minutes').fill('10');
  await form.locator('#scenario-client').selectOption('client-1');
  await form.getByText('1. Datos del escenario', { exact: true }).click();
  await form.getByRole('button', { name: 'Guardar escenario', exact: true }).click();
  await expect(form.locator('#scenario-questions')).toBeVisible();
  await expect(form.locator('#scenario-questions')).toBeFocused();
  const add = form.getByRole('button', { name: '+ Agregar', exact: true });
  await add.nth(1).click();
  await add.nth(0).click();
  await form.getByText('2. Seleccionar preguntas', { exact: true }).click();
  await form.getByText('3. Revisar y guardar', { exact: true }).click();
  await expect(form.locator('dd').filter({ hasText: 'Empresa de prueba' })).toBeVisible();
  const questions = form.locator('details').last().getByRole('listitem');
  await expect(questions).toHaveText(['¿Qué harán?', '¿Qué ocurrió?']);
  await form.getByRole('button', { name: 'Guardar escenario', exact: true }).click();
  await expect.poll(() => saved.length).toBe(1);
  expect(saved[0].questionIds).toEqual(['q-2', 'q-1']);
});
