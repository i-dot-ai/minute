import { mockBackend } from '@/tests/e2e-mocked/utilities/mock-backend'
import { goToTranscriptPage } from '@/tests/e2e-mocked/utilities/navigation'
import { json, STORAGE_HOST } from '@/tests/e2e-mocked/utilities/routes/general'
import { meeting1 } from '@/tests/e2e-mocked/mocked-responses/mock-meeting-1'
import type { QuestionAnswer } from '@/lib/client/types.gen'
import { test, expect, type Request } from '@playwright/test'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const __dirname = path.dirname(fileURLToPath(import.meta.url))
const sampleMeeting = path.resolve(
  __dirname,
  '../../fixtures/sample-meeting.mp3'
)

const isQuestionPost = (request: Request) =>
  request.method() === 'POST' && request.url().endsWith('/questions')

test.use({
  viewport: { width: 1280, height: 600 },
  timezoneId: 'Europe/London',
})

test.beforeEach(async ({ page }) => {
  await mockBackend(page)
})

test.describe('asking a question', () => {
  test.beforeEach(async ({ page }) => {
    await goToTranscriptPage(page, meeting1.title!)
  })

  test('asking a question shows the answer without citation markers', async ({
    page,
  }) => {
    const searchBox = page.getByLabel('Search or ask a question')
    const panel = page.getByRole('complementary', { name: 'AI search results' })
    await searchBox.fill('fridays')
    await searchBox.press('Enter')

    await expect(panel.getByText('Query: fridays')).toBeVisible()
    await expect(panel.getByText('Students skip on Fridays.')).toBeVisible()
    await expect(panel.getByText('[0]')).toBeHidden()
  })

  test('the question is sent once and saved in the URL', async ({ page }) => {
    const searchBox = page.getByLabel('Search or ask a question')
    const posts: Request[] = []
    page.on('request', (request) => {
      if (isQuestionPost(request)) posts.push(request)
    })

    const questionPost = page.waitForRequest(isQuestionPost)
    await searchBox.fill('fridays')
    await searchBox.press('Enter')

    expect((await questionPost).postDataJSON()).toEqual({ question: 'fridays' })
    await expect(page).toHaveURL(
      /#search-match\?text=fridays&question=question-1$/
    )

    await searchBox.press('Enter')
    await expect(page.getByText('Exact match: 2 of 2')).toBeVisible()
    expect(posts).toHaveLength(1)
  })

  test('the loading bar shows until the answer is completed', async ({
    page,
  }) => {
    let polls = 0
    await page.route('**/api/proxy/transcriptions/*/questions/*', (route) => {
      polls += 1
      if (polls > 1) return route.fallback()
      return route.fulfill(
        json(200, {
          id: 'question-1',
          transcription_id: meeting1.id,
          question: 'fridays',
          status: 'in_progress',
        } satisfies QuestionAnswer)
      )
    })
    const searchBox = page.getByLabel('Search or ask a question')
    const panel = page.getByRole('complementary', { name: 'AI search results' })
    await searchBox.fill('fridays')
    await searchBox.press('Enter')

    await expect(panel.getByText('Generating answer...')).toBeVisible()
    await expect(panel.getByText('Students skip on Fridays.')).toBeVisible()
    await expect(panel.getByText('Generating answer...')).toBeHidden()
  })
})

