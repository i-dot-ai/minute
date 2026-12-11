import { mockBackend } from '@/tests/e2e-mocked/utilities/mock-backend'
import { expect, test } from '@playwright/test'
import AxeBuilder from '@axe-core/playwright'

test.use({ timezoneId: 'Europe/London' })

test('create, hide and revoke an API token', async ({ page }) => {
  await mockBackend(page)
  const metadata = {
    id: 'f1d813a0-7ed4-44eb-aec9-3ef9cc7e02d8',
    name: 'Local script',
    created_datetime: '2026-12-10T10:00:00Z',
    expires_at: '2027-01-09T10:00:00Z',
  }
  const token = 'minute_test-secret-only-returned-on-creation'
  let exists = false
  await page.route('**/api/proxy/users/me/api-tokens', async (route) => {
    if (route.request().method() === 'POST') {
      expect(route.request().postDataJSON()).toEqual({ name: 'Local script' })
      exists = true
      return route.fulfill({ status: 201, json: { ...metadata, token } })
    }
    return route.fulfill({ json: exists ? [metadata] : [] })
  })
  await page.route(
    `**/api/proxy/users/me/api-tokens/${metadata.id}`,
    (route) => {
      expect(route.request().method()).toBe('DELETE')
      exists = false
      return route.fulfill({ status: 204 })
    }
  )
  await page.goto('/profile')
  await page.getByRole('link', { name: 'Manage API tokens' }).click()
  await expect(page.getByText('You have no API tokens.')).toBeVisible()
  await page.getByLabel('Token name').fill('Local script')
  await page.getByRole('button', { name: 'Create token', exact: true }).click()
  await expect(page.getByLabel('New API token')).toHaveValue(token)
  const table = page.getByRole('table', { name: 'Your tokens' })
  await expect(table.getByRole('columnheader')).toHaveText([
    'Token name',
    'Date created',
    'Expiry date',
    'Actions',
  ])
  const row = table
    .getByRole('row')
    .filter({ has: page.getByRole('rowheader', { name: 'Local script' }) })
  await expect(row.getByRole('cell').nth(0)).toHaveText('10 Dec 2026, 10:00')
  await expect(row.getByRole('cell').nth(1)).toHaveText('9 Jan 2027, 10:00')
  await expect(
    row.getByRole('button', { name: 'Revoke Local script' })
  ).toBeVisible()
  const accessibility = await new AxeBuilder({ page }).analyze()
  expect(accessibility.violations).toEqual([])
  await page.setViewportSize({ width: 375, height: 812 })
  const mobileDates = row.getByRole('rowheader')
  await expect(mobileDates).toContainText('Date created: 10 Dec 2026, 10:00')
  await expect(mobileDates).toContainText('Expiry date: 9 Jan 2027, 10:00')
  await expect(mobileDates.locator('time').first()).toBeVisible()
  await expect(mobileDates.locator('time').last()).toBeVisible()
  await expect(
    row.getByRole('button', { name: 'Revoke Local script' })
  ).toBeVisible()
  await page.getByRole('button', { name: 'Hide token' }).click()
  await expect(page.getByLabel('New API token')).toHaveCount(0)
  await page.reload()
  await expect(page.getByLabel('New API token')).toHaveCount(0)
  await page.getByRole('button', { name: 'Revoke Local script' }).click()
  await expect(page.getByText('You have no API tokens.')).toBeVisible()
})

test('token creation failure is visible without losing the name', async ({
  page,
}) => {
  await mockBackend(page)
  await page.route('**/api/proxy/users/me/api-tokens', (route) =>
    route.request().method() === 'POST'
      ? route.fulfill({ status: 503, json: { detail: 'Unavailable' } })
      : route.fulfill({ json: [] })
  )
  await page.goto('/profile/api-tokens')
  await page.getByLabel('Token name').fill('Local script')
  await page.getByRole('button', { name: 'Create token', exact: true }).click()
  await expect(
    page.getByText('Could not manage API tokens. Please try again.')
  ).toBeVisible()
  await expect(page.getByLabel('Token name')).toHaveValue('Local script')
})
