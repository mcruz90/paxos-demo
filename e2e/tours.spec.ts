import { test, expect, type Page } from '@playwright/test'

const MAX_TOUR_STEPS = 24

function formatTourError(tourName: string, lastStep: string, selector: string, err: unknown): Error {
  const detail = err instanceof Error ? err.message : String(err)
  return new Error(`${tourName} tour failed after ${lastStep} waiting for ${selector}: ${detail}`, { cause: err })
}

async function verifyQueueInteractive(page: Page, setSelector: (selector: string) => void) {
  const queueBtn = page.getByRole('button', { name: 'Case Queue' })
  setSelector('button[name="Case Queue"]')
  if (await queueBtn.count() === 0) {
    setSelector('banner button[name="Operate"]')
    await page.getByRole('banner').getByRole('button', { name: 'Operate' }).click()
    setSelector('button[name="Case Queue"]')
  }
  await queueBtn.click()
  setSelector('heading[name="Case Queue"]')
  await expect(page.getByRole('heading', { name: 'Case Queue' })).toBeVisible()
}

// Drives a Joyride tour to completion using web-first waits for each step
// transition and floater opacity=1 settle (no sleeps, no swallowed click errors).
async function runTourToEnd(page: Page, tourName: string) {
  const overlay = page.locator('.react-joyride__overlay')
  const tooltip = page.locator('.react-joyride__tooltip')
  let lastStep = 'initial start'
  let activeSelector = '.react-joyride__overlay'

  try {
    await expect(overlay).toBeVisible({ timeout: 5000 })
    for (let step = 0; step < MAX_TOUR_STEPS; step++) {
      activeSelector = `#react-joyride-step-${step} .react-joyride__tooltip[data-joyride-step="${step}"]`
      const stepFloater = page.locator(`#react-joyride-step-${step}`)
      const stepTooltip = page.locator(activeSelector)
      await expect(stepTooltip).toBeVisible({ timeout: 6000 })
      activeSelector = `#react-joyride-step-${step} (opacity: 1)`
      await expect(stepFloater).toHaveCSS('opacity', '1', { timeout: 6000 })

      const title = (await stepTooltip.locator('#joyride-tooltip-title').allTextContents()).join('').trim() || '(untitled)'
      const primary = stepTooltip.locator('[data-action="primary"]')
      activeSelector = `${activeSelector} [data-action="primary"]`
      await expect(primary).toBeVisible({ timeout: 5000 })
      const buttonLabel = ((await primary.textContent()) ?? '').trim()
      lastStep = `step ${step} ("${title}", primary="${buttonLabel}")`

      await primary.click({ timeout: 5000 })
      if (buttonLabel === 'Last') {
        activeSelector = '.react-joyride__overlay (detached)'
        await expect(overlay).toHaveCount(0, { timeout: 6000 })
        await expect(tooltip).toHaveCount(0, { timeout: 6000 })
        await verifyQueueInteractive(page, s => { activeSelector = s })
        return
      }
      activeSelector = `.react-joyride__tooltip[data-joyride-step="${step + 1}"]`
      await expect(page.locator(activeSelector)).toBeVisible({ timeout: 6000 })
    }
    throw new Error(`Exceeded ${MAX_TOUR_STEPS} steps without reaching "Last"`)
  } catch (err) {
    throw formatTourError(tourName, lastStep, activeSelector, err)
  }
}

const AUDIENCE_TOURS = [
  { name: 'Build', card: 'Evaluating the AI Lead' },
  { name: 'Operate', card: 'A prospective client' },
  { name: 'Scale', card: 'An investor or exec' },
]

for (const t of AUDIENCE_TOURS) {
  test(`${t.name} tour advances and exits cleanly`, async ({ page }) => {
    const errors: string[] = []
    page.on('pageerror', e => errors.push(String(e)))
    await page.goto('/')
    await page.getByText(t.card).click()
    if (t.name === 'Build') {
      await expect(page.locator('#react-joyride-step-0')).toHaveCSS('opacity', '1', { timeout: 5000 })
      await page.screenshot({ path: 'e2e/__screens__/tour-running.png' })
    }
    await runTourToEnd(page, t.name)
    expect(errors, errors.join('\n')).toEqual([])
  })
}

test('Overview tour advances and exits cleanly', async ({ page }) => {
  const errors: string[] = []
  page.on('pageerror', e => errors.push(String(e)))
  await page.goto('/')
  await page.getByRole('button', { name: /90-second overview/ }).click()
  await runTourToEnd(page, 'Overview')
  expect(errors, errors.join('\n')).toEqual([])
})
