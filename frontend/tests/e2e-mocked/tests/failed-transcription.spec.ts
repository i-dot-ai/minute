import { mockBackend } from '@/tests/e2e-mocked/utilities/mock-backend'
import { routeFailedTranscription } from '@/tests/e2e-mocked/utilities/routes/transcription'
import { meeting1 } from '@/tests/e2e-mocked/mocked-responses/mock-meeting-1'
import { meeting1Recordings } from '@/tests/e2e-mocked/mocked-responses/mock-meeting-1.recordings'
import { test, expect } from '@playwright/test'

test('a failed transcription shows the internal error message and retry', async ({
  page,
}) => {
  await mockBackend(page)
  await routeFailedTranscription(page, {
    transcription: meeting1,
    error: 'Something exploded',
    recordings: meeting1Recordings,
  })

  await page.goto(`/transcriptions/${meeting1.id}`)

  await expect(
    page.getByRole('heading', { name: meeting1.title!, level: 1 })
  ).toBeVisible()
  await expect(
    page.getByText('There was an internal server error.')
  ).toBeVisible()
  await expect(page.getByRole('button', { name: 'Try again' })).toBeVisible()
})

for (const path of ['transcriptions', 'new/status']) {
  test(`a completed no-speech recording shows the "No speech detected" message on ${path}`, async ({
    page,
  }) => {
    await mockBackend(page)
    await routeFailedTranscription(page, {
      transcription: meeting1,
      error: '',
      recordings: meeting1Recordings,
    })

    await page.route(`**/api/proxy/transcriptions/${meeting1.id}`, (route) =>
      route.fulfill({
        status: 200,
        json: {
          ...meeting1,
          status: 'completed',
          dialogue_entries: [],
          no_speech_detected: true,
          error: null,
        },
      })
    )
    await page.goto(`/${path}/${meeting1.id}`)

    await expect(
      page.getByText(
        'No speech detected. Please check that the recording is not silent and contains speech.'
      )
    ).toBeVisible()
    await expect(page.getByRole('button', { name: 'Try again' })).toHaveCount(0)
    await expect(
      page.getByText('There was an internal server error.')
    ).toHaveCount(0)
    await expect(
      page.getByRole('heading', { name: 'Generating summary' })
    ).toHaveCount(0)
  })
}

test('a legacy failed transcription with no recording shows the empty meeting page', async ({
  page,
}) => {
  await mockBackend(page)
  await routeFailedTranscription(page, {
    transcription: meeting1,
    error: 'Something exploded',
    recordings: [],
  })

  await page.goto(`/transcriptions/${meeting1.id}`)

  await expect(
    page.getByRole('heading', { name: 'Empty meeting' })
  ).toBeVisible()
  await expect(page.getByRole('button', { name: 'Try again' })).toHaveCount(0)
})

test('retrying a failed transcription reuses the same job and goes to status', async ({
  page,
}) => {
  await mockBackend(page)
  await routeFailedTranscription(page, {
    transcription: meeting1,
    error: 'Something exploded',
    recordings: meeting1Recordings,
  })

  // Retry reuses the same id, so the status page revisits this transcription
  // whose detail is cached as 'failed' (fresh under the 60s staleTime). Model
  // the backend restarting the job: serve 'failed' until the retry POST lands,
  // then 'in_progress'. Registered after routeFailedTranscription so these win.
  let retried = false
  await page.route(
    `**/api/proxy/transcriptions/${meeting1.id}/retry`,
    (route) => {
      if (route.request().method() !== 'POST') return route.fallback()
      retried = true
      return route.fulfill({ status: 201, json: { id: meeting1.id } })
    }
  )
  await page.route(`**/api/proxy/transcriptions/${meeting1.id}`, (route) => {
    if (route.request().method() !== 'GET') return route.fallback()
    return route.fulfill({
      status: 200,
      json: {
        ...meeting1,
        status: retried ? 'in_progress' : 'failed',
        dialogue_entries: null,
        error: retried ? null : 'Something exploded',
      },
    })
  })

  await page.goto(`/transcriptions/${meeting1.id}`)

  const retryRequest = page.waitForRequest(
    (req) =>
      req.method() === 'POST' &&
      new RegExp(`/transcriptions/${meeting1.id}/retry$`).test(req.url())
  )

  await page.getByRole('button', { name: 'Try again' }).click()

  const dialog = page.getByRole('dialog')
  await expect(
    dialog.getByRole('heading', { name: 'Generate summary' })
  ).toBeVisible()
  await dialog.getByRole('button', { name: 'Generate summary' }).click()

  await retryRequest
  await expect(page).toHaveURL(new RegExp(`/new/status/${meeting1.id}$`))

  // The status page must refetch (because the retry invalidated this
  // transcription's cached 'failed' detail) and show processing - rather than
  // serving the stale cached 'failed' and never polling.
  await expect(
    page.getByRole('heading', { name: 'Transcribing' })
  ).toBeVisible()
  await expect(page.getByText('Failed to process')).toHaveCount(0)
})

