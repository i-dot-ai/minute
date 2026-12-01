import { mockBackend } from '@/tests/e2e-mocked/utilities/mock-backend'
import { test, expect, type Page } from '@playwright/test'

const openMembers = async (page: Page) => {
  await mockBackend(page, { orgPersona: 'admin' })

  await page.goto('/organisation')
  await expect(page.getByRole('heading', { name: 'Members' })).toBeVisible()
}

test('removing a single member after confirmation', async ({ page }) => {
  await openMembers(page)
  const membersTable = page.getByRole('table', {
    name: 'organisation-members',
  })

  await page
    .getByRole('button', { name: 'Remove member-05@domain.gov.uk' })
    .click()
  const dialog = page.getByRole('alertdialog')
  await expect(
    dialog.getByRole('heading', { name: 'Remove member' })
  ).toBeVisible()
  await expect(
    dialog.getByText('Are you sure you want to remove', { exact: false })
  ).toContainText('member-05@domain.gov.uk')

  await dialog.getByRole('button', { name: 'Remove', exact: true }).click()

  await expect(dialog).toBeHidden()
  await expect(page.getByText('Member removed', { exact: true })).toBeVisible()
  await expect(membersTable).not.toContainText('member-05@domain.gov.uk')
})

test('cancelling the remove dialog keeps the member', async ({ page }) => {
  await openMembers(page)
  const membersTable = page.getByRole('table', {
    name: 'organisation-members',
  })

  await page
    .getByRole('button', { name: 'Remove member-05@domain.gov.uk' })
    .click()
  await page
    .getByRole('alertdialog')
    .getByRole('button', { name: 'Cancel' })
    .click()

  await expect(page.getByRole('alertdialog')).toBeHidden()
  await expect(membersTable).toContainText('member-05@domain.gov.uk')
})

test('removing selected members in bulk', async ({ page }) => {
  await openMembers(page)
  const membersTable = page.getByRole('table', {
    name: 'organisation-members',
  })

  await page
    .getByRole('checkbox', { name: 'Select member-01@domain.gov.uk' })
    .check()
  await page
    .getByRole('checkbox', { name: 'Select member-02@domain.gov.uk' })
    .check()
  await page.getByRole('button', { name: 'Remove 2 selected' }).click()

  const dialog = page.getByRole('alertdialog')
  await expect(
    dialog.getByRole('heading', { name: 'Remove 2 members' })
  ).toBeVisible()
  await dialog.getByRole('button', { name: 'Remove', exact: true }).click()

  await expect(membersTable).not.toContainText('member-01@domain.gov.uk')
  await expect(membersTable).not.toContainText('member-02@domain.gov.uk')
  await expect(page.getByText('Showing 1 to 20 of 23')).toBeVisible()
  await expect(
    page.getByRole('button', { name: 'Remove 2 selected' })
  ).toHaveCount(0)
})
