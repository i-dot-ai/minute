import { mockBackend } from '@/tests/e2e-mocked/utilities/mock-backend'
import { goToTranscriptPage } from '@/tests/e2e-mocked/utilities/navigation'
import { STORAGE_HOST } from '@/tests/e2e-mocked/utilities/routes/general'
import { meeting1 } from '@/tests/e2e-mocked/mocked-responses/mock-meeting-1'
import { test, expect } from '@playwright/test'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const __dirname = path.dirname(fileURLToPath(import.meta.url))
const sampleMeeting = path.resolve(
  __dirname,
  '../../fixtures/sample-meeting.mp3'
)

test.use({ viewport: { width: 1280, height: 600 } })

test('scroll to current appears only when the playing section is out of view', async ({
  page,
}) => {
  await mockBackend(page)

  await page.route(`${STORAGE_HOST}/**`, (route) =>
    route.fulfill({ path: sampleMeeting, contentType: 'audio/mpeg' })
  )
  await goToTranscriptPage(page, meeting1.title!)
  const scrollToCurrent = page.getByRole('button', {
    name: 'Scroll to current',
  })

  await page
    .getByRole('button', { name: /^Play section from/ })
    .first()
    .click()
  await expect(
    page.getByRole('button', { name: /^Pause section/ })
  ).toBeVisible()
  await expect(scrollToCurrent).toBeHidden()

  await page.getByText(meeting1.dialogue_entries!.at(-1)!.text).hover()
  await page.mouse.wheel(0, 5000)
  await expect(scrollToCurrent).toBeVisible()

  await scrollToCurrent.click()
  await expect(scrollToCurrent).toBeHidden()
})