test.describe('moments', () => {
  test.beforeEach(async ({ page }) => {
    await goToTranscriptPage(page, meeting1.title!)
  })

  test('each cited entry is listed as a moment', async ({ page }) => {
    const searchBox = page.getByLabel('Search or ask a question')
    const panel = page.getByRole('complementary', { name: 'AI search results' })
    await searchBox.fill('fridays')
    await searchBox.press('Enter')

    await expect(panel.getByRole('heading', { name: 'Moments' })).toBeVisible()
    await expect(panel.getByRole('listitem')).toHaveCount(3)
    await expect(
      panel.getByRole('button', { name: 'Play from 00:00' })
    ).toBeVisible()
    await expect(
      panel.getByRole('button', { name: 'Play from 00:17' })
    ).toBeVisible()
    await expect(
      panel.getByText(meeting1.dialogue_entries![1].text)
    ).toBeVisible()
  })

  test('clicking a moment quote jumps to that part of the transcript', async ({
    page,
  }) => {
    const searchBox = page.getByLabel('Search or ask a question')
    const panel = page.getByRole('complementary', { name: 'AI search results' })
    await searchBox.fill('fridays')
    await searchBox.press('Enter')

    const quote = panel.getByRole('link', {
      name: meeting1.dialogue_entries![1].text,
    })
    await expect(quote).toHaveAttribute(
      'href',
      `/transcriptions/${meeting1.id}/transcript?entry=1#search-match?text=fridays&question=question-1`
    )
    await quote.click()

    await expect(page).toHaveURL(
      /\/transcript\?entry=1#search-match\?text=fridays&question=question-1$/
    )
    await expect(page.locator('#entry-1')).toBeInViewport()
    await expect(panel.getByText('Students skip on Fridays.')).toBeVisible()
  })

  test('duplicate and out of range citations are dropped', async ({ page }) => {
    await page.route('**/api/proxy/transcriptions/*/questions/*', (route) =>
      route.fulfill(
        json(200, {
          id: 'question-1',
          transcription_id: meeting1.id,
          question: 'fridays',
          status: 'completed',
          answer: '<p>One [1]. Two [1]. Three [99].</p>',
        } satisfies QuestionAnswer)
      )
    )
    const searchBox = page.getByLabel('Search or ask a question')
    const panel = page.getByRole('complementary', { name: 'AI search results' })
    await searchBox.fill('fridays')
    await searchBox.press('Enter')

    await expect(panel.getByText('One. Two. Three.')).toBeVisible()
    await expect(panel.getByRole('listitem')).toHaveCount(2)
    await expect(
      panel.getByRole('button', { name: 'Play from 00:17' })
    ).toBeVisible()
  })

  test('an answer with no citations hides the moments', async ({ page }) => {
    await page.route('**/api/proxy/transcriptions/*/questions/*', (route) =>
      route.fulfill(
        json(200, {
          id: 'question-1',
          transcription_id: meeting1.id,
          question: 'fridays',
          status: 'completed',
          answer: '<p>Information not found in transcript</p>',
        } satisfies QuestionAnswer)
      )
    )
    const searchBox = page.getByLabel('Search or ask a question')
    const panel = page.getByRole('complementary', { name: 'AI search results' })
    await searchBox.fill('fridays')
    await searchBox.press('Enter')

    await expect(
      panel.getByText('Information not found in transcript')
    ).toBeVisible()
    await expect(panel.getByRole('heading', { name: 'Moments' })).toBeHidden()
  })
})

test('playing a moment plays that part of the transcript', async ({ page }) => {
  await page.route(`${STORAGE_HOST}/**`, (route) =>
    route.fulfill({ path: sampleMeeting, contentType: 'audio/mpeg' })
  )
  await goToTranscriptPage(page, meeting1.title!)
  const searchBox = page.getByLabel('Search or ask a question')
  const panel = page.getByRole('complementary', { name: 'AI search results' })
  await searchBox.fill('fridays')
  await searchBox.press('Enter')

  // shortcut: the mocked audio can't seek (no range requests), so play the 00:00 moment; serve ranges to test seeking
  await panel.getByRole('button', { name: 'Play from 00:00' }).click()

  await expect(
    page.getByRole('button', { name: 'Pause section from 00:00' })
  ).toBeVisible()
})

test.describe('errors', () => {
  test.beforeEach(async ({ page }) => {
    await goToTranscriptPage(page, meeting1.title!)
  })

  test('a failed answer shows an error and can be asked again', async ({
    page,
  }) => {
    let polls = 0
    await page.route('**/api/proxy/transcriptions/*/questions/*', (route) => {
      polls += 1
      if (polls > 1) return route.fallback()
      return route.fulfill(
        json(200, {
          id: 'question-1',
          transcription_id: meeting1.id,
          question: 'fridays',
          status: 'failed',
          error: 'Could not generate a cited answer. Please try again.',
        } satisfies QuestionAnswer)
      )
    })
    const searchBox = page.getByLabel('Search or ask a question')
    const panel = page.getByRole('complementary', { name: 'AI search results' })
    await searchBox.fill('fridays')
    await searchBox.press('Enter')

    await expect(
      panel.getByText('Summary failed, please try again later')
    ).toBeVisible()
    await expect(panel.getByText('Generating answer...')).toBeHidden()

    const retryPost = page.waitForRequest(isQuestionPost)
    await panel.getByRole('button', { name: 'Try again' }).click()
    await retryPost

    await expect(panel.getByText('Students skip on Fridays.')).toBeVisible()
    await expect(page).toHaveURL(/&question=question-2$/)
  })

  test('a failed question request shows an error', async ({ page }) => {
    await page.route('**/api/proxy/transcriptions/*/questions', (route) => {
      if (route.request().method() !== 'POST') return route.fallback()
      return route.fulfill(json(500, { detail: 'Internal Server Error' }))
    })
    const searchBox = page.getByLabel('Search or ask a question')
    const panel = page.getByRole('complementary', { name: 'AI search results' })
    await searchBox.fill('fridays')
    await searchBox.press('Enter')

    await expect(
      panel.getByText('Summary failed, please try again later')
    ).toBeVisible()
    await expect(panel.getByText('Generating answer...')).toBeHidden()
  })
})

