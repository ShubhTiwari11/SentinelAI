import { defineConfig } from '@playwright/test'
export default defineConfig({
  testDir: './tests',
  workers: 1,
  timeout: 30000,
  use: {
    baseURL: 'http://127.0.0.1:18123',
    channel: process.env.CI ? 'chromium' : 'chrome',
    trace: 'retain-on-failure',
  },
  webServer: {
    command:
      'cd .. && STATE_DIR=$(mktemp -d) .venv/bin/uvicorn sentinel.api:app --port 18123 --no-access-log',
    url: 'http://127.0.0.1:18123/api/ready',
    timeout: 100000,
  },
  projects: [
    { name: 'desktop', use: { viewport: { width: 1440, height: 900 } } },
    { name: 'mobile', use: { viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true } },
  ],
})
