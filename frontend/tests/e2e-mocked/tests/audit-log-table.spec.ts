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
  {
    id: 'audit-3',
    created_datetime: '2026-12-05T11:00:00Z',
    event_type: 'delete',
    resource_type: 'transcription',
    actor_user_id: 'user-self',
    actor_display_name: 'Me Myself',
    transcription_title: 'Deleted Budget Review',
    transcription_deleted: true,
    metadata: {
      transcription_id: 'gone-tx',
      transcription_title: 'Deleted Budget Review',
    },
    actor_email: 'me@department.gov.uk',
    access_basis: 'own',
    reason: null,
  },
  {
    id: 'audit-4',
    created_datetime: '2026-12-04T23:00:00Z',
    event_type: 'expiry',
    resource_type: 'transcription',
    // System-driven retention expiry: no human actor, access_basis 'system'.
    actor_user_id: null,
    actor_display_name: null,
    transcription_title: 'Old Planning Meeting',
    transcription_deleted: true,
    metadata: {
      transcription_id: 'expired-tx',
      transcription_title: 'Old Planning Meeting',
      actor_email: null,
      access_basis: 'system',
    },
    actor_email: null,
    access_basis: 'system',
    reason: null,
  },
  {
    id: 'audit-5',
    created_datetime: '2026-12-03T10:00:00Z',
    event_type: 'edit',
    resource_type: 'transcription',
    actor_user_id: 'user-editor',
    actor_display_name: 'Ed Editor',
    transcription_title: 'Budget Planning Session',
    transcription_deleted: false,
    metadata: {
      transcription_id: 'tx-edit',
      transcription_title: 'Budget Planning Session',
      changed_fields: ['title', 'dialogue_entries'],
    },
    actor_email: 'ed.editor@department.gov.uk',
    access_basis: 'own',
    reason: null,
  },
]

const orgEntries: AuditLogEntry[] = [
  {
    id: 'org-1',
    created_datetime: '2026-12-02T08:00:00Z',
    event_type: 'create',
    resource_type: 'organisation',
    actor_user_id: 'user-admin',
    actor_display_name: 'Ada Admin',
    transcription_title: null,
    metadata: {
      org_name: 'Policy Team',
      access_basis: 'any',
    },
    actor_email: 'ada.admin@department.gov.uk',
    access_basis: 'any',
    reason: null,
  },
  {
    id: 'org-2',
    created_datetime: '2026-12-01T08:00:00Z',
    event_type: 'edit',
    resource_type: 'organisation',
    actor_user_id: 'user-admin',
    actor_display_name: 'Ada Admin',
    transcription_title: null,
    metadata: {
      org_name: 'Policy Team',
      access_basis: 'any',
      changed_fields: ['name', 'data_retention_days'],
    },
    actor_email: 'ada.admin@department.gov.uk',
    access_basis: 'any',
    reason: null,
  },
  {
    id: 'org-3',
    created_datetime: '2026-11-30T08:00:00Z',
    event_type: 'delete',
    resource_type: 'organisation',
    actor_user_id: 'user-admin',
    actor_display_name: 'Ada Admin',
    transcription_title: null,
    metadata: {
      org_name: 'Policy Team',
      access_basis: 'any',
    },
    actor_email: 'ada.admin@department.gov.uk',
    access_basis: 'any',
    reason: null,
  },
]

