import { expect, test } from '@playwright/test'
import { meeting1 } from '../mocked-responses/mock-meeting-1'
import { mockBackend } from '../utilities/mock-backend'
import { json } from '../utilities/routes/general'

const path = `/transcriptions/${meeting1.id}/keywords`

test.beforeEach(async ({ page }) => {
  await mockBackend(page)
})

test('renders generated keywords in their stored order at the direct URL', async ({
  page,
}) => {
  const keywords = ['Procurement', 'Freedom of information', 'R&D <budget>']
  await page.route(`**/api/proxy${path}`, (route) =>
    route.fulfill(json(200, keywords))
  )
  await page.goto(path)

  await expect(
    page.getByRole('heading', { name: 'Search keywords' })
  ).toBeVisible()
  await expect(
    page.getByRole('list', { name: 'Keywords' }).locator('.govuk-tag')
  ).toHaveText(keywords)
})

test('shows an empty state when no keywords have been generated', async ({
  page,
}) => {
  await page.route(`**/api/proxy${path}`, (route) =>
    route.fulfill(json(200, []))
  )
  await page.goto(path)

  await expect(
    page.getByText('No search keywords have been generated.')
  ).toBeVisible()
  await expect(page.locator('main li')).toHaveCount(0)
})

for (const status of [404, 500]) {
  test(`shows a load error rather than an empty state for HTTP ${status}`, async ({
    page,
  }) => {
    await page.route(`**/api/proxy${path}`, (route) =>
      route.fulfill(json(status, { detail: 'Unavailable' }))
    )
    await page.goto(path)

    await expect(page.getByRole('main').getByRole('alert')).toContainText(
      'Unable to load search keywords.'
    )
    await expect(
      page.getByText('No search keywords have been generated.')
    ).toHaveCount(0)
  })
}
