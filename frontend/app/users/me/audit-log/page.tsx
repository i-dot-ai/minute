'use client'

import { AuditLogTable } from '@/components/audit/audit-log-table'
import { PaginatedQuery } from '@/components/ui/paginated-query'
import { listUserAuditLogUsersMeAuditLogGetOptions } from '@/lib/client/@tanstack/react-query.gen'
import { Suspense } from 'react'

export default function UserAuditLogPage() {
  return (
    <div className="govuk-main-wrapper govuk-width-container">
      <div className="govuk-grid-row">
        <div className="govuk-grid-column-full">
          <h1 className="govuk-heading-l govuk-!-margin-bottom-2">Activity</h1>
          <p className="govuk-body">Actions you have performed in Minute.</p>
          <Suspense>
            <PaginatedQuery
              queryOptions={(pagination) =>
                listUserAuditLogUsersMeAuditLogGetOptions({ query: pagination })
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
