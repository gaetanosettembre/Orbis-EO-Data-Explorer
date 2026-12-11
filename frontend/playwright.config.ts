import { defineConfig, devices } from '@playwright/test'

// End-to-end tests against a real Orbis server on synthetic data (see e2e/server.py).
// Run `npm run build` first: the server serves the built UI. No network access is needed:
// every request that does not go to the local server is blocked by the tests.
const PORT = 8799

export default defineConfig({
  testDir: 'e2e',
  timeout: 60_000,
  expect: { timeout: 15_000 },
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? [['list'], ['html', { open: 'never' }]] : 'list',
  use: {
    baseURL: `http://127.0.0.1:${String(PORT)}`,
    trace: 'retain-on-failure',
    viewport: { width: 1440, height: 900 },
  },
  projects: [
    {
      name: 'chromium',
      use: {
        ...devices['Desktop Chrome'],
        viewport: { width: 1440, height: 900 },
        // Software WebGL so MapLibre runs on machines without a GPU (CI runners).
        launchOptions: { args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader'] },
      },
    },
  ],
  webServer: {
    command: `uv run python frontend/e2e/server.py --port ${String(PORT)}`,
    cwd: '..',
    url: `http://127.0.0.1:${String(PORT)}/api/health`,
    timeout: 120_000,
    reuseExistingServer: !process.env.CI,
  },
})
