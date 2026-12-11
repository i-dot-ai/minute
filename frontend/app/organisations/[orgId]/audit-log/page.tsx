'use client'

import { AuditLogTable } from '@/components/audit/audit-log-table'
import { PaginatedQuery } from '@/components/ui/paginated-query'
import { listOrgAuditLogOrganisationsOrgIdAuditLogGetOptions } from '@/lib/client/@tanstack/react-query.gen'
import { Suspense, use } from 'react'

export default function OrgAuditLogPage({
  params,
}: {
  params: Promise<{ orgId: string }>
}) {
  const { orgId } = use(params)

  return (
    <div className="govuk-main-wrapper govuk-width-container">
      <div className="govuk-grid-row">
        <div className="govuk-grid-column-full">
          <h1 className="govuk-heading-l govuk-!-margin-bottom-2">Audit log</h1>
          <p className="govuk-body">
            Actions performed by members of your organisation.
          </p>
          <Suspense>
            <PaginatedQuery
              queryOptions={(pagination) =>
                listOrgAuditLogOrganisationsOrgIdAuditLogGetOptions({
                  path: { org_id: orgId },
                  query: pagination,
                })
              }
            >
              {(items) => <AuditLogTable items={items} />}
            </PaginatedQuery>
          </Suspense>
        </div>
      </div>
    </div>
  )
}
