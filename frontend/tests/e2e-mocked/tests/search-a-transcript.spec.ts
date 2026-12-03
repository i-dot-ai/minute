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
    const searchBox = page.getByLabel('Search transcript')
    await searchBox.fill('fridays')
    await expect(page.getByText('Search result: 1 of 2')).toBeVisible()

    await searchBox.press('Enter')
    await expect(page.getByText('Search result: 2 of 2')).toBeVisible()

    await searchBox.press('Enter')
    await expect(page.getByText('Search result: 1 of 2')).toBeVisible()
  })

  test('the current match is scrolled into view', async ({ page }) => {
    const searchBox = page.getByLabel('Search transcript')
    const marks = page.locator('mark')
    await searchBox.fill('great')
    await expect(page.getByText('Search result: 1 of 3')).toBeVisible()
    await expect(marks.nth(0)).toBeInViewport()

    await searchBox.press('Enter')
    await expect(marks.nth(1)).toBeInViewport()
    await expect(marks.nth(0)).not.toBeInViewport()
  })

  test('cmd/ctrl K focuses the search box and allows typing to search', async ({
    page,
  }) => {
    const searchBox = page.getByLabel('Search transcript')

    await page.keyboard.press('ControlOrMeta+k')
    await expect(searchBox).toBeFocused()
    await page.keyboard.type('john')

    await expect(searchBox).toHaveValue('john')
    await expect(page.getByText('Search result: 1 of 4')).toBeVisible()
  })

  test('cmd/ctrl K selects the existing search so typing replaces it', async ({
    page,
  }) => {
    const searchBox = page.getByLabel('Search transcript')
    await searchBox.fill('fridays')
    await searchBox.blur()

    await page.keyboard.press('ControlOrMeta+k')
    await expect(searchBox).toBeFocused()
    await page.keyboard.type('john')

    await expect(searchBox).toHaveValue('john')
    await expect(page.getByText('Search result: 1 of 4')).toBeVisible()
  })

  test('Tab reaches the match buttons and they work from the keyboard', async ({
    page,
  }) => {
    const searchBox = page.getByLabel('Search transcript')
    await searchBox.fill('john')

    await searchBox.press('Tab')
    await expect(
      page.getByRole('button', { name: 'Previous match' })
    ).toBeFocused()
    await page.keyboard.press('Enter')
    await expect(page.getByText('Search result: 4 of 4')).toBeVisible()

    await page.keyboard.press('Tab')
    await expect(page.getByRole('button', { name: 'Next match' })).toBeFocused()
    await page.keyboard.press('Space')
    await expect(page.getByText('Search result: 1 of 4')).toBeVisible()
  })

  test('Escape clears the search', async ({ page }) => {
    const searchBox = page.getByLabel('Search transcript')
    await searchBox.fill('fridays')
    await expect(page.locator('mark')).toHaveCount(2)

    await searchBox.press('Escape')
    await expect(searchBox).toHaveValue('')
    await expect(page.locator('mark')).toHaveCount(0)
    await expect(page.getByText(/^Search result:/)).toBeHidden()
  })

  test('Clear search empties the search and returns focus to the box', async ({
    page,
  }) => {
    const searchBox = page.getByLabel('Search transcript')
    await searchBox.fill('zzz')
    await expect(page.getByText('No results')).toBeVisible()

    await searchBox.press('Tab')
    await expect(
      page.getByRole('button', { name: 'Clear search' })
    ).toBeFocused()
    await page.keyboard.press('Enter')

    await expect(searchBox).toHaveValue('')
    await expect(searchBox).toBeFocused()
    await expect(page.getByText('No results')).toBeHidden()
    await expect(page).toHaveURL(/\/transcript$/)
  })

  test('cmd/ctrl K does nothing in edit mode', async ({ page }) => {
    await enterEditMode(page)
    const firstEntry = page.getByLabel('Transcript text for entry 1')
    await firstEntry.focus()

    await page.keyboard.press('ControlOrMeta+k')

    await expect(firstEntry).toBeFocused()
    await expect(page.getByLabel('Search transcript')).toHaveCount(0)
  })
})

test.describe('reloading', () => {
  test.use({ viewport: { width: 1280, height: 600 } })

  test('a reload with a search scrolls to the first match', async ({
    page,
  }) => {
    await goToTranscriptPage(page, meeting1.title!)
    await page.getByLabel('Search transcript').fill('family')
    await page
      .getByText(meeting1.dialogue_entries![0].text)
      .scrollIntoViewIfNeeded()

    await page.reload()

    await expect(page.getByLabel('Search transcript')).toHaveValue('family')
    await expect(page.locator('mark').first()).toBeInViewport()
  })
})

test('searching a transcript highlights and steps through matches', async ({
  page,
}) => {
  await goToTranscriptPage(page, meeting1.title!)

  await page.keyboard.press('ControlOrMeta+k')
  await expect(page.getByLabel('Search transcript')).toBeFocused()

  await page.getByLabel('Search transcript').fill('fridays')

  const marks = page.locator('mark')
  await expect(marks).toHaveCount(2)
  await expect(page.getByText('Search result: 1 of 2')).toBeVisible()

  await page.getByRole('button', { name: 'Next match' }).click()
  await expect(page.getByText('Search result: 2 of 2')).toBeVisible()

  await page.getByRole('button', { name: 'Next match' }).click()
  await expect(page.getByText('Search result: 1 of 2')).toBeVisible()

  await expect(page).toHaveURL(/#search-match\?text=fridays$/)
  await page.reload()
  await expect(page.getByLabel('Search transcript')).toHaveValue('fridays')
  await expect(marks).toHaveCount(2)

  await page.getByLabel('Search transcript').fill('zzz')
  await expect(page.getByText('No results')).toBeVisible()
  await expect(marks).toHaveCount(0)

  await page.getByLabel('Search transcript').fill('')
  await expect(page).toHaveURL(/\/transcript$/)
})