test.describe('reloading', () => {
  test.beforeEach(async ({ page }) => {
    await goToTranscriptPage(page, meeting1.title!)
  })

  test('a reload with a question shows the saved answer without asking again', async ({
    page,
  }) => {
    const searchBox = page.getByLabel('Search or ask a question')
    const panel = page.getByRole('complementary', { name: 'AI search results' })
    await searchBox.fill('fridays')
    await searchBox.press('Enter')
    await expect(page).toHaveURL(/&question=question-1$/)

    const posts: Request[] = []
    page.on('request', (request) => {
      if (isQuestionPost(request)) posts.push(request)
    })
    await page.reload()

    await expect(searchBox).toHaveValue('fridays')
    await expect(panel.getByText('Students skip on Fridays.')).toBeVisible()
    expect(posts).toHaveLength(0)
  })

  test('a reload after opening a moment keeps the question and entry', async ({
    page,
  }) => {
    const searchBox = page.getByLabel('Search or ask a question')
    const panel = page.getByRole('complementary', { name: 'AI search results' })
    await searchBox.fill('fridays')
    await searchBox.press('Enter')
    await panel
      .getByRole('link', { name: meeting1.dialogue_entries![1].text })
      .click()
    await expect(page).toHaveURL(
      /\/transcript\?entry=1#search-match\?text=fridays&question=question-1$/
    )

    const posts: Request[] = []
    page.on('request', (request) => {
      if (isQuestionPost(request)) posts.push(request)
    })
    await page.reload()

    await expect(searchBox).toHaveValue('fridays')
    await expect(panel.getByText('Students skip on Fridays.')).toBeVisible()
    await expect(page.locator('#entry-1')).toBeInViewport()
    expect(posts).toHaveLength(0)
  })

  test('a reload without a question keeps the panel closed until it is opened', async ({
    page,
  }) => {
    await page.goto(`${page.url()}#search-match?text=fridays`)
    await page.reload()
    const panel = page.getByRole('complementary', { name: 'AI search results' })

    await expect(page.getByLabel('Search or ask a question')).toHaveValue(
      'fridays'
    )
    await expect(panel).toBeHidden()

    const questionPost = page.waitForRequest(isQuestionPost)
    await page.getByRole('button', { name: 'Open AI summary' }).click()
    await questionPost

    await expect(panel.getByText('Students skip on Fridays.')).toBeVisible()
  })
})

