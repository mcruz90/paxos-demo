import { test as base, expect, type Page } from '@playwright/test'

declare const process: { env: Record<string, string | undefined> }

export type AppMode = 'demo' | 'live'

export interface LiveModeOptions {
  expectedMode: AppMode
}

async function detectEntryMode(page: Page): Promise<'demo' | 'live'> {
  const loginHeading = page.getByRole('heading', { name: 'ClearAuth — live sign in' })
  const landingHeading = page.getByRole('heading', { name: 'Or explore by role' })
  const demoBadge = page.getByRole('banner').getByText('Demo', { exact: true })
  const demoWordmark = page.getByText('ClearAuth (Demo)', { exact: true })

  let detected: 'loading' | 'demo' | 'live' = 'loading'
  await expect
    .poll(
      async () => {
        if (await landingHeading.isVisible() || await demoBadge.isVisible() || await demoWordmark.isVisible()) {
          detected = 'demo'
        } else if (await loginHeading.isVisible()) {
          detected = 'live'
        } else {
          detected = 'loading'
        }
        return detected
      },
      { message: 'Expected live sign-in gate ("ClearAuth — live sign in") or demo build markers to render.' },
    )
    .not.toBe('loading')

  if (detected === 'demo') return 'demo'
  await expect(loginHeading).toBeVisible()
  await expect(landingHeading, 'Demo landing heading must not render in live mode.').toHaveCount(0)
  await expect(demoBadge, 'Demo mode badge must not render in live mode.').toHaveCount(0)
  await expect(demoWordmark, 'Demo wordmark must not render in live mode.').toHaveCount(0)
  return 'live'
}

export async function requireLiveSignIn(page: Page): Promise<void> {
  if ((await detectEntryMode(page)) === 'demo') {
    throw new Error(
      'Live E2E expected live sign-in ("ClearAuth — live sign in"), but the page looks like the demo build. Is VITE_API_BASE_URL unset?',
    )
  }

  await page.getByLabel('Username').fill(process.env.DEMO_USER ?? 'reviewer')
  await page.getByLabel('Password').fill(process.env.DEMO_PASSWORD ?? 'clearauth-demo')
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByRole('button', { name: 'Case Queue' })).toBeVisible()
  await expect(page.getByRole('button', { name: /Sign out/ })).toBeVisible()
  await expect(page.getByRole('banner').getByText('Live', { exact: true })).toBeVisible()
  await expect(page.getByRole('banner').getByText('Demo', { exact: true })).toHaveCount(0)
  await expect(page.getByText('ClearAuth (Demo)', { exact: true })).toHaveCount(0)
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
