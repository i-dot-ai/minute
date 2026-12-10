import { mockBackend } from '@/tests/e2e-mocked/utilities/mock-backend'
import {
  enterEditMode,
  goToTranscriptPage,
} from '@/tests/e2e-mocked/utilities/navigation'
import { meeting1 } from '@/tests/e2e-mocked/mocked-responses/mock-meeting-1'
import { test, expect } from '@playwright/test'

test.beforeEach(async ({ page }) => {
  await mockBackend(page)
})

test.describe('keyboard', () => {
  test.use({ viewport: { width: 1280, height: 600 } })

  test.beforeEach(async ({ page }) => {
    await goToTranscriptPage(page, meeting1.title!)
  })

  test('Enter steps to the next match and wraps around', async ({ page }) => {
    const searchBox = page.getByLabel('Search or ask a question')
    await searchBox.fill('fridays')
    await searchBox.press('Enter')
    await expect(page.getByText('Exact match: 1 of 2')).toBeVisible()

    await searchBox.press('Enter')
    await expect(page.getByText('Exact match: 2 of 2')).toBeVisible()

    await searchBox.press('Enter')
    await expect(page.getByText('Exact match: 1 of 2')).toBeVisible()
  })

  test('the current match is scrolled into view', async ({ page }) => {
    const searchBox = page.getByLabel('Search or ask a question')
    const marks = page.locator('mark')
    await searchBox.fill('great')
    await searchBox.press('Enter')

    await expect(page.getByText('Exact match: 1 of 3')).toBeVisible()
    await expect(marks.nth(0)).toBeInViewport()

    await searchBox.press('Enter')
    await expect(marks.nth(1)).toBeInViewport()
    await expect(marks.nth(0)).not.toBeInViewport()
  })

  test('cmd/ctrl K focuses the search box and allows typing to search', async ({
    page,
  }) => {
    const searchBox = page.getByLabel('Search or ask a question')

    await page.keyboard.press('ControlOrMeta+k')
    await expect(searchBox).toBeFocused()
    await page.keyboard.type('john')

    await expect(searchBox).toHaveValue('john')
    await searchBox.press('Enter')
    await expect(page.getByText('Exact match: 1 of 4')).toBeVisible()
  })

  test('cmd/ctrl K selects the existing search so typing replaces it', async ({
    page,
  }) => {
    const searchBox = page.getByLabel('Search or ask a question')
    await searchBox.fill('fridays')
    await searchBox.blur()

    await page.keyboard.press('ControlOrMeta+k')
    await expect(searchBox).toBeFocused()
    await page.keyboard.type('john')
    await searchBox.press('Enter')

    await expect(searchBox).toHaveValue('john')
    await expect(page.getByText('Exact match: 1 of 4')).toBeVisible()
  })

  test('Tab reaches the match buttons and they work from the keyboard', async ({
    page,
  }) => {
    const searchBox = page.getByLabel('Search or ask a question')
    await searchBox.fill('john')
    await searchBox.press('Enter')

    await searchBox.press('Tab')
    await expect(
      page.getByRole('button', { name: 'Previous match' })
    ).toBeFocused()
    await page.keyboard.press('Enter')
    await expect(page.getByText('Exact match: 4 of 4')).toBeVisible()

    await page.keyboard.press('Tab')
    await expect(page.getByRole('button', { name: 'Next match' })).toBeFocused()
    await page.keyboard.press('Space')
    await expect(page.getByText('Exact match: 1 of 4')).toBeVisible()
  })

  test('Escape clears the search', async ({ page }) => {
    const searchBox = page.getByLabel('Search or ask a question')
    await searchBox.fill('fridays')
    await searchBox.press('Enter')

    await expect(page.locator('mark')).toHaveCount(2)

    await searchBox.press('Escape')
    await expect(searchBox).toHaveValue('')
    await searchBox.press('Enter')

    await expect(page.locator('mark')).toHaveCount(0)
    await expect(page.getByText(/^Exact match:/)).toBeHidden()
  })

  test('cmd/ctrl K does nothing in edit mode', async ({ page }) => {
    await enterEditMode(page)
    const firstEntry = page.getByLabel('Transcript text for entry 1')
    await firstEntry.focus()

    await page.keyboard.press('ControlOrMeta+k')

    await expect(firstEntry).toBeFocused()
    await expect(page.getByLabel('Search or ask a question')).toHaveCount(0)
  })
})

test.describe('reloading', () => {
  test.use({ viewport: { width: 1280, height: 600 } })

  test('a reload with a search scrolls to the first match', async ({
    page,
  }) => {
    await goToTranscriptPage(page, meeting1.title!)
    const searchBox = page.getByLabel('Search or ask a question')
    await searchBox.fill('family')
    await searchBox.press('Enter')

    await page
      .getByText(meeting1.dialogue_entries![0].text)
      .scrollIntoViewIfNeeded()

    await page.reload()

    await expect(page.getByLabel('Search or ask a question')).toHaveValue(
      'family'
    )
    await expect(page.locator('mark').first()).toBeInViewport()
  })
})

test('searching a transcript highlights and steps through matches', async ({
  page,
}) => {
  await goToTranscriptPage(page, meeting1.title!)

  await page.keyboard.press('ControlOrMeta+k')
  const searchBox = page.getByLabel('Search or ask a question')

  await expect(searchBox).toBeFocused()
  await searchBox.fill('fridays')
  await searchBox.press('Enter')

  const marks = page.locator('mark')
  await expect(marks).toHaveCount(2)
  await expect(page.getByText('Exact match: 1 of 2')).toBeVisible()

  await page.getByRole('button', { name: 'Next match' }).click()
  await expect(page.getByText('Exact match: 2 of 2')).toBeVisible()

  await page.getByRole('button', { name: 'Next match' }).click()
  await expect(page.getByText('Exact match: 1 of 2')).toBeVisible()

  await page.reload()

  await expect(searchBox).toHaveValue('fridays')
  await expect(marks).toHaveCount(2)

  await searchBox.fill('zzz')
  await searchBox.press('Enter')
  await expect(page.getByText('Exact match:')).not.toBeVisible()
  await expect(marks).toHaveCount(0)

  await searchBox.fill('')
  await searchBox.press('Enter')
  await expect(page).toHaveURL(/\/transcript$/)
})
