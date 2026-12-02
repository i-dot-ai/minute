import { ResourceType, AccessBasis } from '@/lib/client/types.gen'

const RESOURCE_TYPE_LABELS: Record<ResourceType, string> = {
  transcription: 'Transcription',
  recording: 'Recording',
  minute: 'Summary',
  minute_version: 'Summary version',
}

export const ACCESS_BASIS_LABELS: Record<AccessBasis, string> = {
  own: 'Owner',
  any: 'Admin',
}

export function resourceLabel(
  resourceType: ResourceType | null | undefined
): string {
  return resourceType ? RESOURCE_TYPE_LABELS[resourceType] : '—'
}
