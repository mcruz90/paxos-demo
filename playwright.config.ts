import { defineConfig, devices } from '@playwright/test'
import type { LiveModeOptions } from './e2e/liveFixture'

const LIVE_SPECS = ['**/discovery.spec.ts', '**/live-queue.spec.ts']

// E2E specs live in e2e/ (outside src/, so the app's tsc build ignores them).
// Reuses the running dev server on :5173 if present, else starts one.
export default defineConfig<LiveModeOptions>({
  testDir: './e2e',
  fullyParallel: true,
  forbidOnly: !!process.env.CI,
  retries: 0,
  workers: 1,
  reporter: 'list',
  use: {
    baseURL: 'http://localhost:5173',
    headless: true,
    trace: 'on-first-retry',
    screenshot: 'only-on-failure',
  },
  projects: [
    {
      name: 'demo',
      testIgnore: LIVE_SPECS,
      use: { ...devices['Desktop Chrome'], expectedMode: 'demo' },
    },
    {
      name: 'live',
      testMatch: LIVE_SPECS,
      use: { ...devices['Desktop Chrome'], expectedMode: 'live' },
    },
  ],
  webServer: {
    command: 'npm run dev',
    url: 'http://localhost:5173',
    reuseExistingServer: true,
    timeout: 120_000,
  },
})
