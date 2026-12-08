import { defineConfig } from '@playwright/test';
import { fileURLToPath } from 'node:url';

export default defineConfig({
  testDir: '.', testMatch: '**/*.spec.mjs', fullyParallel: false, workers: 1,
  timeout: 30000, outputDir: '../../test-results', reporter: 'list',
  use: { baseURL: 'http://127.0.0.1:4317', channel: process.env.PLAYWRIGHT_CHANNEL, headless: true,
    viewport: { width: 1400, height: 1000 }, trace: 'retain-on-failure' },
  webServer: { command: 'node tests/browser/labelingQueue.server.mjs', cwd: fileURLToPath(new URL('../..', import.meta.url)),
    url: 'http://127.0.0.1:4317', reuseExistingServer: false, timeout: 30000 },
});
