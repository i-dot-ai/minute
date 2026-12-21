import type { Event } from '@sentry/nextjs'

const SEARCH_MATCH_HASH = '#search-match?'

export const transcriptSearchHash = (text: string, questionId?: string) =>
  SEARCH_MATCH_HASH +
  new URLSearchParams(questionId ? { text, question: questionId } : { text })

export const readTranscriptSearchHash = (hash: string) =>
  hash.startsWith(SEARCH_MATCH_HASH)
    ? (new URLSearchParams(hash.slice(SEARCH_MATCH_HASH.length)).get('text') ??
      '')
    : ''

export const readTranscriptQuestionHash = (hash: string) =>
  hash.startsWith(SEARCH_MATCH_HASH)
    ? (new URLSearchParams(hash.slice(SEARCH_MATCH_HASH.length)).get(
        'question'
      ) ?? undefined)
    : undefined

export function redactSearchUrl(value: string): string {
  let url: URL
  try {
    url = new URL(value, 'http://localhost')
  } catch {
    return value
  }
  const search = [
    '/search',
    '/transcriptions/search',
    '/api/proxy/transcriptions/search',
    '/api/external/transcriptions/search',
  ].includes(url.pathname)
  const listSearch =
    url.pathname === '/transcriptions' && url.searchParams.has('q')
  const memberSearch =
    /^(\/api\/(proxy|external))?\/organisations\/[^/]+\/members$|^\/organisation$/.test(
      url.pathname
    ) && url.searchParams.has('search')
  const match = url.hash.startsWith(SEARCH_MATCH_HASH)
  if (!search && !listSearch && !memberSearch && !match) return value
  if (search) url.search = ''
  if (listSearch) url.searchParams.delete('q')
  if (memberSearch) url.searchParams.delete('search')
  if (match) url.hash = ''
  return value.startsWith('/')
    ? `${url.pathname}${url.search}${url.hash}`
    : url.href
}

export function redactSearchTelemetry<T extends Event>(event: T): T {
  const request = event.request
  if (request?.url) {
    const redacted = redactSearchUrl(request.url)
    if (redacted !== request.url) delete request.query_string
    request.url = redacted
  }
  for (const data of [
    request?.headers,
    ...(event.breadcrumbs?.map((breadcrumb) => breadcrumb.data) ?? []),
    ...(event.spans?.map((span) => span.data) ?? []),
  ]) {
    if (!data) continue
    for (const key of [
      'url',
      'from',
      'to',
      'Referer',
      'referer',
      'http.url',
      'http.target',
    ]) {
      if (typeof data[key] === 'string') data[key] = redactSearchUrl(data[key])
    }
  }
  return event
}
