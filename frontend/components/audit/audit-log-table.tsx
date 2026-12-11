import { AuditLogEntry } from '@/lib/client/types.gen'
import { AuditLogRow } from './audit-log-row'

export function AuditLogTable({ items }: { items: AuditLogEntry[] }) {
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
          <th scope="col" className="govuk-table__header">
            Who
          </th>
          <th scope="col" className="govuk-table__header">
            Content
          </th>
        </tr>
      </thead>
      <tbody className="govuk-table__body">
        {items.map((entry) => (
          <AuditLogRow key={entry.id} entry={entry} />
        ))}
      </tbody>
    </table>
  )
}
