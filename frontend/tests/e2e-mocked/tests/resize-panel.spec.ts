import { mockBackend } from '@/tests/e2e-mocked/utilities/mock-backend'
import { goToTranscriptPage } from '@/tests/e2e-mocked/utilities/navigation'
import { meeting1 } from '@/tests/e2e-mocked/mocked-responses/mock-meeting-1'
import { test, expect, type Page } from '@playwright/test'

test.use({
  viewport: { width: 1280, height: 600 },
})

test.beforeEach(async ({ page }) => {
  await mockBackend(page)
})

const openPanelWithQuestion = async (page: Page) => {
  const searchBox = page.getByLabel('Search or ask a question')
  await searchBox.fill('fridays')
  await searchBox.press('Enter')
  const panel = page.getByRole('complementary', { name: 'AI search results' })
  await expect(panel.getByText('Students skip on Fridays.')).toBeVisible()
  return panel
}

test.describe('resizing the panel', () => {
  test.beforeEach(async ({ page }) => {
    await goToTranscriptPage(page, meeting1.title!)
  })

  test('starts at the previous width and clicking toggles between min and 50%', async ({
    page,
  }) => {
    const panel = await openPanelWithQuestion(page)
    const separator = page.getByRole('separator', {
      name: 'Resize AI search results',
    })
    await expect(separator).toHaveAttribute('aria-valuemin', '320')
    await expect(separator).toHaveAttribute('aria-valuenow', '320')
    expect(Math.round((await panel.boundingBox())!.width)).toBe(320)

    const max = Number(await separator.getAttribute('aria-valuemax'))
    const rowWidth = await page
      .locator('#q-and-a-panel')
      .evaluate((el) => el.parentElement!.getBoundingClientRect().width)
    expect(max).toBe(Math.round(rowWidth / 2))

    await separator.click()
    await expect(separator).toHaveAttribute('aria-valuenow', String(max))
    expect(Math.round((await panel.boundingBox())!.width)).toBe(max)

    await separator.click()
    await expect(separator).toHaveAttribute('aria-valuenow', '320')
    expect(Math.round((await panel.boundingBox())!.width)).toBe(320)
  })

  test('dragging resizes freely and a click snaps afterwards', async ({
    page,
  }) => {
    const panel = await openPanelWithQuestion(page)
    const separator = page.getByRole('separator', {
      name: 'Resize AI search results',
    })
    const box = (await separator.boundingBox())!
    const y = box.y + box.height / 2

    await page.mouse.move(box.x + box.width / 2, y)
    await page.mouse.down()
    await page.mouse.move(box.x + box.width / 2 - 80, y, { steps: 8 })
    await page.mouse.up()

    await expect(separator).toHaveAttribute('aria-valuenow', '400')
    expect(Math.round((await panel.boundingBox())!.width)).toBe(400)

    const min = Number(await separator.getAttribute('aria-valuemin'))
    const max = Number(await separator.getAttribute('aria-valuemax'))
    const expected = 400 <= (min + max) / 2 ? max : min
    await separator.click()
    await expect(separator).toHaveAttribute('aria-valuenow', String(expected))
  })

  test('supports keyboard resizing and toggling', async ({ page }) => {
    await openPanelWithQuestion(page)
    const separator = page.getByRole('separator', {
      name: 'Resize AI search results',
    })
    await separator.focus()
    const max = await separator.getAttribute('aria-valuemax')

    await page.keyboard.press('ArrowLeft')
    await expect(separator).toHaveAttribute('aria-valuenow', '336')
    await page.keyboard.press('ArrowRight')
    await expect(separator).toHaveAttribute('aria-valuenow', '320')

    await page.keyboard.press('End')
    await expect(separator).toHaveAttribute('aria-valuenow', max!)
    await page.keyboard.press('Enter')
    await expect(separator).toHaveAttribute('aria-valuenow', '320')
    await page.keyboard.press('Space')
    await expect(separator).toHaveAttribute('aria-valuenow', max!)
    await page.keyboard.press('Home')
    await expect(separator).toHaveAttribute('aria-valuenow', '320')
  })

  test('keeps the panel at half the row when snapped to max', async ({
    page,
  }) => {
    await openPanelWithQuestion(page)
    const separator = page.getByRole('separator', {
      name: 'Resize AI search results',
    })
    await separator.focus()
    await page.keyboard.press('End')
    const max = Number(await separator.getAttribute('aria-valuemax'))
    await expect(separator).toHaveAttribute('aria-valuenow', String(max))

    await page.setViewportSize({ width: 1400, height: 600 })
    await expect
      .poll(async () => Number(await separator.getAttribute('aria-valuemax')))
      .toBeGreaterThan(max)
    const newMax = Number(await separator.getAttribute('aria-valuemax'))
    await expect(separator).toHaveAttribute('aria-valuenow', String(newMax))
    const rowWidth = await page
      .locator('#q-and-a-panel')
      .evaluate((el) => el.parentElement!.getBoundingClientRect().width)
    expect(newMax).toBe(Math.round(rowWidth / 2))
  })
})

test.describe('resizing on the stacked layout', () => {
  test.use({ viewport: { width: 600, height: 800 } })

  test.beforeEach(async ({ page }) => {
    await page.goto(`/transcriptions/${meeting1.id}/transcript`)
    await expect(page.getByLabel('Search or ask a question')).toBeVisible()
  })

  test('has no resize handle and keeps the panel full width', async ({
    page,
  }) => {
    const panel = await openPanelWithQuestion(page)
    const separator = page.getByRole('separator', {
      name: 'Resize AI search results',
    })
    await expect(separator).toBeHidden()

    const panelBox = (await panel.boundingBox())!
    const wrapperBox = (await panel.locator('..').boundingBox())!
    expect(Math.round(panelBox.width)).toBe(Math.round(wrapperBox.width))
  })
})
