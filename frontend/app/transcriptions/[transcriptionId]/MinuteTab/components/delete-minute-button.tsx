'use client'

import {
  AlertDialog,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from '@/components/ui/alert-dialog'
import { MinuteListItem } from '@/lib/client'
import {
  deleteMinuteMinutesMinuteIdDeleteMutation,
  listMinutesForTranscriptionTranscriptionTranscriptionIdMinutesGetQueryKey,
} from '@/lib/client/@tanstack/react-query.gen'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useRouter } from 'next/navigation'
import posthog from 'posthog-js'
import { useRef, useState } from 'react'

export function DeleteMinuteButton({
  minute,
  transcriptionId,
  disabled,
}: {
  minute: MinuteListItem
  transcriptionId: string
  disabled?: boolean
}) {
  const [open, setOpen] = useState(false)
  const queryClient = useQueryClient()
  const router = useRouter()
  const confirmedRef = useRef(false)
  const { mutate: deleteMinute, isPending } = useMutation({
    ...deleteMinuteMinutesMinuteIdDeleteMutation(),
    onSuccess() {
      queryClient.invalidateQueries({
        queryKey:
          listMinutesForTranscriptionTranscriptionTranscriptionIdMinutesGetQueryKey(
            {
              path: { transcription_id: transcriptionId },
            }
          ),
      })
      posthog.capture('deleted_minute', { minuteId: minute.id })
      setOpen(false)
      router.push(`/transcriptions/${transcriptionId}`)
    },
  })

  const handleOpenChange = (next: boolean) => {
    if (!next && !confirmedRef.current) {
      posthog.capture('delete_modal_cancelled', {
        entity_type: 'minute',
        bulk: false,
      })
    }
    confirmedRef.current = false
    setOpen(next)
  }

  return (
    <>
      <button
        type="button"
        className="govuk-link link--warning govuk-!-font-size-16"
        onClick={() => setOpen(true)}
        disabled={disabled}
      >
        Delete <span className="sm:sr-only xl:not-sr-only">summary</span>
      </button>
      <AlertDialog open={open} onOpenChange={handleOpenChange}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle className="govuk-heading-l">
              Delete this summary?
            </AlertDialogTitle>
          </AlertDialogHeader>
          <p className="govuk-body">
            <span className="govuk-!-font-weight-bold">
              {minute.template_name}
            </span>{' '}
            -{' '}
            {new Date(minute.updated_datetime).toLocaleDateString('en-GB', {
              day: 'numeric',
              month: 'short',
              year: 'numeric',
            })}
          </p>
          <p className="govuk-body">
            Only this summary is removed. The recording, its transcript and any
            other summaries stay.
          </p>
          <p className="govuk-body">This cannot be undone.</p>

          <AlertDialogFooter className="govuk-button-group sm:justify-end">
            <AlertDialogCancel asChild>
              <button
                type="button"
                className="govuk-button govuk-button--secondary !no-underline"
                disabled={isPending}
              >
                Cancel
              </button>
            </AlertDialogCancel>
            <button
              type="button"
              className="govuk-button govuk-button--warning"
              disabled={isPending}
              onClick={() => {
                confirmedRef.current = true
                deleteMinute({ path: { minute_id: minute.id! } })
              }}
            >
              Delete summary
            </button>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </>
  )
}
