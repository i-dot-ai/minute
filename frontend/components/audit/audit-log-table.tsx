import { AuditLogEntry } from '@/lib/client/types.gen'

import { AuditLogItemFullDetails } from './audit-log-item-full-details'
import { resourceLabel } from './shared'

function shortDateTime(value: string): string {
  return new Date(value).toLocaleString('en-US', {
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  })
}

const GRID = 'grid grid-cols-[25px_.5fr_.5fr_1fr_2fr] items-start gap-3'

const AuditLogHeader = () => (
  <div
    className={`${GRID} govuk-body-s govuk-!-margin-bottom-0 govuk-!-font-weight-bold py-2 [border-bottom:1px_solid_#484949]`}
  >
    <span />
    <span>Date</span>
    <span>Event</span>
    <span>Content</span>
    <span>User</span>
  </div>
)

const AuditLogItem = ({ entry }: { entry: AuditLogEntry }) => (
  <details className="govuk-details govuk-!-margin-bottom-0 border-b border-(--govuk-border-colour)">
    <summary className="govuk-details__summary !w-full !max-w-full !px-0 !py-2">
      <span
        className={`${GRID} govuk-body-s govuk-!-margin-bottom-0 w-full text-black`}
      >
        <span />
        <span>{shortDateTime(entry.created_datetime)}</span>
        <span>{entry.event_type}</span>
        <span>{resourceLabel(entry.resource_type)}</span>
        <span className="min-w-0 truncate">{entry.actor_email ?? '—'}</span>
      </span>
    </summary>
    <div className="govuk-details__text !pl-[25px]">
      <AuditLogItemFullDetails entry={entry} />
    </div>
  </details>
)

export function AuditLogTable({ items }: { items: AuditLogEntry[] }) {
  if (items.length === 0) {
    return <p className="govuk-body">No audit events recorded.</p>
  }

  return (
    <div className="govuk-!-padding-bottom-6 w-full">
      <AuditLogHeader />
      {items.map((entry) => (
        <AuditLogItem key={entry.id} entry={entry} />
      ))}
    </div>
  )
}
