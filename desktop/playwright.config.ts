import { defineConfig } from '@playwright/test';
export default defineConfig({ testDir: './tests/ui', timeout: 45000, workers: 1, fullyParallel: false, reporter: 'list', use: { trace: 'retain-on-failure' } });