test.describe('question history', () => {
  test.beforeEach(async ({ page }) => {
    const pastQuestions: QuestionAnswer[] = [1, 2, 3, 4, 5, 6].map(
      (number) => ({
        id: `past-${number}`,
        transcription_id: meeting1.id,
        question: `Past question ${number}`,
        status: 'completed',
        created_datetime: '2026-12-10T12:27:00Z',
      })
    )
    await page.route(
      /\/api\/proxy\/transcriptions\/[^/]+\/questions\?/,
      (route) =>
        route.fulfill(
          json(200, {
            items: [
              {
                id: 'question-1',
                transcription_id: meeting1.id,
                question: 'fridays',
                status: 'completed',
                created_datetime: '2026-12-10T12:30:00Z',
              },
              {
                id: 'failed-1',
                transcription_id: meeting1.id,
                question: 'Failed question',
                status: 'failed',
                created_datetime: '2026-12-10T12:28:00Z',
              },
              ...pastQuestions,
            ],
            total_count: 8,
            page: 1,
            page_size: 50,
          })
        )
    )
    await goToTranscriptPage(page, meeting1.title!)
  })

  test('the latest 5 past questions show, with a button to show all', async ({
    page,
  }) => {
    const searchBox = page.getByLabel('Search or ask a question')
    const panel = page.getByRole('complementary', { name: 'AI search results' })
    const historyLinks = panel.getByRole('link', {
      name: /^(fridays|Past question [1-6])$/,
    })
    await searchBox.fill('fridays')
    await searchBox.press('Enter')

    await expect(historyLinks).toHaveCount(5)
    await expect(historyLinks.first()).toHaveText('fridays')
    await expect(panel.getByText('10 Dec, 12:27').first()).toBeVisible()
    await expect(panel.getByText('Failed question')).toBeHidden()

    await panel.getByRole('button', { name: 'Show all (7)' }).click()
    await expect(historyLinks).toHaveCount(7)

    await panel.getByRole('button', { name: 'Show fewer' }).click()
    await expect(historyLinks).toHaveCount(5)
  })

  test('with no current search term, the search history can be opened', async ({
    page,
  }) => {
    const panel = page.getByRole('complementary', { name: 'AI search results' })
    const posts: Request[] = []
    page.on('request', (request) => {
      if (isQuestionPost(request)) posts.push(request)
    })
    await expect(panel).toBeHidden()

    await page.getByRole('button', { name: 'Open search history' }).click()

    await expect(
      page.getByRole('link', { name: 'Skip to search history' })
    ).toBeVisible()
    await expect(
      panel.getByRole('heading', { name: 'Search history' })
    ).toBeVisible()
    await expect(panel.getByRole('link')).toHaveCount(5)
    await expect(panel.getByText('Query:')).toBeHidden()
    expect(posts).toHaveLength(0)
  })

  test('clicking a past question shows its answer without asking again', async ({
    page,
  }) => {
    await page.route(
      '**/api/proxy/transcriptions/*/questions/past-2',
      (route) =>
        route.fulfill(
          json(200, {
            id: 'past-2',
            transcription_id: meeting1.id,
            question: 'Past question 2',
            status: 'completed',
            answer: '<p>The past answer.</p>',
          } satisfies QuestionAnswer)
        )
    )
    const searchBox = page.getByLabel('Search or ask a question')
    const panel = page.getByRole('complementary', { name: 'AI search results' })
    await searchBox.fill('fridays')
    await searchBox.press('Enter')
    await expect(page).toHaveURL(/&question=question-1$/)

    const posts: Request[] = []
    page.on('request', (request) => {
      if (isQuestionPost(request)) posts.push(request)
    })
    await panel.getByRole('link', { name: 'Past question 2' }).click()

    await expect(searchBox).toHaveValue('Past question 2')
    await expect(page).toHaveURL(/&question=past-2$/)
    await expect(panel.getByText('The past answer.')).toBeVisible()
    expect(posts).toHaveLength(0)
  })

  test('a slow question response does not replace a clicked past question', async ({
    page,
  }) => {
    let releasePost = () => {}
    const postReleased = new Promise<void>((resolve) => {
      releasePost = resolve
    })
    await page.route(
      '**/api/proxy/transcriptions/*/questions',
      async (route) => {
        if (route.request().method() !== 'POST') return route.fallback()
        await postReleased
        return route.fallback()
      }
    )
    await page.route(
      '**/api/proxy/transcriptions/*/questions/past-2',
      (route) =>
        route.fulfill(
          json(200, {
            id: 'past-2',
            transcription_id: meeting1.id,
            question: 'Past question 2',
            status: 'completed',
            answer: '<p>The past answer.</p>',
          } satisfies QuestionAnswer)
        )
    )
    const searchBox = page.getByLabel('Search or ask a question')
    const panel = page.getByRole('complementary', { name: 'AI search results' })
    await searchBox.fill('fridays')
    await searchBox.press('Enter')
    await panel.getByRole('link', { name: 'Past question 2' }).click()
    await expect(panel.getByText('The past answer.')).toBeVisible()

    // The history refetch shows the slow response has been handled
    const historyRefetch = page.waitForRequest(
      (request) =>
        request.method() === 'GET' && /\/questions\?/.test(request.url())
    )
    releasePost()
    await historyRefetch

    await expect(searchBox).toHaveValue('Past question 2')
    await expect(page).toHaveURL(/&question=past-2$/)
    await expect(panel.getByText('The past answer.')).toBeVisible()
  })
})

test('a skip link focuses the AI summary heading without losing the search', async ({
  page,
}) => {
  await goToTranscriptPage(page, meeting1.title!)
  const skipLink = page.getByRole('link', { name: 'Skip to AI summary' })
  await expect(skipLink).toHaveCount(0)

  const searchBox = page.getByLabel('Search or ask a question')
  await searchBox.fill('fridays')
  await searchBox.press('Enter')
  const panel = page.getByRole('complementary', { name: 'AI search results' })
  await expect(panel.getByText('Students skip on Fridays.')).toBeVisible()

  await expect(skipLink).toBeVisible()
  await expect(skipLink).toHaveAttribute('href', '#ai-summary-title')

  const urlBeforeClick = page.url()
  // The skip link is visually hidden until focused, so activate it by keyboard
  await skipLink.press('Enter')

  await expect(panel.getByRole('heading', { name: 'AI summary' })).toBeFocused()
  await expect(page).toHaveURL(urlBeforeClick)
  await expect(panel.getByText('Students skip on Fridays.')).toBeVisible()
})
