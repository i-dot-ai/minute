import type { Page } from '@playwright/test'
import type {
  MyOrg,
  OrgMember,
  OrgMembersResponse,
  PaginatedOrgMembersResponse,
  Permission,
  RoleName,
} from '@/lib/client/types.gen'
import { usersMe } from '../../mocked-responses/users.me'
import { json } from './general'

export type OrgPersona = 'admin' | 'member' | 'none'

export const ORG_ID = '11111111-2222-4333-8444-555555555555'

// Caller is first so the UI always surfaces a stable row to assert against.
const MEMBER_EMAILS = [
  usersMe.email,
  ...Array.from(
    { length: 24 },
    (_, i) => `member-${String(i + 1).padStart(2, '0')}@domain.gov.uk`
  ),
]

// Test hook: emails containing "unknown" simulate an account that has never
// signed in, which the backend rejects with 404 User not found.
const isUnknownUser = (email: string): boolean =>
  email.toLowerCase().includes('unknown')

export async function routeOrganisations(
  page: Page,
  persona: OrgPersona = 'admin'
): Promise<void> {
  const org = {
    id: ORG_ID,
    name: 'Test Organisation',
    is_active: true,
    data_retention_days: null as number | null,
  }

  // Caller first, sorted by email to mirror the backend contract.
  const members: OrgMember[] = MEMBER_EMAILS.map((email, index) => ({
    user_id:
      index === 0 ? usersMe.id : `member-${String(index).padStart(2, '0')}`,
    email,
    is_active: true,
    roles: (index === 0
      ? ['member', 'permissions_admin']
      : index % 10 === 0
        ? ['permissions_admin']
        : ['member']) as RoleName[],
  })).sort((a, b) => a.email.toLowerCase().localeCompare(b.email.toLowerCase()))

  const activeAdminCount = () =>
    members.filter((m) => m.is_active && m.roles.includes('permissions_admin'))
      .length

  // Sorted, active-only, honouring the server-side query contract, with the
  // email_match offsets the UI highlights from.
  const membersResponse = (
    params: URLSearchParams
  ): PaginatedOrgMembersResponse => {
    const search = params.get('search')?.trim().toLowerCase() ?? ''
    const filterBy = params.get('filter_by')
    const page = Number(params.get('page')) || 1
    const pageSize = Number(params.get('page_size')) || 20

    let list = members.filter((m) => m.is_active)
    if (filterBy === 'admins') {
      list = list.filter((m) => m.roles.includes('permissions_admin'))
    }
    if (search) {
      list = list.flatMap((m) => {
        const idx = m.email.toLowerCase().indexOf(search)
        return idx >= 0
          ? [{ ...m, email_match: { start: idx, end: idx + search.length } }]
          : []
      })
    }

    // The backend orders by lower(email) before slicing.
    list = [...list].sort((a, b) =>
      a.email.toLowerCase().localeCompare(b.email.toLowerCase())
    )

    return {
      org_id: ORG_ID,
      members: list.slice((page - 1) * pageSize, page * pageSize),
      total_count: list.length,
      page,
      page_size: pageSize,
      total_pages: Math.ceil(list.length / pageSize) || 1,
    }
  }

  await page.route('**/api/proxy/users/me/organisations', (route) => {
    if (route.request().method() !== 'GET') return route.fallback()
    if (persona === 'none') return route.fulfill(json(200, { orgs: [] }))
    const myOrg: MyOrg = {
      ...org,
      roles:
        persona === 'admin'
          ? (['member', 'permissions_admin'] as RoleName[])
          : (['member'] as RoleName[]),
      my_permissions:
        persona === 'admin'
          ? (['file.create', 'membership.manage'] as Permission[])
          : (['file.create'] as Permission[]),
    }
    return route.fulfill(json(200, { orgs: [myOrg] }))
  })

  await page.route('**/api/proxy/organisations/**', (route) => {
    const url = new URL(route.request().url())
    const path = url.pathname.replace('/api/proxy', '')
    const method = route.request().method()
    const base = `/organisations/${ORG_ID}`

    if (method === 'PATCH' && path === base) {
      const body = route.request().postDataJSON() as {
        name?: string | null
        data_retention_days?: number | null
      }
      if (body.name !== undefined && body.name !== null) org.name = body.name
      if (body.data_retention_days !== undefined) {
        org.data_retention_days = body.data_retention_days
      }
      return route.fulfill(json(200, { ...org }))
    }

    if (path === `${base}/members` && method === 'GET') {
      return route.fulfill(json(200, membersResponse(url.searchParams)))
    }

    if (path === `${base}/members` && method === 'POST') {
      const body = route.request().postDataJSON() as { email: string }
      const email = body.email.trim().toLowerCase()
      if (isUnknownUser(email)) {
        return route.fulfill(json(404, { detail: 'User not found' }))
      }
      if (!members.some((m) => m.email.toLowerCase() === email)) {
        members.push({
          user_id: crypto.randomUUID(),
          email: body.email.trim(),
          is_active: true,
          roles: [],
        })
      }
      return route.fulfill(json(201, { org_id: ORG_ID, members }))
    }

    const memberMatch = path.match(
      new RegExp(`^${base}/members/([^/]+)(?:/roles(/[^/]+)?)?$`)
    )
    if (memberMatch) {
      const member = members.find(
        (m) => m.user_id === memberMatch[1] && m.is_active
      )
      if (!member) return route.fulfill(json(404, { detail: 'Not found' }))

      const roleName = memberMatch[2]?.slice(1) as RoleName | undefined
      if (roleName === undefined && method === 'DELETE') {
        // Full removal deactivates the membership; the list then omits them.
        if (
          member.roles.includes('permissions_admin') &&
          activeAdminCount() <= 1
        ) {
          return route.fulfill(
            json(409, { detail: 'Cannot remove the last permissions admin' })
          )
        }
        member.is_active = false
        return route.fulfill(json(200, { org_id: ORG_ID, members }))
      }

      if (roleName === undefined && method === 'POST') {
        const body = route.request().postDataJSON() as { roles: RoleName[] }
        member.roles = [...new Set([...member.roles, ...body.roles])]
        return route.fulfill(json(200, { org_id: ORG_ID, members }))
      }

      if (roleName && method === 'DELETE') {
        if (
          roleName === 'permissions_admin' &&
          member.roles.includes('permissions_admin') &&
          activeAdminCount() <= 1
        ) {
          return route.fulfill(
            json(409, { detail: 'Cannot remove the last permissions admin' })
          )
        }
        member.roles = member.roles.filter((r) => r !== roleName)
        return route.fulfill(json(200, { org_id: ORG_ID, members }))
      }
    }

    return route.fallback()
  })
}
