'use client'

import { AccessReasonForm } from '@/components/audit/access-reason-form'
import { isAccessReasonRequired } from '@/lib/access-reason-error'
import { clearActiveReason, setActiveReason } from '@/lib/access-reason-store'
import { getTranscriptionTranscriptionsTranscriptionIdGetOptions } from '@/lib/client/@tanstack/react-query.gen'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useParams, usePathname, useRouter } from 'next/navigation'
import { ReactNode } from 'react'

/**
 * Gates a transcription's content sub-pages behind the "reason for access
 * required" prompt. When the transcription read returns the reason-403 (a file
 * admin viewing content they don't own without a reason), this shows the reason
 * form instead of the page — so every content sub-page (transcript, summary,
 * index) behaves consistently rather than 404ing. Once a reason is supplied
 * it's attached to subsequent requests (see access-reason-store) and the page
 * loads.
 *
 * The audit-log page is exempt: reading the audit log is not itself reason-
 * gated (an admin can always view it), so it must not be blocked here.
 */
export function AccessReasonGate({ children }: { children: ReactNode }) {
  const { transcriptionId } = useParams<{ transcriptionId: string }>()
  const router = useRouter()
  const pathname = usePathname()
  const queryClient = useQueryClient()

  const onAuditLog = pathname.endsWith('/audit-log')

  const { error } = useQuery({
    ...getTranscriptionTranscriptionsTranscriptionIdGetOptions({
      path: { transcription_id: transcriptionId },
    }),
    enabled: !onAuditLog,
  })

  if (onAuditLog || !isAccessReasonRequired(error)) {
    return <>{children}</>
  }

  return (
    <AccessReasonForm
      onSubmit={(reason) => {
        setActiveReason(transcriptionId, reason)
        queryClient.invalidateQueries()
      }}
      onCancel={() => {
        clearActiveReason()
        router.push('/transcriptions')
      }}
    />
  )
}
