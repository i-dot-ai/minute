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

const accessLabel = (value: AccessBasis | null): string | null => {
  if (!value) return null
  return `${ACCESS_BASIS_LABELS[value]} (${value})`
}

function detailRows(entry: AuditLogEntry) {
  return [
    ['Date:               ', fullDateTime(entry.created_datetime)],
    ['Event:              ', entry.event_type],
    ['Access:             ', accessLabel(entry.access_basis) ?? '-'],
    ['Resource type:      ', resourceLabel(entry.resource_type)],
    ['Resource ID:        ', entry.resource_id ?? '—'],
    ['Resource owner ID:  ', entry.resource_owner_user_id ?? '—'],
    ['Actor:              ', entry.actor_email ?? '—'],
    ['Actor user ID:      ', entry.actor_user_id ?? '—'],
    ['Reason:             ', entry.reason ?? '—'],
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
