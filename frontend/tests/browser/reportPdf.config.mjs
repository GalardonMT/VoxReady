import { defineConfig } from '@playwright/test';
import { fileURLToPath } from 'node:url';

export default defineConfig({
  testDir: '.', testMatch: 'reportPdf.spec.mjs', workers: 1, timeout: 120000,
  outputDir: '../../test-results/report-pdf', reporter: 'list',
  use: { baseURL: 'http://127.0.0.1:4321', channel: process.env.PLAYWRIGHT_CHANNEL || 'chrome', headless: true },
  webServer: { command: 'node tests/browser/reportPdf.server.mjs', cwd: fileURLToPath(new URL('../..', import.meta.url)), url: 'http://127.0.0.1:4321', reuseExistingServer: false, timeout: 30000 },
});
