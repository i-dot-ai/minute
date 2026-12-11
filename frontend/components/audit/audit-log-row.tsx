import {
  AuditLogEntry,
  AuditEventType,
  ResourceType,
} from '@/lib/client/types.gen'

const RESOURCE_TYPE_LABELS: Partial<Record<ResourceType, string>> = {
  transcription: 'Meeting',
  recording: 'Recording',
  minute: 'Summary',
  minute_version: 'Summary',
}

const EVENT_TYPE_VERBS: Record<AuditEventType, string> = {
  view: 'Viewed',
  export: 'Exported',
  exceptional_access_grant: 'Access granted',
  delete: 'Deleted',
  expiry: 'Expired',
  edit: 'Edited',
}

const CHANGED_FIELD_LABELS: Record<string, string> = {
  title: 'title',
  dialogue_entries: 'transcript',
  meeting_datetime: 'meeting date',
}

function resourceLabel(resourceType: ResourceType | null | undefined): string {
  return (resourceType && RESOURCE_TYPE_LABELS[resourceType]) || '—'
}

function eventVerb(eventType: AuditEventType): string {
  return EVENT_TYPE_VERBS[eventType] ?? eventType
}

function changedFieldsLabel(entry: AuditLogEntry): string | null {
  const changed = entry.metadata?.changed_fields
  if (!Array.isArray(changed) || changed.length === 0) return null
  return changed
    .map((f) => CHANGED_FIELD_LABELS[String(f)] ?? String(f))
    .join(', ')
}

function meetingLabel(entry: AuditLogEntry): string {
  return entry.transcription_title ?? '—'
}

function shortDateTime(value: string): string {
  return new Date(value).toLocaleString('en-GB', {
    day: 'numeric',
    month: 'short',
    year: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  })
}

function actorDetails(entry: AuditLogEntry) {
  if (entry.access_basis === 'system') {
    return { name: 'System', email: null }
  }
  const base = entry.actor_display_name ?? entry.actor_email ?? '—'
  const name = entry.access_basis === 'any' ? `${base} (Admin)` : base
  const email = entry.actor_display_name ? entry.actor_email : null
  return { name, email }
}

export function AuditLogRow({
  entry,
  showMeeting = true,
}: {
  entry: AuditLogEntry
  showMeeting?: boolean
}) {
  const { name, email } = actorDetails(entry)
  const dateTime = shortDateTime(entry.created_datetime)
  const event = eventVerb(entry.event_type)
  const resource = resourceLabel(entry.resource_type)
  const changedFields = changedFieldsLabel(entry)

  return (
    <tr key={entry.id} className="govuk-table__row">
      <td className="govuk-table__cell align-top">{dateTime}</td>
      <td className="govuk-table__cell align-top">
        <span className="block truncate" title={event}>
          {event}
        </span>
        {entry.reason && (
          <span
            className="govuk-hint govuk-!-margin-bottom-0 govuk-!-font-size-16 block truncate"
            title={entry.reason}
          >
            Reason: {entry.reason}
          </span>
        )}
        {changedFields && (
          <span
            className="govuk-hint govuk-!-margin-bottom-0 govuk-!-font-size-16 block truncate"
            title={changedFields}
          >
            Changed: {changedFields}
          </span>
        )}
      </td>
      <td className="govuk-table__cell truncate align-top" title={resource}>
        {resource}
      </td>
      <td className="govuk-table__cell align-top">
        <span className="block truncate" title={name}>
          {name}
        </span>
        {email && (
          <span
            className="govuk-hint govuk-!-margin-bottom-0 govuk-!-font-size-16 block truncate"
            title={email}
          >
            {email}
          </span>
        )}
      </td>
      {showMeeting && (
        <td
          className="govuk-table__cell truncate align-top"
          title={meetingLabel(entry)}
        >
          <span
            className={entry.transcription_deleted ? 'line-through' : undefined}
          >
            {meetingLabel(entry)}
          </span>
        </td>
      )}
    </tr>
  )
}
