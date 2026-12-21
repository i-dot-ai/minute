import { meeting1 } from '@/tests/e2e-mocked/mocked-responses/mock-meeting-1'
import { mockBackend } from '@/tests/e2e-mocked/utilities/mock-backend'
import { goToSummaryPage } from '@/tests/e2e-mocked/utilities/navigation'
import { expect, test, type Request } from '@playwright/test'

const isQuestionPost = (request: Request) =>
  request.method() === 'POST' && request.url().endsWith('/questions')

test.beforeEach(async ({ page }) => {
  await mockBackend(page)
})

test('asking a question shows the answer and preserves the summary version', async ({
  page,
}) => {
  await goToSummaryPage(page, meeting1.title!)
  await expect(page).toHaveURL(/\?version=[^#]+$/)

  const searchBox = page.getByRole('searchbox', {
    name: 'Search or ask a question',
  })
  const questionPost = page.waitForRequest(isQuestionPost)

  await searchBox.fill('fridays')
  await searchBox.press('Enter')

  expect((await questionPost).postDataJSON()).toEqual({ question: 'fridays' })
  await expect(page).toHaveURL(
    /\?version=[^#]+#search-match\?text=fridays&question=question-1$/
  )
  await expect(searchBox).toHaveValue('fridays')

  const panel = page.getByRole('complementary', { name: 'AI search results' })
  await expect(panel.getByText('Students skip on Fridays.')).toBeVisible()
  await expect(
    page.getByRole('separator', { name: 'Resize AI search results' })
  ).toBeVisible()
  await expect(
    panel.getByRole('button', { name: 'Play from 00:00' })
  ).toHaveCount(0)
  await expect(
    panel.getByRole('link', { name: meeting1.dialogue_entries![1].text })
  ).toHaveAttribute(
    'href',
    `/transcriptions/${meeting1.id}/transcript?entry=1#search-match?text=fridays&question=question-1`
  )
})

test('submitting the same question reopens its answer without asking again', async ({
  page,
}) => {
  await goToSummaryPage(page, meeting1.title!)
  const searchBox = page.getByRole('searchbox', {
    name: 'Search or ask a question',
  })
  const panel = page.getByRole('complementary', { name: 'AI search results' })
  const posts: Request[] = []
  page.on('request', (request) => {
    if (isQuestionPost(request)) posts.push(request)
  })

  await searchBox.fill('fridays')
  await searchBox.press('Enter')
  await expect(panel.getByText('Students skip on Fridays.')).toBeVisible()
  await panel.getByRole('button', { name: 'Close', exact: true }).click()

  await searchBox.press('Enter')

  await expect(panel.getByText('Students skip on Fridays.')).toBeVisible()
  expect(posts).toHaveLength(1)
})

test('reopening a pending question does not ask again', async ({ page }) => {
  let releaseQuestion = () => {}
  const questionReleased = new Promise<void>((resolve) => {
    releaseQuestion = resolve
  })
  await page.route('**/api/proxy/transcriptions/*/questions', async (route) => {
    if (route.request().method() !== 'POST') return route.fallback()
    await questionReleased
    return route.fallback()
  })
  await goToSummaryPage(page, meeting1.title!)
  const searchBox = page.getByRole('searchbox', {
    name: 'Search or ask a question',
  })
  const panel = page.getByRole('complementary', { name: 'AI search results' })
  const posts: Request[] = []
  page.on('request', (request) => {
    if (isQuestionPost(request)) posts.push(request)
  })

  await searchBox.fill('fridays')
  await searchBox.press('Enter')
  await expect(panel.getByText('Generating answer...')).toBeVisible()
  await searchBox.press('Enter')
  await panel.getByRole('button', { name: 'Close', exact: true }).click()
  await page.getByRole('button', { name: 'Open AI summary' }).click()
  releaseQuestion()

  await expect(panel.getByText('Students skip on Fridays.')).toBeVisible()
  expect(posts).toHaveLength(1)
})

test('reloading a saved question shows its answer without asking again', async ({
  page,
}) => {
  await goToSummaryPage(page, meeting1.title!)
  const searchBox = page.getByRole('searchbox', {
    name: 'Search or ask a question',
  })

  await searchBox.fill('fridays')
  await searchBox.press('Enter')
  await expect(page).toHaveURL(/&question=question-1$/)

  const posts: Request[] = []
  page.on('request', (request) => {
    if (isQuestionPost(request)) posts.push(request)
  })
  await page.reload()

  const panel = page.getByRole('complementary', { name: 'AI search results' })
  await expect(searchBox).toHaveValue('fridays')
  await expect(panel.getByText('Students skip on Fridays.')).toBeVisible()
  expect(posts).toHaveLength(0)
})

test('search history can be opened and its skip link moves focus', async ({
  page,
}) => {
  await goToSummaryPage(page, meeting1.title!)
  const searchBox = page.getByRole('searchbox', {
    name: 'Search or ask a question',
  })

  await searchBox.fill('fridays')
  await searchBox.press('Enter')
  const panel = page.getByRole('complementary', { name: 'AI search results' })
  await expect(panel.getByText('Students skip on Fridays.')).toBeVisible()

  await panel.getByRole('button', { name: 'Close', exact: true }).click()
  const posts: Request[] = []
  page.on('request', (request) => {
    if (isQuestionPost(request)) posts.push(request)
  })
  await searchBox.fill('')
  await searchBox.press('Enter')
  await page
    .getByRole('button', { name: 'Open search history', exact: true })
    .click()

  await expect(
    panel.getByRole('heading', { name: 'Search history', exact: true })
  ).toBeVisible()
  await expect(panel.getByRole('link', { name: 'fridays' })).toBeVisible()

  const skipLink = page.getByRole('link', { name: 'Skip to search history' })
  await expect(skipLink).toBeVisible()
  const urlBeforeClick = page.url()
  await skipLink.press('Enter')

  await expect(
    panel.getByRole('heading', { name: 'Search history', exact: true })
  ).toBeFocused()
  await expect(page).toHaveURL(urlBeforeClick)

  await panel.getByRole('link', { name: 'fridays', exact: true }).click()
  await expect(panel.getByText('Students skip on Fridays.')).toBeVisible()
  expect(posts).toHaveLength(0)
})
