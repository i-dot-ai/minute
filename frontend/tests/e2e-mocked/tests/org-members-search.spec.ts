import { mockBackend } from '@/tests/e2e-mocked/utilities/mock-backend'
import { test, expect, type Page } from '@playwright/test'

const openMembers = async (page: Page) => {
  await mockBackend(page, { orgPersona: 'admin' })

  await page.goto('/organisation')
  await expect(page.getByRole('heading', { name: 'Members' })).toBeVisible()
}

test('searching filters members as you type', async ({ page }) => {
  await openMembers(page)
  const searchBox = page.getByRole('searchbox', {
    name: 'Search members by email',
  })

  await searchBox.click()
  await searchBox.pressSequentially('member-2')

  await expect(page).toHaveURL(/\/organisation\?search=member-2/)
  const membersTable = page.getByRole('table', { name: 'organisation-members' })

  await expect(membersTable).toContainText('member-20@domain.gov.uk')
  await expect(membersTable).toContainText('member-24@domain.gov.uk')
  await expect(membersTable).not.toContainText('member-01@domain.gov.uk')
  await expect(membersTable).not.toContainText('name.surname@domain.gov.uk')
  await expect(page.getByText('Showing 1 to 5 of 5')).toBeVisible()
})

test('the search box keeps focus while the results refresh', async ({
  page,
}) => {
  await openMembers(page)
  const searchBox = page.getByRole('searchbox', {
    name: 'Search members by email',
  })

  await searchBox.click()
  await searchBox.pressSequentially('member-2')

  await expect(page).toHaveURL(/\/organisation\?search=member-2/)
  // The commit re-renders the table; the input must not be torn down.
  await expect(searchBox).toBeFocused()
})

test('the matched part of the email is highlighted', async ({ page }) => {
  await openMembers(page)
  const searchBox = page.getByRole('searchbox', {
    name: 'Search members by email',
  })

  await searchBox.click()
  await searchBox.pressSequentially('member-2')
  const membersTable = page.getByRole('table', { name: 'organisation-members' })

  await expect(membersTable.locator('strong').first()).toHaveText('member-2')
})

test('a search with no matches shows an empty message', async ({ page }) => {
  await openMembers(page)
  const searchBox = page.getByRole('searchbox', {
    name: 'Search members by email',
  })

  await searchBox.click()
  await searchBox.pressSequentially('no-such-person')

  await expect(
    page.getByText('No members found for no-such-person')
  ).toBeVisible()
  const membersTable = page.getByRole('table', { name: 'organisation-members' })

  await expect(membersTable).toHaveCount(0)
})

test('clearing the search restores the full list', async ({ page }) => {
  await openMembers(page)
  const searchBox = page.getByRole('searchbox', {
    name: 'Search members by email',
  })

  await searchBox.click()
  await searchBox.fill('member-2')
  await expect(page).toHaveURL(/\/organisation\?search=member-2/)

  await searchBox.fill('')
  await expect(page).toHaveURL(/\/organisation$/)
  const membersTable = page.getByRole('table', { name: 'organisation-members' })

  await expect(membersTable).toContainText('member-01@domain.gov.uk')
  await expect(page.getByText('Showing 1 to 20 of 25')).toBeVisible()
})
