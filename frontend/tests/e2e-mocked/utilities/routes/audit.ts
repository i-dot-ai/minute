import type { Page, Route } from '@playwright/test'
import type {
  MinuteVersionResponse,
  SingleRecording,
  TranscriptionGetResponse,
} from '@/lib/client/types.gen'
import { json } from './general'

const AUDIT_REASON_MESSAGE =
  'This content belongs to another user, you must provide a justification to view it.'

// The org the gated transcription belongs to; the grant is POSTed under it.
export const AUDIT_GRANT_ORG_ID = '7f1d2c3b-4a5e-6f70-8192-a3b4c5d6e7f8'
const ORG_ID = AUDIT_GRANT_ORG_ID

/** The 403 body the backend returns for reason-gated (any-basis) access. */
function auditReasonRequired(transcriptionId: string) {
  return json(403, {
    detail: {
      code: 'audit_reason_required',
      message: AUDIT_REASON_MESSAGE,
      scope: {
        type: 'transcription',
        id: transcriptionId,
        org_id: ORG_ID,
        action: 'read',
      },
    },
  })
}

/**
 * Routes a transcription and its audited children (recordings, minute versions)
 * as reason-gated. A GET 403s until the client has recorded an access grant via
 * `POST /audit-access-grants`; after that the real payload is served. The grant
 * is tracked in-memory per transcription scope, mirroring the server's
 * persisted grant. Register AFTER mockBackend so these take precedence over the
 * static 200 routes.
 */
export async function routeAuditGatedTranscription(
  page: Page,
  {
    transcription,
    versions,
    recordings,
  }: {
    transcription: TranscriptionGetResponse
    versions: MinuteVersionResponse[]
    recordings: SingleRecording[]
  }
): Promise<void> {
  const transcriptionId = transcription.id
  const gated = auditReasonRequired(transcriptionId)

  // In-memory stand-in for the server-side grant: flipped true once the client
  // POSTs a reason for this transcription scope.
  const granted = new Set<string>()

  const gatedGet = (route: Route, payload: unknown) => {
    if (route.request().method() !== 'GET') return route.fallback()
    return route.fulfill(
      granted.has(transcriptionId) ? json(200, payload) : gated
    )
  }

  await page.route(
    `**/api/proxy/organisations/${ORG_ID}/audit-access-grants`,
    (route) => {
      if (route.request().method() !== 'POST') return route.fallback()
      granted.add(transcriptionId)
      return route.fulfill({ status: 204, body: '' })
    }
  )

  await page.route(`**/api/proxy/transcriptions/${transcriptionId}`, (route) =>
    gatedGet(route, transcription)
  )

  await page.route(
    `**/api/proxy/transcriptions/${transcriptionId}/recordings`,
    (route) => gatedGet(route, recordings)
  )

  await page.route('**/api/proxy/minutes/*/versions', (route) =>
    gatedGet(route, versions)
  )
}