const membershipEntries: AuditLogEntry[] = [
  {
    id: 'mem-1',
    created_datetime: '2026-12-02T08:00:00Z',
    event_type: 'create',
    resource_type: 'membership',
    actor_user_id: 'user-admin',
    actor_display_name: 'Ada Admin',
    transcription_title: null,
    metadata: {
      org_name: 'Policy Team',
      access_basis: 'any',
      member_email: 'alex.member@department.gov.uk',
      member_user_id: 'user-alex',
    },
    actor_email: 'ada.admin@department.gov.uk',
    access_basis: 'any',
    reason: null,
  },
  {
    id: 'mem-2',
    created_datetime: '2026-12-01T08:00:00Z',
    event_type: 'edit',
    resource_type: 'membership',
    actor_user_id: 'user-admin',
    actor_display_name: 'Ada Admin',
    transcription_title: null,
    metadata: {
      org_name: 'Policy Team',
      access_basis: 'any',
      member_email: 'alex.member@department.gov.uk',
      member_user_id: 'user-alex',
      changed_roles: ['file_admin'],
      role_action: 'granted',
    },
    actor_email: 'ada.admin@department.gov.uk',
    access_basis: 'any',
    reason: null,
  },
  {
    id: 'mem-3',
    created_datetime: '2026-11-30T08:00:00Z',
    event_type: 'edit',
    resource_type: 'membership',
    actor_user_id: 'user-admin',
    actor_display_name: 'Ada Admin',
    transcription_title: null,
    metadata: {
      org_name: 'Policy Team',
      access_basis: 'any',
      member_email: 'alex.member@department.gov.uk',
      member_user_id: 'user-alex',
      changed_roles: ['permissions_admin'],
      role_action: 'removed',
    },
    actor_email: 'ada.admin@department.gov.uk',
    access_basis: 'any',
    reason: null,
  },
  {
    id: 'mem-4',
    created_datetime: '2026-11-29T08:00:00Z',
    event_type: 'delete',
    resource_type: 'membership',
    actor_user_id: 'user-admin',
    actor_display_name: 'Ada Admin',
    transcription_title: null,
    metadata: {
      org_name: 'Policy Team',
      access_basis: 'any',
      member_email: 'alex.member@department.gov.uk',
      member_user_id: 'user-alex',
    },
    actor_email: 'ada.admin@department.gov.uk',
    access_basis: 'any',
    reason: null,
  },
]

// Content CREATE rows (a meeting + an extra summary), served on their own feed.
const contentCreateEntries: AuditLogEntry[] = [
  {
    id: 'create-1',
    created_datetime: '2026-12-02T08:00:00Z',
    event_type: 'create',
    resource_type: 'transcription',
    actor_user_id: 'user-self',
    actor_display_name: 'Me Myself',
    transcription_title: 'Budget Planning Session',
    metadata: {
      transcription_id: 'tx-created',
      transcription_title: 'Budget Planning Session',
      access_basis: 'own',
    },
    actor_email: 'me@department.gov.uk',
    access_basis: 'own',
    reason: null,
  },
  {
    id: 'create-2',
    created_datetime: '2026-12-01T08:00:00Z',
    event_type: 'create',
    resource_type: 'minute',
    actor_user_id: 'user-self',
    actor_display_name: 'Me Myself',
    transcription_title: 'Budget Planning Session',
    metadata: {
      transcription_id: 'tx-created',
      transcription_title: 'Budget Planning Session',
      access_basis: 'own',
    },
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

  for (const header of ['Date', 'Event', 'Content', 'Who']) {
    await expect(page.getByRole('columnheader', { name: header })).toBeVisible()
  }
  await expect(page.getByRole('columnheader', { name: 'Meeting' })).toHaveCount(
    0
  )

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
    page.getByRole('cell', { name: 'Meeting Weekly Student Success Meeting' })
  ).toBeVisible()
})

test('a user with no display name falls back to their email as the name', async ({
  page,
}) => {
  await page.goto('/users/me/audit-log')
  // Row 2 has no display_name, so the email is the name (title) line - and only
  // that line, since the email isn't repeated as a subtitle beneath itself.
  // Row 3 (the delete) has a display name, so the email shows once as its
  // subtitle. Two rows, one email each.
  await expect(page.getByText('me@department.gov.uk')).toHaveCount(2)
})

test('a delete event renders as "Deleted" with the snapshotted meeting title struck through', async ({
  page,
}) => {
  await page.goto('/users/me/audit-log')

  // The event verb maps to a friendly label.
  await expect(
    page.getByRole('cell', { name: 'Deleted', exact: true })
  ).toBeVisible()

  // The Content column still shows the title (from the write-time snapshot),
  // but struck through because the content no longer exists.
  const deletedTitle = page.getByText('Deleted Budget Review')
  await expect(deletedTitle).toBeVisible()
  await expect(deletedTitle).toHaveClass(/line-through/)
})

test('a system expiry event renders as "Expired" by "System" with the title struck through', async ({
  page,
}) => {
  await page.goto('/users/me/audit-log')

  // The retention-expiry verb maps to a friendly label.
  await expect(
    page.getByRole('cell', { name: 'Expired', exact: true })
  ).toBeVisible()

  // System-driven events show a single "System" actor (no email line).
  await expect(
    page.getByRole('cell', { name: 'System', exact: true })
  ).toBeVisible()

  // The expired content is gone, so its snapshotted title is struck through.
  const expiredTitle = page.getByText('Old Planning Meeting')
  await expect(expiredTitle).toBeVisible()
  await expect(expiredTitle).toHaveClass(/line-through/)
})

