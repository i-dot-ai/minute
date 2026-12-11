'use client'

import {
  AlertDialog,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from '@/components/ui/alert-dialog'
import {
  getRecordingsForTranscriptionTranscriptionsTranscriptionIdRecordingsGetQueryKey,
  getTranscriptionTranscriptionsTranscriptionIdGetQueryKey,
  listMinutesForTranscriptionTranscriptionTranscriptionIdMinutesGetQueryKey,
  listTranscriptionsTranscriptionsGetQueryKey,
} from '@/lib/client/@tanstack/react-query.gen'
import { deleteTranscriptionTranscriptionsTranscriptionIdDelete } from '@/lib/client/sdk.gen'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import posthog from 'posthog-js'
import { Dispatch, SetStateAction, useRef } from 'react'

export const DeleteTranscriptionsDialog = ({
  open,
  setOpen,
  transcriptionIds,
  count,
  onDeleted,
}: {
  open: boolean
  setOpen: Dispatch<SetStateAction<boolean>>
  transcriptionIds: string[]
  count: number
  onDeleted: () => void
}) => {
  const queryClient = useQueryClient()
  const confirmedRef = useRef(false)
  const { mutate: deleteTranscriptions, isPending } = useMutation({
    mutationFn: async (ids: string[]) => {
      await Promise.all(
        ids.map((id) =>
          deleteTranscriptionTranscriptionsTranscriptionIdDelete({
            path: { transcription_id: id },
          })
        )
      )
    },
    onSuccess: (_, ids) => {
      queryClient.invalidateQueries({
        queryKey: listTranscriptionsTranscriptionsGetQueryKey(),
      })
      for (const id of ids) {
        const path = { path: { transcription_id: id } }
        queryClient.removeQueries({
          queryKey:
            getTranscriptionTranscriptionsTranscriptionIdGetQueryKey(path),
        })
        queryClient.removeQueries({
          queryKey:
            listMinutesForTranscriptionTranscriptionTranscriptionIdMinutesGetQueryKey(
              path
            ),
        })
        queryClient.removeQueries({
          queryKey:
            getRecordingsForTranscriptionTranscriptionsTranscriptionIdRecordingsGetQueryKey(
              path
            ),
        })
      }
      posthog.capture('deleted_transcripts_bulk', { count: ids.length })
      setOpen(false)
      onDeleted()
    },
  })

  const handleOpenChange = (next: boolean) => {
    if (!next && !confirmedRef.current) {
      posthog.capture('delete_modal_cancelled', {
        entity_type: 'transcription',
        bulk: true,
        count,
      })
    }
    confirmedRef.current = false
    setOpen(next)
  }

  return (
    <AlertDialog open={open} onOpenChange={handleOpenChange}>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle className="govuk-heading-l">
            Are you sure you want to delete {count}{' '}
            {count === 1 ? 'transcription' : 'transcriptions'}?
          </AlertDialogTitle>
          <AlertDialogDescription className="govuk-body">
            This will permanently delete the selected transcriptions and cannot
            be undone.
          </AlertDialogDescription>
        </AlertDialogHeader>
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
              deleteTranscriptions(transcriptionIds)
            }}
          >
            Delete {count} selected
          </button>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  )
}
