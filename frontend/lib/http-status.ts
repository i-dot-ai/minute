/**
 * The HTTP status stamped onto a thrown SDK error by the error interceptor in
 * TanstackQueryProvider. The generated SDK throws the parsed response body
 * (which has no status), so the interceptor annotates it with ``__status``.
 */
export function httpStatusOf(error: unknown): number | undefined {
  if (error && typeof error === 'object') {
    const status = (error as { __status?: unknown }).__status
    if (typeof status === 'number') {
      return status
    }
  }
  return undefined
}
