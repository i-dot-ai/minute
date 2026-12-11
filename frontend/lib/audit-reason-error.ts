export type AuditReasonScope = {
  type: string
  id: string
  orgId: string
  action: string
  message: string
}

type AuditReasonRequiredErrorDetail = {
  code?: unknown
  message?: unknown
  scope?: unknown
}

function auditReasonDetail(
  error: unknown
): AuditReasonRequiredErrorDetail | null {
  if (!error || typeof error !== 'object') {
    return null
  }
  const detail = (error as { detail?: unknown }).detail
  if (typeof detail !== 'object' || detail === null) {
    return null
  }
  return detail as AuditReasonRequiredErrorDetail
}

export function parseAuditReasonRequiredError(
  error: unknown
): { scope: AuditReasonScope } | null {
  const detail = auditReasonDetail(error)
  if (detail?.code !== 'audit_reason_required') {
    return null
  }

  const { type, id, org_id, action } = detail?.scope as Record<string, unknown>
  const { message } = detail
  if (
    typeof type !== 'string' ||
    typeof id !== 'string' ||
    typeof org_id !== 'string' ||
    typeof action !== 'string' ||
    typeof message !== 'string'
  ) {
    return null
  }
  const scope = {
    type,
    id,
    orgId: org_id,
    action,
    message,
  }
  return { scope }
}
