import { defineConfig } from '@playwright/test';

export default defineConfig({
  testDir: './tests/ui', timeout: 45_000, workers: 1, fullyParallel: false,
  reporter: 'list',
  use: {
    baseURL: 'http://127.0.0.1:4175',
    viewport: { width: 1440, height: 1100 },
    channel: 'chrome',
    trace: 'retain-on-failure',
  },
  webServer: {
    command: 'python3 -m http.server 4175 --directory dist --bind 127.0.0.1',
    url: 'http://127.0.0.1:4175',
    reuseExistingServer: false,
    timeout: 30_000,
  },
});