for (const [status, detail] of [
  [
    409,
    'The previous transcription is still finishing; please try again shortly',
  ],
  [503, 'Could not check transcription workflow; please try again'],
  [503, undefined],
] as const) {
  test(`a rejected retry shows an error and can be retried (${status}, ${detail ?? 'fallback'})`, async ({
    page,
  }) => {
    await mockBackend(page)
    await routeFailedTranscription(page, {
      transcription: meeting1,
      error: 'Something exploded',
      recordings: meeting1Recordings,
    })
    const retryUrl = `**/api/proxy/transcriptions/${meeting1.id}/retry`
    await page.route(retryUrl, (route) =>
      route.fulfill({ status, json: { detail } })
    )
    await page.goto(`/transcriptions/${meeting1.id}`)
    await page.getByRole('button', { name: 'Try again' }).click()
    const dialog = page.getByRole('dialog')
    await dialog.getByRole('button', { name: 'Generate summary' }).click()
    await expect(dialog.getByRole('alert')).toHaveText(
      detail ?? 'Could not restart the transcription. Please try again.'
    )
    await expect(page).toHaveURL(new RegExp(`/transcriptions/${meeting1.id}$`))
    await expect(
      dialog.getByRole('button', { name: 'Generate summary' })
    ).toBeEnabled()
    await dialog.getByRole('button', { name: 'Cancel' }).click()
    await page.getByRole('button', { name: 'Try again' }).click()
    await expect(dialog.getByRole('alert')).toHaveCount(0)
    await page.unroute(retryUrl)
    await page.route(retryUrl, (route) =>
      route.fulfill({ status: 201, json: { id: meeting1.id } })
    )
    await dialog.getByRole('button', { name: 'Generate summary' }).click()
    await expect(page).toHaveURL(new RegExp(`/new/status/${meeting1.id}$`))
  })
}

test('a silent meeting cannot be viewed as a transcript or summary', async ({
  page,
}) => {
  await mockBackend(page)
  await routeFailedTranscription(page, {
    transcription: meeting1,
    error: '',
    recordings: meeting1Recordings,
  })
  await page.route(`**/api/proxy/transcriptions/${meeting1.id}`, (route) =>
    route.fulfill({
      status: 200,
      json: {
        ...meeting1,
        status: 'completed',
        dialogue_entries: [],
        no_speech_detected: true,
        error: null,
      },
    })
  )

  await page.goto(`/transcriptions/${meeting1.id}`)
  await expect(
    page.getByRole('link', { name: 'Transcript', exact: true })
  ).not.toBeAttached()
  await expect(
    page.getByRole('button', { name: 'Summaries' })
  ).not.toBeAttached()

  await page.goto(`/transcriptions/${meeting1.id}/transcript`)
  await expect(page).toHaveURL(new RegExp(`/transcriptions/${meeting1.id}$`))
})

test('a failed meeting cannot be viewed as a transcript or summary', async ({
  page,
}) => {
  await mockBackend(page)
  await routeFailedTranscription(page, {
    transcription: meeting1,
    error: 'Something exploded',
    recordings: meeting1Recordings,
  })

  await page.goto(`/transcriptions/${meeting1.id}`)
  await expect(
    page.getByRole('link', { name: 'Transcript', exact: true })
  ).not.toBeAttached()
  await expect(
    page.getByRole('button', { name: 'Summaries' })
  ).not.toBeAttached()

  await page.goto(`/transcriptions/${meeting1.id}/transcript`)
  await expect(page).toHaveURL(new RegExp(`/transcriptions/${meeting1.id}$`))
})
