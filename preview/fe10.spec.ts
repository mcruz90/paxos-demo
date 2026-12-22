import { test, expect, type Page } from '@playwright/test'
import { checkFe10 } from '../scripts/check-fe10.mjs'

function button(page: Page, name: string) {
  return page.getByRole('button', { name, exact: true })
}

let snapshotPath: string
test.beforeAll(() => {
  snapshotPath = checkFe10().snapshotPath
})

test.beforeEach(async ({ page }) => {
  await page.route('https://fonts.**', route => route.abort())
})

test('loading keeps focus, announces progress and shares snapshot across views', async ({ page }) => {
  let requests = 0
  let release!: () => void
  const gate = new Promise<void>(resolve => { release = resolve })
  await page.route('**' + snapshotPath, async route => {
    requests++
    await gate
    await route.continue()
  })
  await page.goto('/')
  const announcer = page.locator('span.sr-only[aria-live="polite"]')
  await expect(announcer).toHaveText('')
  expect(requests).toBe(0)
  const build = button(page, 'Build')
  await build.click()
  const status = page.locator('div[aria-hidden="true"]').filter({ hasText: 'Loading view…' })
  await expect(status).toBeVisible()
  await expect(page.locator('[aria-live], [role="status"]').filter({ hasText: 'Loading view…' })).toHaveCount(1)
  await expect(announcer).toHaveText('Loading view…')
  await expect(build).toBeFocused()
  release()
  await expect(page.locator('h1')).toHaveText('Control Plane')
  await expect(announcer).toHaveText('')
  await expect(build).toBeFocused()
  for (const [name, heading] of [
    ['Eval Rubric', 'Eval Rubric'],
    ['Live Trace & Evals', 'Technical Clinician & Evals Harness Inspector'],
    ['Scale', 'Onboard a New Client'],
  ]) {
    await button(page, name).click()
    await expect(page.locator('h1')).toHaveText(heading)
  }
  expect(requests).toBe(1)
})

test('failed route survives return and keyboard reload restores access', async ({ page }) => {
  await page.route('**' + snapshotPath, route => route.abort(), { times: 1 })
  await page.goto('/')
  await button(page, 'Build').click()
  const alert = page.getByRole('alert')
  await expect(alert).toContainText('signs you out')
  await button(page, 'Operate').click()
  await expect(alert).toHaveCount(0)
  await expect(button(page, 'Case Queue')).toBeVisible()
  await button(page, 'Build').click()
  await expect(alert).toContainText('start page')
  const reload = alert.getByRole('button', { name: 'Reload page' })
  await expect(reload).toHaveAttribute('type', 'button')
  await reload.focus()
  await reload.press('Enter')
  await expect(page.locator('h1')).toHaveText('ClearAuth')
  await button(page, 'Build').click()
  await expect(page.locator('h1')).toHaveText('Control Plane')
})
