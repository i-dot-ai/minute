import { mockBackend } from '@/tests/e2e-mocked/utilities/mock-backend'
import { test, expect, type Page } from '@playwright/test'

const editOrgSettings = async (page: Page) => {
  await mockBackend(page, { orgPersona: 'admin' })

  await page.goto('/organisation')
  await expect(
    page.getByRole('heading', { name: 'Your organisation' })
  ).toBeVisible()

  await page.getByRole('button', { name: 'Edit organisation settings' }).click()

  const nameInput = page.getByLabel('Name')
  await expect(nameInput).toHaveValue('Test Organisation')
  await nameInput.fill('Renamed Org')
}

test('saving updates the org name shown in the table', async ({ page }) => {
  await editOrgSettings(page)

  await page.getByRole('button', { name: 'Save' }).click()

  const orgSettingsTable = page.getByRole('table', {
    name: 'Your organisation',
  })

  await expect(orgSettingsTable).toContainText('Renamed Org')
  await expect(orgSettingsTable).not.toContainText('Test Organisation')

  // The name survives a reload, so the mock's stored org really changed.
  await page.reload()
  await expect(orgSettingsTable).toContainText('Renamed Org')
})

test('discarding does not change the org name', async ({ page }) => {
  await editOrgSettings(page)

  await page.getByRole('button', { name: 'Discard' }).click()
  const orgSettingsTable = page.getByRole('table', {
    name: 'Your organisation',
  })

  await expect(orgSettingsTable).toContainText('Test Organisation')
  await expect(orgSettingsTable).not.toContainText('Renamed Org')
})

test('saving without a name is blocked with an error', async ({ page }) => {
  await editOrgSettings(page)

  await page.getByLabel('Name').fill('')
  await page.getByRole('button', { name: 'Save' }).click()

  await expect(page.locator('.govuk-error-message')).toContainText(
    'Enter a name'
  )
  // Edit mode stays open; the discardable value is still editable.
  await expect(page.getByLabel('Name')).toBeVisible()
})
