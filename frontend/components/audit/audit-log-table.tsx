import { AuditLogEntry } from '@/lib/client/types.gen'
import { AuditLogRow } from './audit-log-row'

export function AuditLogTable({
  items,
  showMeeting = true,
}: {
  items: AuditLogEntry[]
  showMeeting?: boolean
}) {
  if (items.length === 0) {
    return <p className="govuk-body">No activity recorded</p>
  }

  return (
    <table className="govuk-table w-full table-fixed">
      <thead className="govuk-table__head">
        <tr className="govuk-table__row">
          <th scope="col" className="govuk-table__header w-[12ch]">
            Date
          </th>
          <th scope="col" className="govuk-table__header">
            Event
          </th>
          <th scope="col" className="govuk-table__header w-[14ch]">
            Content
          </th>
          <th scope="col" className="govuk-table__header">
            Who
          </th>
          {showMeeting && (
            <th scope="col" className="govuk-table__header">
              Meeting
            </th>
          )}
        </tr>
      </thead>
      <tbody className="govuk-table__body">
        {items.map((entry) => (
          <AuditLogRow key={entry.id} entry={entry} showMeeting={showMeeting} />
        ))}
      </tbody>
    </table>
  )
}
