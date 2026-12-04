import { ResourceType } from '@/lib/client/types.gen'

const RESOURCE_TYPE_LABELS: Record<ResourceType, string> = {
  transcription: 'Transcription',
  recording: 'Recording',
  minute: 'Summary',
  minute_version: 'Summary version',
}

export function resourceLabel(
  resourceType: ResourceType | null | undefined
): string {
  return resourceType ? RESOURCE_TYPE_LABELS[resourceType] : '—'
}
