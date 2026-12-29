import { chromium } from 'playwright'
import assert from 'node:assert/strict'

const browser = await chromium.launch({ channel: process.env.CI ? 'chromium' : 'chrome' })
const page = await browser.newPage({ viewport: { width: 1440, height: 960 } })
try {
  await page.goto('http://127.0.0.1:18080/')
  await page.getByText('Cluster mode').waitFor()
  await page.locator('tbody .name').first().waitFor()
  await page.screenshot({ path: '../docs/screenshots/cluster.png' })
  await page.locator('tbody .name').first().click()
  await page.getByText('Root-cause candidates').waitFor()
  assert.ok(await page.locator('.candidate').count())
  await page.getByText('Generate report').click()
  await page.getByText('Recommended resolution').waitFor()
  await page.getByText('System health').click()
  await page.getByText('FastAPI').waitFor()
  assert.equal(await page.locator('.service .Healthy').count(), 7)
  await page.screenshot({ path: '../docs/screenshots/services.png' })
  console.log('Live dashboard, K8sGPT evidence, ranked report and 7 service checks passed')
} finally {
  await browser.close()
}
