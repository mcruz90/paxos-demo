import { test, expect } from '@playwright/test'

test('case queue: action-needed grouping, Due column, no overdue, no New Case, auto-sync', async ({ page }) => {
  await page.goto('/')
  await page.getByRole('button', { name: 'Case Queue' }).click()

  await expect(page.getByRole('heading', { name: 'Case Queue' })).toBeVisible()

  // Auto-import indicator (no manual entry)
  await expect(page.getByText('Auto-synced from Epic · live')).toBeVisible()
  await expect(page.getByRole('button', { name: /New Case/ })).toHaveCount(0)

  // Grouped by action needed
  await expect(page.getByText('Review & approve')).toBeVisible()
  await expect(page.getByText('Respond to payer')).toBeVisible()
  await expect(page.getByText('Needs investigation')).toBeVisible()

  // Derived deadline label on case row, and NO overdue tier anywhere
  const ph3102Row = page.getByRole('button', { name: /Case #PH-3102/ })
  await expect(ph3102Row).toBeVisible()
  await expect(ph3102Row.getByText(/Appeal by May 8, 2027/)).toBeVisible()
  await expect(page.getByText(/Overdue/i)).toHaveCount(0)

  await page.screenshot({ path: 'e2e/__screens__/queue.png', fullPage: true })
})
