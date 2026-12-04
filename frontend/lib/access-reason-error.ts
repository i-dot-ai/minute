export function isAccessReasonRequired(error: unknown): boolean {
  if (!error || typeof error !== 'object') {
    return false
  }
  const detail = (error as { detail?: unknown }).detail
  return (
    typeof detail === 'object' &&
    detail !== null &&
    (detail as { code?: unknown }).code === 'access_reason_required'
  )
}