test('an edit event renders as "Edited" with a friendly changed-fields line', async ({
  page,
}) => {
  await page.goto('/users/me/audit-log')

  // The verb plus a secondary line listing the changed fields with friendly
  // labels (dialogue_entries -> transcript).
  await expect(page.getByText('Edited', { exact: true })).toBeVisible()
  await expect(page.getByText('Changed: title, transcript')).toBeVisible()
})

test('org changes render with an "Organisation" resource and an org-name line', async ({
  page,
}) => {
  // Org-change rows have no transcription, so serve a dedicated feed for them.
  await routeAuditLog(page, {
    items: orgEntries,
    total_count: orgEntries.length,
    page: 1,
    page_size: 50,
    total_pages: 1,
  })
  await page.goto('/users/me/audit-log')

  // Verbs (the verb is a text node in the Event cell, alongside any secondary
  // "Org:"/"Changed:" lines, so match the text node not the whole cell).
  await expect(page.getByText('Created', { exact: true })).toBeVisible()
  await expect(page.getByText('Deleted', { exact: true })).toBeVisible()

  // Every org row shows "Organisation" in the Content column and the
  // snapshotted org name on a secondary line under the verb.
  await expect(page.getByRole('cell', { name: 'Organisation' })).toHaveCount(3)
  await expect(page.getByText('Org: Policy Team')).toHaveCount(3)

  // The org settings edit lists the changed fields with friendly labels
  // (data_retention_days -> retention period).
  await expect(page.getByText('Changed: name, retention period')).toBeVisible()
})

test('membership changes render with the affected member and role changes', async ({
  page,
}) => {
  // Membership rows have no transcription, so serve a dedicated feed for them.
  await routeAuditLog(page, {
    items: membershipEntries,
    total_count: membershipEntries.length,
    page: 1,
    page_size: 50,
    total_pages: 1,
  })
  await page.goto('/users/me/audit-log')

  // Add/remove member map to Created/Deleted verbs.
  await expect(page.getByText('Created', { exact: true })).toBeVisible()
  await expect(page.getByText('Deleted', { exact: true })).toBeVisible()

  // Every membership row shows "Membership" in the Content column, with the
  // affected member's email on a secondary line beneath it.
  await expect(page.getByRole('cell', { name: 'Membership' })).toHaveCount(4)
  await expect(page.getByText('alex.member@department.gov.uk')).toHaveCount(4)

  // Role grant/revoke render as friendly "Role granted/removed: ..." lines
  // (file_admin -> file admin, permissions_admin -> permissions admin).
  await expect(page.getByText('Role granted: file admin')).toBeVisible()
  await expect(page.getByText('Role removed: permissions admin')).toBeVisible()
})

test('content creation renders as "Created" with the resource and meeting title', async ({
  page,
}) => {
  await routeAuditLog(page, {
    items: contentCreateEntries,
    total_count: contentCreateEntries.length,
    page: 1,
    page_size: 50,
    total_pages: 1,
  })
  await page.goto('/users/me/audit-log')

  // Both creates render with the "Created" verb.
  await expect(page.getByText('Created', { exact: true })).toHaveCount(2)

  // A meeting create shows "Meeting" in the Content column; the extra-summary
  // create shows "Summary"; both carry the meeting title as the subheading.
  await expect(
    page.getByRole('cell', { name: 'Meeting Budget Planning Session' })
  ).toBeVisible()
  await expect(
    page.getByRole('cell', { name: 'Summary Budget Planning Session' })
  ).toBeVisible()
})

test('long content is truncated with the full value kept in a title tooltip', async ({
  page,
}) => {
  await page.goto('/users/me/audit-log')

  // Truncated cells/lines carry a title attribute holding the untruncated text,
  // so overflow can ellipsis without losing the content (or breaking layout).
  // Subheadings keep their label prefix in the title (e.g. "Reason: ...").
  await expect(
    page.locator('[title="Reason: Investigating a complaint"]')
  ).toBeVisible()
  await expect(
    page.locator('[title="Weekly Student Success Meeting"]')
  ).toBeVisible()
  await expect(page.locator('[title="Sam Jones (Admin)"]')).toBeVisible()
})
