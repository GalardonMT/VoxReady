import { defineConfig } from '@playwright/test';
import { fileURLToPath } from 'node:url';

export default defineConfig({
  testDir: '.', testMatch: '**/bodyCalibration.integration.spec.mjs',
  fullyParallel: false, workers: 1, timeout: 60000,
  outputDir: '../../test-results/body-calibration', reporter: 'list',
  use: { baseURL: 'http://127.0.0.1:4318', channel: process.env.PLAYWRIGHT_CHANNEL || 'msedge',
    headless: true, viewport: { width: 1440, height: 900 }, trace: 'retain-on-failure' },
  webServer: { command: 'node tests/browser/bodyCalibration.server.mjs',
    cwd: fileURLToPath(new URL('../..', import.meta.url)),
    url: 'http://127.0.0.1:4318', reuseExistingServer: false, timeout: 30000 },
});
