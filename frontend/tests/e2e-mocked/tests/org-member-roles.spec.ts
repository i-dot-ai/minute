import { mockBackend } from '@/tests/e2e-mocked/utilities/mock-backend'
import { test, expect, type Page } from '@playwright/test'

const openMembers = async (page: Page) => {
  await mockBackend(page, { orgPersona: 'admin' })

  await page.goto('/organisation')
  await expect(page.getByRole('heading', { name: 'Members' })).toBeVisible()
}

test('making a member an admin', async ({ page }) => {
  await openMembers(page)
  const membersTable = page.getByRole('table', {
    name: 'organisation-members',
  })

  await page
    .getByRole('button', { name: 'Change role for member-03@domain.gov.uk' })
    .click()
  const dialog = page.getByRole('alertdialog')
  await expect(
    dialog.getByRole('heading', { name: 'Make admin' })
  ).toBeVisible()

  await dialog.getByRole('button', { name: 'Make admin' }).click()

  await expect(dialog).toBeHidden()
  await expect(
    page.getByText('member-03@domain.gov.uk is now an admin')
  ).toBeVisible()
  await expect(
    membersTable.getByRole('row', { name: /member-03@domain\.gov\.uk/ })
  ).toContainText('Admin')
})

test('removing admin from an admin', async ({ page }) => {
  await openMembers(page)
  const membersTable = page.getByRole('table', {
    name: 'organisation-members',
  })

  await page
    .getByRole('button', { name: 'Change role for member-10@domain.gov.uk' })
    .click()
  const dialog = page.getByRole('alertdialog')
  await expect(
    dialog.getByRole('heading', { name: 'Remove admin' })
  ).toBeVisible()

  await dialog.getByRole('button', { name: 'Remove admin' }).click()

  await expect(dialog).toBeHidden()
  await expect(
    page.getByText('member-10@domain.gov.uk is no longer an admin')
  ).toBeVisible()
  await expect(
    membersTable.getByRole('row', { name: /member-10@domain\.gov\.uk/ })
  ).not.toContainText('Admin')
})

test('removing the last admin is blocked with an inline error', async ({
  page,
}) => {
  await openMembers(page)

  // Leave the caller as the only admin, then try to demote them.
  await page.getByLabel('Filter by').selectOption({ label: 'Admins' })
  await page
    .getByRole('button', { name: 'Change role for member-10@domain.gov.uk' })
    .click()
  await page
    .getByRole('alertdialog')
    .getByRole('button', { name: 'Remove admin' })
    .click()
  await expect(page.getByRole('alertdialog')).toBeHidden()

  await page
    .getByRole('button', { name: 'Change role for member-20@domain.gov.uk' })
    .click()
  await page
    .getByRole('alertdialog')
    .getByRole('button', { name: 'Remove admin' })
    .click()
  await expect(page.getByRole('alertdialog')).toBeHidden()

  await page
    .getByRole('button', { name: 'Change role for name.surname@domain.gov.uk' })
    .click()
  const dialog = page.getByRole('alertdialog')
  await dialog.getByRole('button', { name: 'Remove admin' }).click()

  await expect(dialog.locator('.govuk-error-message')).toContainText(
    'Cannot remove the last permissions admin'
  )
  await expect(dialog).toBeVisible()
})
