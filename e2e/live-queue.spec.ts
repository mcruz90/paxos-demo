import { test, expect, type Page } from '@playwright/test'

declare const process: { env: Record<string, string | undefined> }

const PEDIATRIC_CASE_ID = '42010000-0000-4000-8000-000000000001'

async function loginIfLiveMode(page: Page): Promise<boolean> {
  const loginHeading = page.getByRole('heading', { name: 'ClearAuth — live sign in' })
  const landingHeading = page.getByRole('heading', { name: 'Or explore by role' })
  await expect(loginHeading.or(landingHeading)).toBeVisible()
  if (!(await loginHeading.isVisible())) return false

  await page.getByLabel('Username').fill(process.env.DEMO_USER ?? 'reviewer')
  await page.getByLabel('Password').fill(process.env.DEMO_PASSWORD ?? 'clearauth-demo')
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByRole('button', { name: 'Case Queue' })).toBeVisible()
  return true
}

test('live case queue: renders real backend cases and opens live assessment workspace', async ({ page }) => {
  await page.goto('/')
  const isLive = await loginIfLiveMode(page)
  test.skip(!isLive, 'Demo mode active (VITE_API_BASE_URL unset); skipping live case queue E2E')

  await page.getByRole('button', { name: 'Case Queue' }).click()
  await expect(page.getByText('LIVE', { exact: true }).first()).toBeVisible()
  await expect(page.getByText(/Fixture-driven case queue/)).toHaveCount(0)
  await expect(page.getByText('Margaret Vance')).toHaveCount(0)

  const caseRow = page.locator(`[data-case-id="${PEDIATRIC_CASE_ID}"]`)
  await expect(caseRow).toBeVisible()
  await expect(caseRow).toContainText('PT-4201')
  await expect(caseRow).toContainText(PEDIATRIC_CASE_ID)
  await expect(caseRow).toContainText(/Ready — not approved|Blocked — review required|No PA required/i)
  await expect(caseRow).toContainText(/Met/)

  await caseRow.click()
  const checklist = page.locator('#tour-criteria-checklist')
  await expect(checklist).toBeVisible()
  await expect(checklist.getByText(/backend assessment rev \d+/i)).toBeVisible()

  await page.getByRole('button', { name: 'Back to Queue' }).click()
  await expect(caseRow).toBeVisible()
})
