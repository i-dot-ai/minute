import { mockBackend } from '@/tests/e2e-mocked/utilities/mock-backend'
import { test, expect, type Page } from '@playwright/test'

const openMembers = async (page: Page) => {
  await mockBackend(page, { orgPersona: 'admin' })

  await page.goto('/organisation')
  await expect(page.getByRole('heading', { name: 'Members' })).toBeVisible()
}

const filterBy = (page: Page) => page.getByLabel('Filter by')

test('all members are listed by default', async ({ page }) => {
  await openMembers(page)
  const membersTable = page.getByRole('table', { name: 'organisation-members' })

  await expect(membersTable).toContainText('member-01@domain.gov.uk')
  await expect(membersTable).toContainText('member-10@domain.gov.uk')
  await expect(page.getByText('Showing 1 to 20 of 25')).toBeVisible()
  await expect(page).toHaveURL(/\/organisation$/)
})

test('filtering by admins shows only members with admin permissions', async ({
  page,
}) => {
  await openMembers(page)
  await filterBy(page).selectOption({ label: 'Admins' })
  const membersTable = page.getByRole('table', { name: 'organisation-members' })

  await expect(page).toHaveURL(/\/organisation\?filterBy=admins/)
  await expect(membersTable).toContainText('member-10@domain.gov.uk')
  await expect(membersTable).toContainText('member-20@domain.gov.uk')
  await expect(membersTable).toContainText('name.surname@domain.gov.uk')
  await expect(membersTable).not.toContainText('member-01@domain.gov.uk')
  await expect(page.getByText('Showing 1 to 3 of 3')).toBeVisible()
})

test('switching back to all clears the filter', async ({ page }) => {
  await openMembers(page)
  await filterBy(page).selectOption({ label: 'Admins' })
  await expect(page).toHaveURL(/\/organisation\?filterBy=admins/)

  await filterBy(page).selectOption({ label: 'All' })
  const membersTable = page.getByRole('table', { name: 'organisation-members' })

  await expect(page).toHaveURL(/\/organisation$/)
  await expect(membersTable).toContainText('member-01@domain.gov.uk')
  await expect(page.getByText('Showing 1 to 20 of 25')).toBeVisible()
})
