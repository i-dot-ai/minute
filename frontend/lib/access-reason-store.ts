'use client'

/**
 * Holds the access reason a file admin supplies when viewing content they
 * don't own. Scoped to a single "active" transcription at a time, kept in
 * memory only and never persisted.
 *
 * The request interceptor in TanstackQueryProvider attaches the reason to
 * audited content requests.
 */

type ActiveReason = { transcriptionId: string; reason: string }

let active: ActiveReason | null = null
const listeners = new Set<() => void>()

export function getActiveReason(): ActiveReason | null {
  return active
}

export function getReasonFor(transcriptionId: string): string | undefined {
  return active?.transcriptionId === transcriptionId ? active.reason : undefined
}

export function setActiveReason(transcriptionId: string, reason: string): void {
  active = { transcriptionId, reason }
  listeners.forEach((fn) => fn())
}

export function clearActiveReason(): void {
  if (active !== null) {
    active = null
    listeners.forEach((fn) => fn())
  }
}

export function shouldAttachReason(
  path: Record<string, unknown> | undefined,
  url: string
): boolean {
  if (active === null) {
    return false
  }

  const txId = path?.transcription_id
  if (typeof txId === 'string') {
    return txId === active.transcriptionId
  }
  // Minute / minute-version / recording content routes (no transcription_id in
  // the path, but linked to transaction_id), attach while a reason is active.
  return /\/(minutes|minute_versions)\//.test(url)
}

export function subscribeReason(fn: () => void): () => void {
  listeners.add(fn)
  return () => listeners.delete(fn)
}
