import { AccessBasis, AuditLogEntry } from '@/lib/client/types.gen'

import { resourceLabel } from './shared'

const ACCESS_BASIS_LABELS: Record<AccessBasis, string> = {
  own: 'Owner',
  any: 'Admin',
}

function fullDateTime(value: string): string {
  const d = new Date(value)
  const p = (n: number) => String(n).padStart(2, '0')
  const date = `${d.getFullYear()}/${p(d.getMonth() + 1)}/${p(d.getDate())}`
  const time = `${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}`
  return `${date}, ${time}`
}

function detailRows(entry: AuditLogEntry) {
  const date = fullDateTime(entry.created_datetime)
  const access = `${ACCESS_BASIS_LABELS[entry.access_basis]} (${entry.access_basis})`
  const content = resourceLabel(entry.resource_type)

  return [
    ['Date:         ', date],
    ['Event:        ', entry.event_type],
    ['Access:       ', access],
    ['Content:      ', content],
    ['Reference:    ', entry.resource_id ?? '—'],
    ['User:         ', entry.actor_email],
    ['User ID:      ', entry.actor_user_id ?? '—'],
    ['Subject ID:   ', entry.subject_user_id ?? '—'],
    ['Reason:       ', entry.reason ?? '—'],
  ]
}

export const AuditLogItemFullDetails = ({
  entry,
}: {
  entry: AuditLogEntry
}) => (
  <pre className="bg-[#f3f2f1] p-3 text-sm break-words whitespace-pre-wrap">
    {detailRows(entry).map(([key, value]) => (
      <span key={key}>
        <strong>{key}</strong>
        {value}
        {'\n'}
      </span>
    ))}
  </pre>
)
