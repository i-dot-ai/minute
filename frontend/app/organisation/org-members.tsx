'use client'

// import { MemberRolesDialog } from './member-roles-dialog'
// import { RolePill } from './role-pill'
import { listOrgMembersOrganisationsOrgIdMembersGetOptions } from '@/lib/client/@tanstack/react-query.gen'
import type { OrgMember } from '@/lib/client/types.gen'
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { Loader2, Search } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import Link from 'next/link'
import { usePathname, useRouter, useSearchParams } from 'next/navigation'
import { RemoveMembersDialog } from '@/app/organisation/remove-members-dialog'
import { MemberRolesDialog } from './member-roles-dialog'
import { AddMemberDialog } from './add-member-dialog'

const PAGE_SIZE = 20

type MemberFilter = 'all' | 'admins'

function parseFilterBy(searchParams: URLSearchParams): MemberFilter {
  const filterBy = searchParams.get('filterBy')
  if (filterBy === 'admins') return filterBy
  return 'all'
}

function buildQueryString({
  page,
  filterBy,
  search,
}: {
  page?: number
  filterBy?: MemberFilter
  search?: string
}): string {
  const params = new URLSearchParams()
  if (page && page > 1) params.set('page', String(page))
  if (filterBy && filterBy !== 'all') params.set('filterBy', filterBy)
  if (search) params.set('search', search)
  const qs = params.toString()
  return qs ? `?${qs}` : ''
}

function getPageNumbers(currentPage: number, totalPages: number): number[] {
  const pages: number[] = []
  const maxPagesToShow = 5
  let startPage = Math.max(1, currentPage - Math.floor(maxPagesToShow / 2))
  const endPage = Math.min(totalPages, startPage + maxPagesToShow - 1)

  if (endPage - startPage + 1 < maxPagesToShow) {
    startPage = Math.max(1, endPage - maxPagesToShow + 1)
  }

  for (let i = startPage; i <= endPage; i++) {
    pages.push(i)
  }
  return pages
}

