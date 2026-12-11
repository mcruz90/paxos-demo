import { test as base, expect, type Page } from '@playwright/test'

declare const process: { env: Record<string, string | undefined> }

export type AppMode = 'demo' | 'live'

export interface LiveModeOptions {
  expectedMode: AppMode
}

export async function requireLiveSignIn(page: Page): Promise<void> {
  const loginHeading = page.getByRole('heading', { name: 'ClearAuth — live sign in' })
  const landingHeading = page.getByRole('heading', { name: 'Or explore by role' })
  const demoBadge = page.getByText('Demo', { exact: true })

  await expect(
    loginHeading.or(landingHeading).or(demoBadge).first(),
    'Expected live sign-in gate ("ClearAuth — live sign in"), or demo landing/badge.',
  ).toBeVisible()

  if (await landingHeading.isVisible() || await demoBadge.isVisible()) {
    throw new Error(
      'Live E2E expected live sign-in ("ClearAuth — live sign in"), but the page looks like the demo build. Is VITE_API_BASE_URL unset?',
    )
  }

  await expect(loginHeading).toBeVisible()
  await page.getByLabel('Username').fill(process.env.DEMO_USER ?? 'reviewer')
  await page.getByLabel('Password').fill(process.env.DEMO_PASSWORD ?? 'clearauth-demo')
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByRole('button', { name: 'Case Queue' })).toBeVisible()
  await expect(page.getByRole('button', { name: /Sign out/ })).toBeVisible()
}

export const test = base.extend<LiveModeOptions & { livePage: Page }>({
  expectedMode: ['live', { option: true }],
  livePage: async ({ page, expectedMode }, use) => {
    if (expectedMode !== 'live') {
      throw new Error(`Live E2E test requires expectedMode="live", received "${expectedMode}".`)
    }
    await page.goto('/')
    await requireLiveSignIn(page)
    await use(page)
  },
})

export { expect }
