import { mockBackend } from '@/tests/e2e-mocked/utilities/mock-backend'
import { routeDeleteTranscription } from '@/tests/e2e-mocked/utilities/routes/transcription'
import { transcriptions } from '@/tests/e2e-mocked/mocked-responses/transcriptions'
import { meeting1 } from '@/tests/e2e-mocked/mocked-responses/mock-meeting-1'
import { json } from '@/tests/e2e-mocked/utilities/routes/general'
import { test, expect } from '@playwright/test'

test('deleting a meeting removes it from the transcriptions list', async ({
  page,
}) => {
  await mockBackend(page)
  await routeDeleteTranscription(page, { transcriptions })

  await page.goto('/')
  await page.getByRole('link', { name: 'transcriptions' }).click()
  await expect(page).toHaveURL(/\/transcriptions$/)

  const target = transcriptions.items[0]
  const row = page.getByRole('link', { name: target.title! })
  await expect(row).toBeVisible()

  const deleteRequest = page.waitForRequest(
    (req) =>
      req.method() === 'DELETE' &&
      new RegExp(`/transcriptions/${target.id}$`).test(req.url())
  )

  await page.getByRole('button', { name: `Delete ${target.title}` }).click()

  const dialog = page.getByRole('alertdialog')
  await expect(dialog).toBeVisible()
  await expect(
    dialog.getByText('Are you sure you want to delete this transcription?')
  ).toBeVisible()

  await dialog.getByRole('button', { name: 'Delete transcription' }).click()

  await deleteRequest

  await expect(page.getByRole('link', { name: target.title! })).toHaveCount(0)
  await expect(
    page.getByRole('link', { name: transcriptions.items[1].title! })
  ).toBeVisible()
})

test('cancelling the delete dialog keeps the meeting', async ({ page }) => {
  await mockBackend(page)
  let deleteFired = false
  page.on('request', (req) => {
    if (req.method() === 'DELETE' && /\/transcriptions\/[^/]+$/.test(req.url()))
      deleteFired = true
  })
  await routeDeleteTranscription(page, { transcriptions })

  await page.goto('/')
  await page.getByRole('link', { name: 'transcriptions' }).click()
  await expect(page).toHaveURL(/\/transcriptions$/)

  const target = transcriptions.items[0]
  await page.getByRole('button', { name: `Delete ${target.title}` }).click()

  const dialog = page.getByRole('alertdialog')
  await expect(dialog).toBeVisible()
  await dialog.getByRole('button', { name: 'Cancel' }).click()

  await expect(dialog).toBeHidden()
  await expect(page.getByRole('link', { name: target.title! })).toBeVisible()
  expect(deleteFired).toBe(false)
})

test('select all meetings and delete deletes all meetings and renders button which leads you back to recording more meetings', async ({
  page,
}) => {
  await mockBackend(page)
  await routeDeleteTranscription(page, { transcriptions })

  await page.goto('/')
  await page.getByRole('link', { name: 'transcriptions' }).click()
  await expect(page).toHaveURL(/\/transcriptions$/)

  await expect(
    page.getByRole('link', { name: transcriptions.items[0].title! })
  ).toBeVisible()

  const count = transcriptions.items.length
  const deletes: string[] = []
  page.on('request', (req) => {
    if (req.method() === 'DELETE' && /\/transcriptions\/[^/]+$/.test(req.url()))
      deletes.push(req.url())
  })
  await page.getByRole('checkbox', { name: 'Select all' }).check()
  await expect(page.getByRole('checkbox', { name: 'Select all' })).toBeChecked()

  await page.getByRole('button', { name: `Delete ${count} selected` }).click()

  const dialog = page.getByRole('alertdialog')
  await dialog.getByRole('button', { name: `Delete ${count} selected` }).click()
  await expect.poll(() => deletes.length).toBe(count)

  for (const item of transcriptions.items) {
    await expect(page.getByRole('link', { name: item.title! })).toHaveCount(0)
  }
  await page.getByRole('link', { name: 'Start a new recording' }).click()
  await expect(page).toHaveURL('/')
})

test('a deleted meeting does not linger in cache on browser-back', async ({
  page,
}) => {
  await mockBackend(page)

  // Serve the meeting until it's deleted, then 404 (as the backend would). The
  // detail GET is stateful and registered after mockBackend so it wins.
  let deleted = false
  await page.route(`**/api/proxy/transcriptions/${meeting1.id}`, (route) => {
    const method = route.request().method()
    if (method === 'DELETE') {
      deleted = true
      return route.fulfill(json(200, {}))
    }
    if (method !== 'GET') return route.fallback()
    return deleted
      ? route.fulfill(json(404, { detail: 'Not found' }))
      : route.fulfill(json(200, meeting1))
  })

  // Visit the status page: this populates the transcription detail cache.
  await page.goto(`/new/status/${meeting1.id}`)
  await expect(
    page.getByRole('heading', { name: 'Record a meeting', level: 1 })
  ).toBeVisible()

  // Delete it from here (the status page hosts a delete button); the dialog
  // sends us to the home page.
  await page.getByRole('button', { name: 'Delete', exact: false }).click()
  const dialog = page.getByRole('alertdialog')
  await expect(dialog).toBeVisible()
  await dialog.getByRole('button', { name: 'Delete transcription' }).click()
  await expect(page).toHaveURL('/')

  // Browser-back to the (now-deleted) meeting. Without removeQueries, the stale
  // cached detail would still be fresh under the 60s staleTime and render a
  // ghost; with it, the cache is dropped, the page refetches and 404s.
  await page.goto(`/transcriptions/${meeting1.id}`)
  await expect(page.getByText('404 - Transcription not found')).toBeVisible()
  await expect(
    page.getByRole('heading', { name: meeting1.title!, level: 1 })
  ).toHaveCount(0)
})
