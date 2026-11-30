'use client'

import { getMyOrganisationsUsersMeOrganisationsGetOptions } from '@/lib/client/@tanstack/react-query.gen'
import { useQuery } from '@tanstack/react-query'
import { notFound } from 'next/navigation'
import { Loader2 } from 'lucide-react'
import Link from 'next/link'
import { OrgMembers } from '@/app/organisation/org-members'

export default function OrganisationPage() {
  const { data: organisations, isLoading } = useQuery({
    ...getMyOrganisationsUsersMeOrganisationsGetOptions(),
  })
  const organisation = organisations?.orgs ? organisations.orgs[0] : null

  if (isLoading) {
    return (
      <div className="govuk-width-container govuk-main-wrapper">
        <div className="govuk-grid-row">
          <div className="govuk-grid-column-full">
            <p className="govuk-body">
              <Loader2 className="animate-spin" /> Loading
            </p>
          </div>
        </div>
      </div>
    )
  }

  if (!organisation?.roles.includes('permissions_admin')) {
    notFound()
  }

  return (
    <>
      <div className="govuk-width-container govuk-main-wrapper">
        <div className="govuk-grid-row">
          <div className="govuk-grid-column-two-thirds-from-desktop">
            <h1 className="govuk-heading-l" id="organisation-settings-title">
              Your organisation
            </h1>
            <ul>
              <li>
                <span className="govuk-tag govuk-tag--grey">Admin</span>
              </li>
            </ul>
            <table
              className="govuk-table govuk-table--subtle govuk-!-margin-top-9"
              aria-labelledby="organisation-settings-title"
            >
              <thead className="govuk-table__head">
                <tr className="govuk-table__row">
                  <th scope="col" className="govuk-table__header">
                    Setting
                  </th>
                  <th scope="col" className="govuk-table__header">
                    Value
                  </th>
                  <th scope="col" className="govuk-table__header">
                    Actions
                  </th>
                </tr>
              </thead>
              <tbody className="govuk-table__body">
                <tr className="govuk-table__row">
                  <th scope="row" className="govuk-table__header align-middle!">
                    Name
                  </th>
                  <td className="govuk-table__cell">{organisation.name}</td>
                  <td className="govuk-table__cell">-</td>
                </tr>
                <tr className="govuk-table__row">
                  <th scope="row" className="govuk-table__header align-middle!">
                    Data retention policy
                  </th>
                  <td className="govuk-table__cell break-all">
                    {organisation.data_retention_days
                      ? organisation.data_retention_days
                      : 'Not set'}
                  </td>
                  <td className="govuk-table__cell">-</td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>
        <div className="govuk-grid-row">
          <div className="govuk-grid-column-full">
            <OrgMembers orgId={organisation.id} />
          </div>
        </div>
      </div>
    </>
  )
}
