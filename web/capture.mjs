import { chromium } from 'playwright'
const browser = await chromium.launch({ channel: process.env.CI ? 'chromium' : 'chrome' })
for (const width of [1440, 390, 1000]) {
  const page = await browser.newPage({
    viewport: { width, height: width === 390 ? 844 : 960 },
    reducedMotion: 'reduce',
  })
  page.on('pageerror', console.error)
  page.on('console', (msg) => {
    if (msg.type() === 'error') console.error(msg.text())
  })
  const pages = {
    overview: 'Incident trends',
    incidents: 'CrashLoopBackOff',
    investigation: 'Root-cause candidates',
    model: 'Evaluation results',
    health: 'FastAPI',
  }
  for (const [name, text] of Object.entries(pages)) {
    if (width === 1000 && name !== 'overview') continue
    await page.goto((process.env.BASE_URL || 'http://127.0.0.1:8000') + '/#' + name)
    await page.getByText(text, { exact: true }).first().waitFor()
    await page.evaluate(() => document.fonts.ready)
    if (name === 'investigation') await page.getByText('Generate report').click()
    await page.mouse.move(1, 1)
    await page.waitForTimeout(800)
    console.log(
      width,
      name,
      await page.evaluate(() => ({
        w: document.documentElement.scrollWidth,
        overflow: [...document.querySelectorAll('section,.scroll,aside,.titlebar')]
          .filter((e) => e.scrollWidth > e.clientWidth + 1)
          .map((e) => e.className),
      })),
    )
    await page.screenshot({ path: `../docs/screenshots/${name}-${width}.png`, fullPage: false })
  }
  await page.close()
}
await browser.close()
