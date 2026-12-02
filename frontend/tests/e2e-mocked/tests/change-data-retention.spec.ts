import { usersMe } from '@/tests/e2e-mocked/mocked-responses/users.me'
import { mockBackend } from '@/tests/e2e-mocked/utilities/mock-backend'
import { json } from '@/tests/e2e-mocked/utilities/routes/general'
import { ORG_ID } from '@/tests/e2e-mocked/utilities/routes/organisations'
import { test, expect, type Page } from '@playwright/test'

test('changing the data retention period updates the transcriptions page', async ({
  page,
}) => {
  await mockBackend(page)

  await page.goto('/')
  await page.getByRole('link', { name: 'transcriptions' }).click()
  await expect(page).toHaveURL(/\/transcriptions$/)

  await expect(
    page.getByText('Transcriptions will be kept indefinitely')
  ).toBeVisible()

  await page.getByRole('link', { name: 'your account settings' }).click()

  await expect(page).toHaveURL('/profile')
  await expect(
    page.getByRole('cell', { name: 'Transcriptions will be kept indefinitely' })
  ).toBeVisible()
  await page.getByRole('button', { name: 'Edit profile' }).click()

  await page.getByRole('radio', { name: '7 days' }).check()
  await page.getByRole('button', { name: 'Save' }).click()

  await expect(
    page.getByRole('cell', {
      name: 'Transcriptions will be deleted after 7 days',
    })
  ).toBeVisible()
  await page.getByRole('link', { name: 'transcriptions' }).click()
  await expect(
    page.getByText('Transcriptions will be deleted after 7 days')
  ).toBeVisible()
})

const mockRetention = async (
  page: Page,
  userDays: number | null,
  orgDays: number
) => {
  await mockBackend(page, { orgPersona: 'member' })
  await page.route('**/api/proxy/users/me', (route) =>
    route.fulfill(json(200, { ...usersMe, data_retention_days: userDays }))
  )
  await page.route('**/api/proxy/users/me/organisations', (route) =>
    route.fulfill(
      json(200, {
        orgs: [
          {
            id: ORG_ID,
            name: 'Test Organisation',
            is_active: true,
            data_retention_days: orgDays,
            roles: ['member'],
            my_permissions: ['file.create'],
          },
        ],
      })
    )
  )
}

test('a user with a lower data retention than the organisation sees their personal data retention period on the profile page', async ({
  page,
}) => {
  await mockRetention(page, 7, 30)

  await page.goto('/profile')

  await expect(
    page.getByRole('cell', {
      name: 'Transcriptions will be deleted after 7 days',
    })
  ).toBeVisible()
})

test('a user with a higher data retention than the organisation sees the organisation data retention on the profile page', async ({
  page,
}) => {
  await mockRetention(page, 90, 30)

  await page.goto('/profile')

  await expect(
    page.getByRole('cell', {
      name: 'Transcriptions will be deleted after 30 days',
    })
  ).toBeVisible()
})

test('a user can only change their data retention up to the organisation data retention', async ({
  page,
}) => {
  await mockRetention(page, null, 30)

  await page.goto('/profile')
  await page.getByRole('button', { name: 'Edit profile' }).click()

  await expect(page.getByRole('radio', { name: '1 day' })).toBeVisible()
  await expect(page.getByRole('radio', { name: '7 days' })).toBeVisible()
  await expect(page.getByRole('radio', { name: '30 days' })).toBeVisible()
  await expect(page.getByRole('radio', { name: '90 days' })).toHaveCount(0)
  await expect(
    page.getByRole('radio', { name: 'Keep indefinitely' })
  ).toHaveCount(0)
})

for (const [email, fixed] of [
  ['Jane@BUSINESSANDTRADE.GOV.UK', true],
  ['jane@sub.businessandtrade.gov.uk', false],
]) {
  test(`fixed retention applies only to the exact DBT domain: ${email}`, async ({
    page,
  }) => {
    await mockBackend(page)
    await page.route('**/api/proxy/users/me', (route) =>
      route.fulfill(json(200, { ...usersMe, email, data_retention_days: 30 }))
    )

    await page.goto('/profile')

    await expect(
      page.getByRole('cell', {
        name: 'Transcriptions will be deleted after 30 days',
      })
    ).toBeVisible()
    await page.getByRole('button', { name: 'Edit profile' }).click()

    await expect(
      page.getByText(
        'This has been set by your department and cannot be changed'
      )
    ).toHaveCount(fixed ? 1 : 0)
  })
}
