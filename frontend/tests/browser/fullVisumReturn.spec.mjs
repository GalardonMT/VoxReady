import { test, expect } from '@playwright/test';

for (const [source, label, destination] of [
  ['history', 'Volver a mi progreso', 'u7:'],
  ['completed', 'Volver a la vista previa', 'u6:session-1'],
]) {
  test(`full Visum report returns to ${source}`, async ({ page }) => {
    await page.route('**/api/sessions/session-1/report', route => route.fulfill({ json: {
      sessionId: 'session-1', status: 'completed', overallScore: 80,
      narrative: { strengths: [], improvements: [], crossSignal: '' }, areaScores: [],
    } }));
    await page.goto(`/?fullReportSource=${source}`);
    const button = page.getByRole('button', { name: `← ${label}` }).first();
    await expect(button).toBeVisible();
    await button.click();
    await expect(page.locator('#root')).toHaveAttribute('data-navigation', destination);
  });
}
