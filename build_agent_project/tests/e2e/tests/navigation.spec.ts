import { expect, test } from '@playwright/test'

for (const route of ['/runs', '/settings']) {
  test(`navigation: ${route} loads without console errors`, async ({ page }) => {
    const errors: string[] = []
    page.on('console', (m) => {
      if (m.type() === 'error') errors.push(m.text())
    })
    page.on('pageerror', (e) => errors.push(String(e)))
    const resp = await page.goto(route)
    expect(resp?.status()).toBe(200)
    await page.waitForLoadState('networkidle')
    await expect(page.locator('body')).not.toBeEmpty()
    expect(errors).toEqual([])
  })
}