export const OrgMembers = ({ orgId }: { orgId: string }) => {
  const [editing, setEditing] = useState<OrgMember | null>(null)

  const pathname = usePathname()
  const searchParams = useSearchParams()
  const router = useRouter()
  const currentPage = Number(searchParams.get('page')) || 1
  const filterBy = parseFilterBy(searchParams)
  const search = searchParams.get('search') ?? ''
  const [searchInput, setSearchInput] = useState(search)

  const [selectedIds, setSelectedIds] = useState<Set<string>>(new Set())
  const [removing, setRemoving] = useState<OrgMember[] | null>(null)
  const [adding, setAdding] = useState(false)
  const selectAllRef = useRef<HTMLInputElement>(null)

  const { data: membersPage, isLoading } = useQuery({
    ...listOrgMembersOrganisationsOrgIdMembersGetOptions({
      path: { org_id: orgId },
      query: {
        page: currentPage,
        page_size: PAGE_SIZE,
        filter_by: filterBy === 'admins' ? 'admins' : undefined,
        search: search || undefined,
      },
    }),
    // Keep the previous page/search results on screen while the new key
    // loads, so the table (and search input focus) is never torn down -
    // same as use-transcriptions.
    placeholderData: keepPreviousData,
    retry: false,
  })
  const members = membersPage?.members ?? []
  const totalCount = membersPage?.total_count ?? 0
  const totalPages = membersPage?.total_pages ?? 1

  const pageKeys = members.map((m) => m.user_id)
  const allOnPageSelected =
    pageKeys.length > 0 && pageKeys.every((k) => selectedIds.has(k))
  const someOnPageSelected = pageKeys.some((k) => selectedIds.has(k))

  useEffect(() => {
    if (selectAllRef.current) {
      selectAllRef.current.indeterminate =
        someOnPageSelected && !allOnPageSelected
    }
  }, [someOnPageSelected, allOnPageSelected])

  useEffect(() => {
    setSelectedIds(new Set())
  }, [currentPage, filterBy, search])

  useEffect(() => {
    setSearchInput(search)
  }, [search])

  // Update the URL 300ms after typing stops, like the transcriptions search.
  useEffect(() => {
    if (searchInput.trim() === search) return
    const timer = setTimeout(() => {
      router.replace(
        pathname + buildQueryString({ filterBy, search: searchInput.trim() })
      )
    }, 300)
    return () => clearTimeout(timer)
  }, [searchInput, search, filterBy, pathname, router])

  const handleSearchSubmit = (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault()
    router.replace(
      pathname + buildQueryString({ filterBy, search: searchInput.trim() })
    )
  }

  if (currentPage > totalPages) {
    router.replace(pathname + buildQueryString({ page: totalPages, filterBy }))
  }

  const toggleOne = (key: string, checked: boolean) => {
    setSelectedIds((prev) => {
      const next = new Set(prev)
      if (checked) {
        next.add(key)
      } else {
        next.delete(key)
      }
      return next
    })
  }

  const toggleAllOnPage = () => {
    setSelectedIds((prev) => {
      const next = new Set(prev)
      if (allOnPageSelected) {
        pageKeys.forEach((key) => next.delete(key))
      } else {
        pageKeys.forEach((key) => next.add(key))
      }
      return next
    })
  }

  if (isLoading) {
    return (
      <p className="govuk-body">
        <Loader2 className="animate-spin" /> Loading members
      </p>
    )
  }

  const editingMember = editing
    ? (members.find((m) => m.user_id === editing.user_id) ?? null)
    : null

  const startNumber = (currentPage - 1) * PAGE_SIZE + 1
  const endNumber = Math.min(currentPage * PAGE_SIZE, totalCount)
  const selectedCount = selectedIds.size

  return (
    <>
      <div className="govuk-grid-row">
        <div className="govuk-grid-column-full">
          <h2 className="govuk-heading-m">Members</h2>
        </div>
      </div>
      <div className="govuk-grid-row govuk-!-margin-bottom-7 govuk-!-margin-top-2">
        <div className="govuk-grid-column-one-half-from-desktop">
          <form
            role="search"
            className="govuk-form-group govuk-!-margin-bottom-0 relative"
            onSubmit={handleSearchSubmit}
          >
            <Search
              className="pointer-events-none absolute top-1/2 left-3 size-5 -translate-y-1/2 text-(--govuk-text-colour)"
              aria-hidden="true"
            />
            <input
              id="search-members"
              name="search-members"
              aria-label="Search members by email"
              type="search"
              className="govuk-input govuk-input--subtle !pl-10"
              placeholder="Search members by email"
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
            />
          </form>
        </div>
        <div className="govuk-grid-column-one-half-from-desktop">
          <button
            type="button"
            className="govuk-button govuk-!-margin-bottom-0"
            onClick={() => setAdding(true)}
          >
            Add member
          </button>
        </div>
      </div>
      <div className="govuk-!-margin-bottom-1 flex items-center justify-between">
        <div className="flex flex-1 items-center gap-2">
          <div
            className="govuk-checkboxes govuk-checkboxes--small govuk-checkboxes--subtle relative flex"
            data-module="govuk-checkboxes"
          >
            <input
              ref={selectAllRef}
              className="govuk-checkboxes__input"
              id="select-all-members"
              name="select-all-members"
              type="checkbox"
              checked={allOnPageSelected}
              onChange={toggleAllOnPage}
              disabled={members.length === 0}
            />
            <label
              className="govuk-label govuk-checkboxes__label ml-3 whitespace-nowrap"
              htmlFor="select-all-members"
            >
              Select all
            </label>
          </div>
          {selectedCount > 0 && (
            <div className="govuk-button-group govuk-!-margin-bottom-0">
              <button
                type="button"
                className="govuk-link link--warning govuk-!-margin-0"
                onClick={() =>
                  setRemoving(members.filter((m) => selectedIds.has(m.user_id)))
                }
              >
                Remove {selectedCount} selected
              </button>
            </div>
          )}
        </div>
        <span className="govuk-visually-hidden" aria-live="polite">
          {selectedCount > 0 ? `${selectedCount} members selected` : ''}
        </span>
        <p className="govuk-body govuk-!-margin-bottom-0 flex-1" role="status">
          {totalCount > 0 ? (
            <>
              Showing {startNumber} to {endNumber} of {totalCount}
              {search && (
                <span className="govuk-visually-hidden">
                  {` results for “${search}”`}
                </span>
              )}
            </>
          ) : (
            <>Showing 0 of 0 members</>
          )}
        </p>
        <div className="ml-4 shrink-0">
          <MembersFilter
            filterBy={filterBy}
            handleFilterChange={(e) =>
              router.replace(
                pathname +
                  buildQueryString({
                    filterBy: e.target.value as MemberFilter,
                  })
              )
            }
          />
        </div>
      </div>
      {totalCount === 0 ? (
        <div className="govuk-!-margin-top-4">
          {search ? (
            <>
              <p className="govuk-body">
                No members found for <strong>{search}</strong>
              </p>
            </>
          ) : filterBy !== 'all' ? (
            <>
              <p className="govuk-body">No members match that filter</p>
              <p className="govuk-body">
                Change or clear the filter to see the full list
              </p>
              <button
                type="button"
                className="govuk-button govuk-button--secondary"
                onClick={() => router.replace(pathname + buildQueryString({}))}
              >
                Clear filter
              </button>
            </>
          ) : (
            <p className="govuk-body">No members found</p>
          )}
        </div>
      ) : (
        <>
          <table
            className="govuk-table govuk-table--subtle"
            aria-label="organisation-members"
          >
            <thead className="govuk-table__head">
              <tr className="govuk-table__row">
                <th scope="col" className="govuk-table__header">
                  Select
                </th>
                <th scope="col" className="govuk-table__header">
                  Email
                </th>
                <th scope="col" className="govuk-table__header">
                  Roles
                </th>
                <th scope="col" className="govuk-table__header">
                  Actions
                </th>
              </tr>
            </thead>
            <tbody className="govuk-table__body">
              {members.map((member) => {
                const isAdmin = member.roles.includes('permissions_admin')
                return (
                  <tr
                    className="govuk-table__row hover:bg-[#f4f8fb] has-[:checked]:bg-[#f4f8fb]"
                    key={member.user_id}
                  >
                    <td className="govuk-table__cell govuk-!-padding-top-1 govuk-!-padding-bottom-1">
                      <div className="govuk-!-padding-left-1 flex items-center gap-2">
                        <div
                          className="govuk-checkboxes govuk-checkboxes--small govuk-checkboxes--subtle relative flex"
                          data-module="govuk-checkboxes"
                        >
                          <input
                            className="govuk-checkboxes__input"
                            id={`member-${member.user_id}`}
                            name={`member-${member.user_id}`}
                            type="checkbox"
                            value={member.user_id}
                            checked={selectedIds.has(member.user_id)}
                            onChange={(e) =>
                              toggleOne(member.user_id, e.target.checked)
                            }
                          />
                          <label
                            className="govuk-label govuk-checkboxes__label govuk-!-padding-0"
                            htmlFor={`member-${member.user_id}`}
                          >
                            <span className="govuk-visually-hidden">
                              Select {member.email}
                            </span>
                          </label>
                        </div>
                      </div>
                    </td>
                    <td className="govuk-table__cell w-full break-all">
                      {search && member.email_match ? (
                        <>
                          {member.email.slice(0, member.email_match.start)}
                          <strong>
                            {member.email.slice(
                              member.email_match.start,
                              member.email_match.end
                            )}
                          </strong>
                          {member.email.slice(member.email_match.end)}
                        </>
                      ) : (
                        member.email
                      )}
                    </td>
                    <td className="govuk-table__cell govuk-!-padding-right-2 whitespace-nowrap">
                      <div className="flex gap-2">
                        {isAdmin && (
                          <span className="govuk-tag govuk-tag--grey">
                            Admin
                          </span>
                        )}
                      </div>
                    </td>
                    <td className="govuk-table__cell whitespace-nowrap">
                      <button
                        type="button"
                        aria-label={`Change role for ${member.email}`}
                        className="govuk-link govuk-link--no-visited-state govuk-link--no-underline govuk-!-font-size-16 text-(--govuk-link-colour)"
                        onClick={() => setEditing(member)}
                      >
                        {isAdmin ? 'Remove admin' : 'Make admin'}
                        <span className="govuk-visually-hidden">
                          for {member.email}
                        </span>
                      </button>
                      <button
                        type="button"
                        aria-label={`Remove ${member.email}`}
                        className="govuk-link govuk-link--no-visited-state govuk-link--no-underline link--warning govuk-!-margin-left-2 govuk-!-font-size-16"
                        onClick={() => setRemoving([member])}
                      >
                        Remove member
                        <span className="govuk-visually-hidden">
                          {member.email}
                        </span>
                      </button>
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
          {totalPages > 1 && (
            <nav
              className="govuk-pagination flex justify-center"
              aria-label="Pagination"
            >
              {currentPage > 1 && (
                <div className="govuk-pagination__prev">
                  <Link
                    className="govuk-link govuk-pagination__link"
                    href={
                      pathname +
                      buildQueryString({ page: currentPage - 1, filterBy })
                    }
                    rel="prev"
                  >
                    <svg
                      className="govuk-pagination__icon govuk-pagination__icon--prev"
                      xmlns="http://www.w3.org/2000/svg"
                      height="13"
                      width="15"
                      aria-hidden="true"
                      focusable="false"
                      viewBox="0 0 15 13"
                    >
                      <path d="m6.5938-0.0078125-6.7266 6.7266 6.7441 6.4062 1.377-1.449-4.1856-3.9768h12.896v-2h-12.984l4.2931-4.293-1.414-1.414z"></path>
                    </svg>
                    <span className="govuk-pagination__link-title">
                      Previous
                      <span className="govuk-visually-hidden"> page</span>
                    </span>
                  </Link>
                </div>
              )}
              <ul className="govuk-pagination__list">
                {getPageNumbers(currentPage, totalPages).map((page) => (
                  <li
                    key={page}
                    className={`govuk-pagination__item ${page === currentPage ? 'govuk-pagination__item--current' : ''}`}
                  >
                    <Link
                      className="govuk-link govuk-pagination__link"
                      href={pathname + buildQueryString({ page, filterBy })}
                      aria-label={`Page ${page}`}
                    >
                      {page}
                    </Link>
                  </li>
                ))}
              </ul>
              {currentPage < totalPages && (
                <div className="govuk-pagination__next">
                  <Link
                    className="govuk-link govuk-pagination__link"
                    href={
                      pathname +
                      buildQueryString({ page: currentPage + 1, filterBy })
                    }
                    rel="next"
                  >
                    <span className="govuk-pagination__link-title">
                      Next
                      <span className="govuk-visually-hidden"> page</span>
                    </span>
                    <svg
                      className="govuk-pagination__icon govuk-pagination__icon--next"
                      xmlns="http://www.w3.org/2000/svg"
                      height="13"
                      width="15"
                      aria-hidden="true"
                      focusable="false"
                      viewBox="0 0 15 13"
                    >
                      <path d="m8.107-0.0078125-1.4136 1.414 4.2926 4.293h-12.986v2h12.896l-4.1855 3.9766 1.377 1.4492 6.7441-6.7246-6.7266z"></path>
                    </svg>
                  </Link>
                </div>
              )}
            </nav>
          )}
        </>
      )}

      <AddMemberDialog open={adding} onOpenChange={setAdding} orgId={orgId} />

      <RemoveMembersDialog
        open={!!removing}
        setOpen={(next) => {
          if (!next) setRemoving(null)
        }}
        orgId={orgId}
        members={removing ?? []}
        onRemoved={() => setSelectedIds(new Set())}
      />

      {editingMember && (
        <MemberRolesDialog
          open
          onOpenChange={(next) => {
            if (!next) setEditing(null)
          }}
          orgId={orgId}
          member={editingMember}
        />
      )}
    </>
  )
}

const MembersFilter = ({
  filterBy,
  handleFilterChange,
}: {
  filterBy: MemberFilter
  handleFilterChange: (e: React.ChangeEvent<HTMLSelectElement>) => void
}) => {
  return (
    <div className="govuk-form-group govuk-!-margin-bottom-0 flex items-center gap-2">
      <label className="govuk-label" htmlFor="filter-members">
        Filter by
      </label>
      <select
        className="govuk-select govuk-select--subtle"
        id="filter-members"
        name="filter-members"
        value={filterBy}
        onChange={handleFilterChange}
      >
        <option value="all">All</option>
        <option value="admins">Admins</option>
      </select>
    </div>
  )
}
