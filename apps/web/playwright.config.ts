import { existsSync } from 'node:fs'
import { defineConfig } from '@playwright/test'

const API = 'http://127.0.0.1:8000'
const WEB = 'http://127.0.0.1:4173'

/**
 * Replay-mode e2e: the FastAPI fixture server plus a production build of the
 * web app. No network and no live model calls are involved.
 *
 * Browser selection: the environment's bundled Chromium may not match this
 * Playwright version, so prefer an installed system Chrome when there is one.
 * Any machine can override with PLAYWRIGHT_CHANNEL (or install the bundled
 * browser with `pnpm exec playwright install chromium`).
 */
const systemChrome = ['/usr/bin/google-chrome-stable', '/usr/bin/google-chrome'].some((path) =>
  existsSync(path),
)
const channel = (process.env.PLAYWRIGHT_CHANNEL as 'chrome' | undefined) ?? (systemChrome ? 'chrome' : undefined)
export default defineConfig({
  testDir: './e2e',
  timeout: 60_000,
  expect: { timeout: 15_000 },
  fullyParallel: false,
  workers: 1,
  reporter: [['list']],
  use: {
    baseURL: WEB,
    headless: true,
    channel,
    trace: 'retain-on-failure',
  },
  webServer: [
    {
      command: 'python -m uvicorn api.main:app --app-dir ../../services/api/src --host 127.0.0.1 --port 8000',
      url: `${API}/health`,
      reuseExistingServer: true,
      timeout: 60_000,
    },
    {
      command: 'pnpm build && pnpm preview --host 127.0.0.1 --port 4173',
      url: WEB,
      reuseExistingServer: true,
      timeout: 180_000,
    },
  ],
})
