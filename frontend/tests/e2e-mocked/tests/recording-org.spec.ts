import { mockBackend } from '@/tests/e2e-mocked/utilities/mock-backend'
import {
  recordAudioFlow,
  uploadAudioFlow,
} from '@/tests/e2e-mocked/utilities/navigation'
import { ORG_ID } from '@/tests/e2e-mocked/utilities/routes/organisations'
import { test, expect, type Page } from '@playwright/test'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const __dirname = path.dirname(fileURLToPath(import.meta.url))
const sampleMeeting = path.resolve(
  __dirname,
  '../../fixtures/sample-meeting.mp3'
)

const waitForRecordingBody = async (page: Page) =>
  (
    await page.waitForRequest(
      (r) => r.method() === 'POST' && r.url().endsWith('/recordings')
    )
  ).postDataJSON()

const startRecording = async (page: Page, mode: string) => {
  await page.goto('/')
  await page.getByRole('radio', { name: mode }).check()
  await expect(page.getByLabel('Select microphone:')).toBeEnabled()
  await expect(
    page.getByRole('option', { name: 'Requesting microphone access...' })
  ).toHaveCount(0)
  await page.getByRole('button', { name: 'Start recording' }).click()
  await recordAudioFlow(page)
}

test.beforeEach(async ({ page }) => {
  // getDisplayMedia isn't covered by the fake-media flags and may reject in CI.
  await page.addInitScript(() => {
    navigator.mediaDevices.getDisplayMedia = () =>
      navigator.mediaDevices.getUserMedia({ audio: true })
  })
})

test('If a user is a member of an organisation, then an in person recording sends the org id', async ({
  page,
}) => {
  await mockBackend(page, { orgPersona: 'member' })
  const body = waitForRecordingBody(page)
  await startRecording(page, 'In person')
  expect((await body).org_id).toBe(ORG_ID)
})

test('If a user is NOT a member of an organisation, then an in person recording sends no org id', async ({
  page,
}) => {
  await mockBackend(page, { orgPersona: 'none' })
  const body = waitForRecordingBody(page)
  await startRecording(page, 'In person')
  expect(await body).not.toHaveProperty('org_id')
})

test('If a user is a member of an organisation, then a virtual meeting recording sends the org id', async ({
  page,
}) => {
  await mockBackend(page, { orgPersona: 'member' })
  const body = waitForRecordingBody(page)
  await startRecording(page, 'Virtual meeting')
  expect((await body).org_id).toBe(ORG_ID)
})

test('If a user is NOT a member of an organisation, then a virtual meeting recording sends no org id', async ({
  page,
}) => {
  await mockBackend(page, { orgPersona: 'none' })
  const body = waitForRecordingBody(page)
  await startRecording(page, 'Virtual meeting')
  expect(await body).not.toHaveProperty('org_id')
})

test('If a user is a member of an organisation, then file upload sends the org id', async ({
  page,
}) => {
  await mockBackend(page, { orgPersona: 'member' })
  const body = waitForRecordingBody(page)
  await uploadAudioFlow(page, sampleMeeting)
  await page.getByRole('button', { name: 'Generate summary' }).click()
  expect((await body).org_id).toBe(ORG_ID)
})

test('If a user is NOT a member of an organisation, then file upload sends no org id', async ({
  page,
}) => {
  await mockBackend(page, { orgPersona: 'none' })
  const body = waitForRecordingBody(page)
  await uploadAudioFlow(page, sampleMeeting)
  await page.getByRole('button', { name: 'Generate summary' }).click()
  expect(await body).not.toHaveProperty('org_id')
})
