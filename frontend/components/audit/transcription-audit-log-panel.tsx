'use client'

import { AuditLogTable } from '@/components/audit/audit-log-table'
import { listTranscriptionAuditLogTranscriptionsTranscriptionIdAuditLogGetOptions } from '@/lib/client/@tanstack/react-query.gen'
import { useQuery } from '@tanstack/react-query'

export function TranscriptionAuditLogPanel({
  transcriptionId,
}: {
  transcriptionId: string
}) {
  const { data, isLoading, isError } = useQuery({
    ...listTranscriptionAuditLogTranscriptionsTranscriptionIdAuditLogGetOptions(
      {
        path: { transcription_id: transcriptionId },
      }
    ),
  })

  if (isLoading || isError || !data) {
    return null
  }

  return <AuditLogTable items={data.items} />
}
