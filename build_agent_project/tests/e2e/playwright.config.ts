import path from 'node:path'
import { defineConfig, devices } from '@playwright/test'

const root = path.resolve(__dirname, '../..')

export default defineConfig({
  testDir: './tests',
  timeout: 360_000,
  expect: { timeout: 15_000 },
  workers: 1,
  retries: 0,
  fullyParallel: false,
  reporter: [['line']],
  use: {
    baseURL: 'http://localhost:7100',
    trace: 'on-first-retry',
    screenshot: 'only-on-failure',
  },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'] } }],
  webServer: [
    {
      command: 'uv run uvicorn app.main:app --port 7101',
      cwd: path.join(root, 'apps/api'),
      url: 'http://localhost:7101/api/health',
      reuseExistingServer: true,
      timeout: 180_000,
    },
    {
      command: 'npm run dev -- --port 7100 --strictPort',
      cwd: path.join(root, 'apps/web'),
      url: 'http://localhost:7100',
      reuseExistingServer: true,
      timeout: 180_000,
    },
  ],
})
