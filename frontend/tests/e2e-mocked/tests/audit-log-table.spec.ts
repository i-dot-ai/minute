import { mockBackend } from '@/tests/e2e-mocked/utilities/mock-backend'
import { json } from '@/tests/e2e-mocked/utilities/routes/general'
import { meeting1 } from '@/tests/e2e-mocked/mocked-responses/mock-meeting-1'
import type {
  AuditLogEntry,
  PaginatedAuditLogResponse,
} from '@/lib/client/types.gen'
import { test, expect, type Page } from '@playwright/test'

const entries: AuditLogEntry[] = [
  {
    id: 'audit-1',
    created_datetime: '2026-12-07T04:14:00Z',
    event_type: 'view',
    resource_type: 'transcription',
    actor_user_id: 'user-admin',
    actor_display_name: 'Sam Jones',
    transcription_title: 'Weekly Student Success Meeting',
    metadata: { transcription_id: meeting1.id },
    actor_email: 'sam.jones@department.gov.uk',
    access_basis: 'any',
    reason: 'Investigating a complaint',
  },
  {
    id: 'audit-2',
    created_datetime: '2026-12-06T09:30:00Z',
    event_type: 'view',
    resource_type: 'minute',
    actor_user_id: 'user-self',
    actor_display_name: null,
    transcription_title: null,
    metadata: { transcription_id: 'deleted-tx' },
    actor_email: 'me@department.gov.uk',
    access_basis: 'own',
    reason: null,
  },
]

function routeAuditLog(page: Page, response: PaginatedAuditLogResponse) {
  return page.route('**/api/proxy/**/audit-log**', (route) => {
    if (route.request().method() !== 'GET') return route.fallback()
    return route.fulfill(json(200, response))
  })
}

test.beforeEach(async ({ page }) => {
  await mockBackend(page)
  await routeAuditLog(page, {
    items: entries,
    total_count: entries.length,
    page: 1,
    page_size: 50,
    total_pages: 1,
  })
})

test('user activity page shows the reworked table with the right columns', async ({
  page,
}) => {
  await page.goto('/users/me/audit-log')

  await expect(
    page.getByRole('heading', { level: 1, name: 'Activity' })
  ).toBeVisible()
  await expect(
    page.getByText('Actions you have performed in Minute.')
  ).toBeVisible()

  // Column headers.
  for (const header of ['Date', 'Event', 'Content', 'Who', 'Meeting']) {
    await expect(page.getByRole('columnheader', { name: header })).toBeVisible()
  }

  // Event rendered as a verb, with the reason beneath for privileged access.
  await expect(
    page.getByRole('cell', { name: 'Viewed', exact: false })
  ).toHaveCount(2)
  await expect(
    page.getByText('Reason: Investigating a complaint')
  ).toBeVisible()

  // Who: name + (Admin) for .any access, email on a second line.
  await expect(page.getByText('Sam Jones (Admin)')).toBeVisible()
  await expect(page.getByText('sam.jones@department.gov.uk')).toBeVisible()

  // Date formatted "7 Dec 26, 04:14".
  await expect(
    page.getByRole('cell', { name: '7 Dec 26, 04:14' })
  ).toBeVisible()

  await expect(
    page.getByRole('cell', { name: 'Weekly Student Success Meeting' })
  ).toBeVisible()
  await expect(page.getByRole('cell', { name: '—', exact: true })).toBeVisible()
})

test('a user with no display name falls back to their email as the name', async ({
  page,
}) => {
  await page.goto('/users/me/audit-log')
  // Row 2 has no display_name, so the email becomes the name (title) line - and
  // only that line, since it isn't repeated as a subtitle beneath itself.
  await expect(page.getByText('me@department.gov.uk')).toHaveCount(1)
})

test('long content is truncated with the full value kept in a title tooltip', async ({
  page,
}) => {
  await page.goto('/users/me/audit-log')

  // Truncated cells/lines carry a title attribute holding the untruncated text,
  // so overflow can ellipsis without losing the content (or breaking layout).
  await expect(
    page.locator('[title="Investigating a complaint"]')
  ).toBeVisible()
  await expect(
    page.locator('[title="Weekly Student Success Meeting"]')
  ).toBeVisible()
  await expect(page.locator('[title="Sam Jones (Admin)"]')).toBeVisible()
})

test('the transcription activity page hides the Meeting column', async ({
  page,
}) => {
  await page.goto(`/transcriptions/${meeting1.id}/audit-log`)

  await expect(
    page.getByRole('heading', { level: 1, name: 'Activity' })
  ).toBeVisible()
  await expect(
    page.getByText('Times you opened it yourself are not shown.')
  ).toBeVisible()

  await expect(page.getByRole('columnheader', { name: 'Who' })).toBeVisible()
  await expect(page.getByRole('columnheader', { name: 'Meeting' })).toHaveCount(
    0
  )
})
