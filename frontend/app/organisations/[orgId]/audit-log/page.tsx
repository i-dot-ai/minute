import { OrgAuditLogPanel } from '@/components/audit/org-audit-log-panel'

export default async function OrgAuditLogPage({
  params,
}: {
  params: Promise<{ orgId: string }>
}) {
  const { orgId } = await params

  return (
    <div className="govuk-main-wrapper govuk-width-container">
      <div className="govuk-grid-row">
        <div className="govuk-grid-column-full">
          <h1 className="govuk-heading-l govuk-!-margin-bottom-2">Audit log</h1>
          <OrgAuditLogPanel orgId={orgId} />
        </div>
      </div>
    </div>
  )
}
