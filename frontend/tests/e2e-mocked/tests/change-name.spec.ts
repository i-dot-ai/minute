import { mockBackend } from '@/tests/e2e-mocked/utilities/mock-backend'
import { test, expect, type Page } from '@playwright/test'

const editName = async (page: Page) => {
  await mockBackend(page)

  await page.goto('/')
  await page
    .getByRole('button', { name: 'Name Surname open for profile links' })
    .click()
  await page.getByRole('link', { name: 'Your account' }).click()

  await expect(page).toHaveURL('/profile')
  await expect(page.getByRole('cell', { name: 'Name Surname' })).toBeVisible()

  await page.getByRole('button', { name: 'Edit profile' }).click()

  const nameInput = page.getByLabel('Name')
  await expect(nameInput).toHaveValue('Name Surname')

  await nameInput.fill('New Name')
}

test('changing the display name updates the profile', async ({ page }) => {
  await editName(page)

  await page.getByRole('button', { name: 'Save' }).click()

  await expect(page.getByRole('cell', { name: 'New Name' })).toBeVisible()

  await page
    .getByRole('button', { name: 'New Name open for profile links' })
    .click()
  await expect(page.getByRole('heading', { name: 'New Name' })).toBeVisible()
})

test('Discarding the changes does NOT update the profile', async ({ page }) => {
  await editName(page)

  await page.getByRole('button', { name: 'Discard' }).click()

  await expect(page.getByRole('cell', { name: 'New Name' })).not.toBeVisible()
  await expect(page.getByRole('cell', { name: 'Name Surname' })).toBeVisible()

  await page
    .getByRole('button', { name: 'Name Surname open for profile links' })
    .click()
  await expect(
    page.getByRole('heading', { name: 'Name Surname' })
  ).toBeVisible()
})
