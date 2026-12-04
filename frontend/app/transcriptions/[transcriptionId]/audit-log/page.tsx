'use client'

import { AuditLogTable } from '@/components/audit/audit-log-table'
import { PaginatedQuery } from '@/components/ui/paginated-query'
import { listTranscriptionAuditLogTranscriptionsTranscriptionIdAuditLogGetOptions } from '@/lib/client/@tanstack/react-query.gen'
import { Suspense, use } from 'react'

export default function TranscriptionAuditLogPage({
  params,
}: {
  params: Promise<{ transcriptionId: string }>
}) {
  const { transcriptionId } = use(params)

  return (
    <div className="govuk-main-wrapper govuk-width-container">
      <div className="govuk-grid-row">
        <div className="govuk-grid-column-full">
          <h1 className="govuk-heading-l govuk-!-margin-bottom-2">Audit log</h1>
          <Suspense>
            <PaginatedQuery
              queryOptions={(pagination) =>
                listTranscriptionAuditLogTranscriptionsTranscriptionIdAuditLogGetOptions(
                  {
                    path: { transcription_id: transcriptionId },
                    query: pagination,
                  }
                )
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
