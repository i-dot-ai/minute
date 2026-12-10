import { mockBackend } from '@/tests/e2e-mocked/utilities/mock-backend'
import { test, expect, type Page } from '@playwright/test'

const openAddMemberDialog = async (page: Page) => {
  await mockBackend(page, { orgPersona: 'admin' })

  await page.goto('/organisation')
  await expect(page.getByRole('heading', { name: 'Members' })).toBeVisible()
  await page.getByRole('button', { name: 'Add member' }).click()

  const dialog = page.getByRole('alertdialog')
  await expect(
    dialog.getByRole('heading', { name: 'Add member' })
  ).toBeVisible()
  return dialog
}

test('adding a member by email adds them to the list', async ({ page }) => {
  const dialog = await openAddMemberDialog(page)

  await dialog.getByLabel('Email address').fill('a.new.member@domain.gov.uk')
  await dialog.getByRole('button', { name: 'Add member' }).click()

  // "a.new.member" sorts first, so the new row is on the first page.
  await expect(dialog).toBeHidden()
  await expect(
    page.getByText('a.new.member@domain.gov.uk added to this organisation')
  ).toBeVisible()
  await expect(
    page.getByRole('table', { name: 'organisation-members' })
  ).toContainText('a.new.member@domain.gov.uk')
  await expect(page.getByText('Showing 1 to 20 of 26')).toBeVisible()
})

test('an email without an account shows an inline error and keeps the dialog open', async ({
  page,
}) => {
  const dialog = await openAddMemberDialog(page)

  await dialog.getByLabel('Email address').fill('unknown.user@domain.gov.uk')
  await dialog.getByRole('button', { name: 'Add member' }).click()

  await expect(dialog.locator('.govuk-error-message')).toContainText(
    'No account exists for that email address'
  )
  await expect(dialog).toBeVisible()
  await expect(dialog.getByLabel('Email address')).toHaveValue(
    'unknown.user@domain.gov.uk'
  )
})

test('a badly formatted email is rejected with an error', async ({ page }) => {
  const dialog = await openAddMemberDialog(page)

  await dialog.getByLabel('Email address').fill('no-at-sign')
  await dialog.getByRole('button', { name: 'Add member' }).click()

  await expect(dialog.locator('.govuk-error-message')).toContainText(
    'correct format'
  )
})

test('an empty email is blocked with an error', async ({ page }) => {
  const dialog = await openAddMemberDialog(page)

  await dialog.getByRole('button', { name: 'Add member' }).click()

  await expect(dialog.locator('.govuk-error-message')).toContainText(
    'Enter an email address'
  )
})
