import { expect, test } from './liveFixture'

const PEDIATRIC_CASE_ID = '42010000-0000-4000-8000-000000000001'

test('live case queue: renders real backend cases and opens live assessment workspace', async ({ livePage: page }) => {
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
