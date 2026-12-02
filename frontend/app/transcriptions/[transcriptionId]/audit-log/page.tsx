import { TranscriptionAuditLogPanel } from '@/components/audit/transcription-audit-log-panel'

export default async function TranscriptionAuditLogPage({
  params,
}: {
  params: Promise<{ transcriptionId: string }>
}) {
  const { transcriptionId } = await params

  return (
    <div className="govuk-main-wrapper govuk-width-container">
      <div className="govuk-grid-row">
        <div className="govuk-grid-column-full">
          <h1 className="govuk-heading-l govuk-!-margin-bottom-2">Audit log</h1>
          <TranscriptionAuditLogPanel transcriptionId={transcriptionId} />
        </div>
      </div>
    </div>
  )
}
