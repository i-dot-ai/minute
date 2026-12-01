import { mockBackend } from '@/tests/e2e-mocked/utilities/mock-backend'
import type { OrgPersona } from '@/tests/e2e-mocked/utilities/routes/organisations'
import { test, expect, type Page } from '@playwright/test'

const setup = (page: Page, persona: OrgPersona): Promise<void> =>
  mockBackend(page, 'meeting-1', undefined, persona)

const openProfile = async (page: Page) => {
  await page.goto('/')
  await page
    .getByRole('button', { name: 'Name Surname open for profile links' })
    .click()
  await page.getByRole('link', { name: 'Your account' }).click()
  await expect(page).toHaveURL('/profile')
}

test('someone with no organisation sees no organisation information', async ({
  page,
}) => {
  await setup(page, 'none')

  await openProfile(page)
  const accountTable = page.getByRole('table')
  await expect(accountTable).toBeVisible()
  await expect(accountTable).not.toContainText('Test Organisation')
  await expect(accountTable).not.toContainText('Organisation')

  await page
    .getByRole('button', { name: 'Name Surname open for profile links' })
    .click()
  await expect(
    page.getByRole('link', { name: 'Your organisation' })
  ).toHaveCount(0)

  await page.goto('/organisation')
  await expect(page.getByText('This page could not be found.')).toBeVisible()
})

test('a plain member sees the org on their profile but has no org link and gets a 404 on the org page', async ({
  page,
}) => {
  await setup(page, 'member')

  await openProfile(page)
  const accountTable = page.getByRole('table')
  await expect(accountTable).toContainText('Test Organisation')

  await page
    .getByRole('button', { name: 'Name Surname open for profile links' })
    .click()
  await expect(
    page.getByRole('link', { name: 'Your organisation' })
  ).toHaveCount(0)

  await page.goto('/organisation')
  await expect(page.getByText('This page could not be found.')).toBeVisible()
})

test('an admin sees the org on their profile, has an org link in the popover, and can open the org page', async ({
  page,
}) => {
  await setup(page, 'admin')

  await openProfile(page)
  const accountTable = page.getByRole('table')
  await expect(accountTable).toContainText('Test Organisation')
  // The profile page itself links to the org settings for admins.
  await expect(
    page.getByRole('link', { name: 'your organisation settings' })
  ).toBeVisible()

  await page
    .getByRole('button', { name: 'Name Surname open for profile links' })
    .click()
  await page
    .getByRole('link', { name: 'Your organisation', exact: true })
    .click()

  await expect(page).toHaveURL('/organisation')
  await expect(
    page.getByRole('heading', { name: 'Your organisation' })
  ).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Members' })).toBeVisible()
})
