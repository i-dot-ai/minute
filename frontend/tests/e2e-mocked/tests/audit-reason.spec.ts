import { mockBackend } from '@/tests/e2e-mocked/utilities/mock-backend'
import {
  AUDIT_GRANT_ORG_ID,
  routeAuditGatedTranscription,
} from '@/tests/e2e-mocked/utilities/routes/audit'
import { meeting1 } from '@/tests/e2e-mocked/mocked-responses/mock-meeting-1'
import { meeting1Minutes } from '@/tests/e2e-mocked/mocked-responses/mock-meeting-1.minutes'
import { meeting1Versions } from '@/tests/e2e-mocked/mocked-responses/mock-meeting-1.versions'
import { meeting1Recordings } from '@/tests/e2e-mocked/mocked-responses/mock-meeting-1.recordings'
import { test, expect } from '@playwright/test'

const summaryUrl = `/transcriptions/${meeting1.id}/summary/${meeting1Minutes[0].id}`
const grantPath = `/api/proxy/organisations/${AUDIT_GRANT_ORG_ID}/audit-access-grants`

test.beforeEach(async ({ page }) => {
  await mockBackend(page)
  await routeAuditGatedTranscription(page, {
    transcription: meeting1,
    versions: meeting1Versions,
    recordings: meeting1Recordings,
  })
})

const prompt = (page: import('@playwright/test').Page) =>
  page.getByRole('heading', {
    level: 1,
    name: 'Reason for access required',
  })

test('reason-gated content prompts for a reason instead of showing a 404', async ({
  page,
}) => {
  await page.goto(summaryUrl)

  await expect(prompt(page)).toBeVisible()
  // The 404 "not found" state must not render in place of the prompt.
  await expect(page.getByRole('heading', { name: /not found/i })).toHaveCount(0)
})

test('submitting a reason records a grant and loads the content', async ({
  page,
}) => {
  await page.goto(summaryUrl)
  await expect(prompt(page)).toBeVisible()

  // The reason is sent as a POST body to the grant endpoint, not a header.
  const grantPost = page.waitForRequest(
    (req) =>
      req.method() === 'POST' && new URL(req.url()).pathname === grantPath
  )

  await page
    .getByLabel('Reason for accessing this content.')
    .fill('Investigating a complaint')
  await page.getByRole('button', { name: 'Submit' }).click()

  const request = await grantPost
  expect(request.postDataJSON()).toMatchObject({
    scope: { type: 'transcription', id: meeting1.id, action: 'read' },
    reason: 'Investigating a complaint',
  })

  await expect(prompt(page)).toBeHidden()
  await expect(
    page.getByRole('heading', { level: 1, name: meeting1.title! })
  ).toBeVisible()
})

test('a granted reason covers child requests without prompting again', async ({
  page,
}) => {
  await page.goto(summaryUrl)
  await expect(prompt(page)).toBeVisible()

  // Only one grant POST should be made even though the transcription and its
  // minute-versions child are both gated - the server-side grant covers both.
  let grantPosts = 0
  page.on('request', (req) => {
    if (req.method() === 'POST' && new URL(req.url()).pathname === grantPath) {
      grantPosts += 1
    }
  })

  await page
    .getByLabel('Reason for accessing this content.')
    .fill('Investigating a complaint')
  await page.getByRole('button', { name: 'Submit' }).click()

  await expect(prompt(page)).toBeHidden()
  await expect(
    page.getByRole('heading', { level: 1, name: meeting1.title! })
  ).toBeVisible()
  expect(grantPosts).toBe(1)
})

test('cancelling the prompt navigates away via the back link and records no grant', async ({
  page,
}) => {
  await page.goto(summaryUrl)
  await expect(prompt(page)).toBeVisible()

  let grantPosted = false
  page.on('request', (req) => {
    if (req.method() === 'POST' && new URL(req.url()).pathname === grantPath) {
      grantPosted = true
    }
  })

  // Cancel is a link back to the transcriptions list, not a button.
  await page.getByRole('link', { name: 'Back to transcriptions' }).click()

  await expect(page).toHaveURL(/\/transcriptions$/)
  await expect(prompt(page)).toHaveCount(0)
  expect(grantPosted).toBe(false)
})
