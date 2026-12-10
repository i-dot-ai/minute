import { mockBackend } from '@/tests/e2e-mocked/utilities/mock-backend'
import { test, expect, type Page } from '@playwright/test'

const setRetention = async (page: Page, option: string) => {
  await mockBackend(page, { orgPersona: 'admin' })

  await page.goto('/organisation')
  await page.getByRole('button', { name: 'Edit organisation settings' }).click()

  await page.getByRole('radio', { name: option }).check()
  await page.getByRole('button', { name: 'Save' }).click()
}

test('a 7 day retention is shown in the table after saving', async ({
  page,
}) => {
  await setRetention(page, '7 days')
  const retentionRow = page
    .getByRole('table', { name: 'Your organisation' })
    .getByRole('row', { name: /Data retention policy/ })

  await expect(retentionRow).toContainText('7')
})

test('choosing not to limit retention clears it', async ({ page }) => {
  await setRetention(page, 'No organisation limit')
  const retentionRow = page
    .getByRole('table', { name: 'Your organisation' })
    .getByRole('row', { name: /Data retention policy/ })

  await expect(retentionRow).toContainText(
    'Members can set their own data retention limits'
  )
})

test('a 30 day retention is shown after saving', async ({ page }) => {
  await setRetention(page, '30 days')
  const retentionRow = page
    .getByRole('table', { name: 'Your organisation' })
    .getByRole('row', { name: /Data retention policy/ })

  await expect(retentionRow).toContainText('30')
})
