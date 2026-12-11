'use client'
import { DownloadButton } from '@/components/download-button'
import { useRenameTranscription } from '@/components/recent-meetings/rename-transcription'
import {
  getRecordingsForTranscriptionTranscriptionsTranscriptionIdRecordingsGetOptions,
  getTranscriptionTranscriptionsTranscriptionIdGetOptions,
  listMinutesForTranscriptionTranscriptionTranscriptionIdMinutesGetOptions,
} from '@/lib/client/@tanstack/react-query.gen'
import { RetryTranscriptionDialog } from '@/components/audio/retry-transcription-dialog'
import {
  getTranscriptionErrorMessage,
  MALWARE_REJECTED_MESSAGE,
  NO_SPEECH_MESSAGE,
} from '@/lib/transcription-error'
import { ProcessingCard } from '@/components/processing-card'
import { useQuery } from '@tanstack/react-query'
import { Loader2, Pencil, Save } from 'lucide-react'
import Link from 'next/link'
import { useRouter, useParams } from 'next/navigation'
import { useEffect, useState } from 'react'

export default function TranscriptionPage() {
  const { transcriptionId } = useParams<{ transcriptionId: string }>()
  const { data: transcription, isLoading } = useQuery({
    ...getTranscriptionTranscriptionsTranscriptionIdGetOptions({
      path: { transcription_id: transcriptionId },
    }),
    refetchInterval: (query) =>
      query.state.data?.status &&
      ['awaiting_start', 'in_progress'].includes(query.state.data.status)
        ? 2000
        : false,
  })
  const router = useRouter()

  const [isRenaming, setIsRenaming] = useState(false)
  const [draftTitle, setDraftTitle] = useState('')
  const { save: saveTitle, isPending: isSavingTitle } = useRenameTranscription({
    id: transcriptionId,
    title: transcription?.title,
    status: transcription?.status ?? 'completed',
  })

  const noSpeech = transcription?.no_speech_detected ?? false
  const rejectedMalware = transcription?.status === 'rejected_malware'
  const minutesEnabled =
    !noSpeech &&
    !!transcription?.status &&
    !['awaiting_start', 'in_progress', 'failed', 'rejected_malware'].includes(
      transcription.status
    )

  const { data: minutes = [], isSuccess: minutesLoaded } = useQuery({
    ...listMinutesForTranscriptionTranscriptionTranscriptionIdMinutesGetOptions(
      {
        path: { transcription_id: transcriptionId },
      }
    ),
    enabled: minutesEnabled,
  })

  const { data: recordings = [], isSuccess: recordingsLoaded } = useQuery({
    ...getRecordingsForTranscriptionTranscriptionsTranscriptionIdRecordingsGetOptions(
      {
        path: { transcription_id: transcriptionId },
      }
    ),
    enabled: transcription?.status === 'failed' || noSpeech,
  })

  useEffect(() => {
    if (minutesEnabled && minutesLoaded) {
      router.replace(
        minutes.length > 0
          ? `/transcriptions/${transcriptionId}/summary/${minutes[0].id}`
          : `/transcriptions/${transcriptionId}/transcript`
      )
    }
  }, [minutesEnabled, minutesLoaded, minutes, router, transcriptionId])

  if (isLoading) {
    return (
      <div className="govuk-!-padding-top-4 govuk-width-container govuk-width-container--with-secondary-nav">
        <div className="flex items-center gap-2">
          <Loader2 className="animate-spin" />
          <p className="govuk-body govuk-!-margin-bottom-0">Loading...</p>
        </div>
      </div>
    )
  }

  if (!transcription) {
    return (
      <div className="govuk-!-padding-top-4 govuk-width-container govuk-width-container--with-secondary-nav">
        <nav className="govuk-breadcrumbs" aria-label="Breadcrumb">
          <ol className="govuk-breadcrumbs__list">
            <li className="govuk-breadcrumbs__list-item">
              <Link href="/transcriptions" className="govuk-breadcrumbs__link">
                Back
              </Link>
            </li>
          </ol>
        </nav>
        <h1 className="govuk-heading-l govuk-!-margin-bottom-2">
          404 - Transcription not found
        </h1>
        <p className="govuk-body">
          The transcription you are looking for does not exist.
        </p>
        <div className="govuk-button-group">
          <Link href="/transcriptions" className="govuk-button">
            Back to transcriptions
          </Link>
        </div>
      </div>
    )
  }

  const date = new Date(transcription.meeting_datetime).toLocaleString(
    'en-GB',
    {
      year: 'numeric',
      month: 'long',
      day: 'numeric',
      hour: '2-digit',
      minute: '2-digit',
    }
  )

  if (
    transcription.status &&
    ['awaiting_start', 'in_progress'].includes(transcription.status)
  ) {
    return (
      <div className="govuk-!-padding-top-4 govuk-width-container govuk-width-container--with-secondary-nav">
        <div className="govuk-grid-row govuk-!-margin-bottom-2">
          <div className="govuk-grid-column-three-quarters">
            <h1 className="govuk-heading-l govuk-!-margin-bottom-2">
              Generating transcript
            </h1>
            <p className="govuk-body">{date}</p>
            <p className="govuk-body">
              The transcription is being processed. Return later to view the
              transcript.
            </p>
            <ProcessingCard
              className="govuk-!-margin-top-5"
              heading="Transcribing"
            />
            <h2 className="govuk-heading-m govuk-!-margin-top-6">Audio</h2>
            <AudioPlayer transcriptionId={transcription.id} />
          </div>
        </div>
      </div>
    )
  }

  if (
    transcription.status === 'failed' &&
    recordingsLoaded &&
    (!recordings || !recordings[0])
  ) {
    return (
      <div className="govuk-main-wrapper govuk-width-container govuk-width-container--with-secondary-nav">
        <div className="govuk-grid-row">
          <div className="govuk-grid-column-two-thirds-from-desktop">
            <h1 className="govuk-heading-l">Empty meeting</h1>
            <p className="govuk-body">{date}</p>
            <p className="govuk-body">
              This meeting is empty. This is likely because it was an old
              meeting which failed and has since been reprocessed. In this case,
              your recording is safe, it has been moved to the newer meeting.
            </p>
            <p className="govuk-body">
              We can&apos;t link directly to it from here, but you should be
              able to find it back in your{' '}
              <Link
                href="/transcriptions"
                className="govuk-link govuk-link--no-visited-state"
              >
                transcriptions list
              </Link>
              .
            </p>
            <p className="govuk-body">
              Following an update to the app, you should not see empty meetings
              like this when reprocessing recordings after 30 September 2026. If
              you are seeing this page for a meeting processed after this date,
              or you can&apos;t find the new meeting in your transcriptions
              list, please{' '}
              <Link
                href="/support"
                className="govuk-link govuk-link--no-visited-state"
              >
                contact us
              </Link>
              .
            </p>
          </div>
        </div>
      </div>
    )
  }

  if (transcription.status == 'failed' || noSpeech || rejectedMalware) {
    return (
      <div>
        <div className="govuk-!-padding-top-4 border-b border-(--govuk-border-colour)">
          <div className="govuk-width-container govuk-width-container--with-secondary-nav">
            <div className="sm:flex sm:justify-between">
              <nav className="govuk-breadcrumbs" aria-label="Breadcrumb">
                <ol className="govuk-breadcrumbs__list">
                  <li className="govuk-breadcrumbs__list-item">
                    <Link
                      href="/transcriptions"
                      className="govuk-breadcrumbs__link"
                    >
                      Back
                    </Link>
                  </li>
                </ol>
              </nav>
              <div className="govuk-button-group transcription-page__actions govuk-!-margin-bottom-0 justify-end">
                <button
                  type="button"
                  className="govuk-button govuk-button--secondary"
                  disabled={isRenaming}
                  onClick={() => {
                    setDraftTitle(transcription.title ?? '')
                    setIsRenaming(true)
                  }}
                >
                  <Pencil className="size-4" /> Rename
                </button>
              </div>
            </div>
          </div>
        </div>
        <div className="govuk-width-container govuk-width-container--with-secondary-nav govuk-main-wrapper">
          <div className="govuk-grid-row govuk-!-margin-bottom-2">
            <div className="govuk-grid-column-two-thirds-from-desktop">
              {!isRenaming && (
                <h1 className="govuk-heading-l govuk-!-margin-bottom-2">
                  {transcription.title ?? 'No title'}
                </h1>
              )}
            </div>
          </div>
          {isRenaming && (
            <form
              className="govuk-form-group"
              onSubmit={(e) => {
                e.preventDefault()
                saveTitle(draftTitle)
                setIsRenaming(false)
              }}
            >
              <h1 className="govuk-label-wrapper">
                <label
                  className="govuk-label govuk-label--m"
                  htmlFor="transcription-title"
                >
                  Transcription title
                </label>
              </h1>
              <input
                id="transcription-title"
                className="govuk-input"
                type="text"
                placeholder="Add title"
                value={draftTitle}
                onChange={(e) => setDraftTitle(e.target.value)}
              />
              <div className="govuk-button-group govuk-!-margin-top-2">
                <button
                  type="submit"
                  className="govuk-button"
                  disabled={isSavingTitle}
                >
                  <Save className="size-4" /> Save
                </button>
                <button
                  type="button"
                  className="govuk-button govuk-button--secondary"
                  onClick={() => setIsRenaming(false)}
                >
                  Cancel
                </button>
              </div>
            </form>
          )}
          <div className="govuk-grid-row govuk-!-margin-bottom-2">
            <div className="govuk-grid-column-two-thirds-from-desktop">
              <p className="govuk-body">{date}</p>
              <div className="govuk-warning-text">
                <span className="govuk-warning-text__icon" aria-hidden="true">
                  !
                </span>
                <strong className="govuk-warning-text__text">
                  <span className="govuk-visually-hidden">Warning</span>
                  {rejectedMalware
                    ? MALWARE_REJECTED_MESSAGE
                    : noSpeech
                      ? NO_SPEECH_MESSAGE
                      : getTranscriptionErrorMessage()}
                  <>
                    <Link href="/support" className="govuk-link">
                      contact support
                    </Link>
                    .
                  </>
                </strong>
              </div>
              {!rejectedMalware && (
                <>
                  <h2 className="govuk-heading-m">Audio:</h2>
                  <AudioPlayer transcriptionId={transcription.id} />
                </>
              )}
              <div className="govuk-button-group govuk-!-margin-top-4">
                {!noSpeech && !rejectedMalware && recordings[0] && (
                  <RetryTranscriptionDialog
                    transcriptionId={transcription.id}
                  />
                )}
                <DownloadButton recordings={recordings} />
              </div>
            </div>
          </div>
        </div>
      </div>
    )
  }
  // Ready: the redirect effect above sends the user to the latest summary
  // or the transcript page, so just show a loader in the meantime.
  return (
    <div className="govuk-!-padding-top-4 govuk-width-container govuk-width-container--with-secondary-nav">
      <div className="govuk-width-container">
        <div className="flex items-center gap-2">
          <Loader2 className="animate-spin" />
          <p className="govuk-body govuk-!-margin-bottom-0">Loading...</p>
        </div>
      </div>
    </div>
  )
}

const AudioPlayer = ({ transcriptionId }: { transcriptionId: string }) => {
  const { data: recordings } = useQuery({
    ...getRecordingsForTranscriptionTranscriptionsTranscriptionIdRecordingsGetOptions(
      { path: { transcription_id: transcriptionId } }
    ),
  })
  if (!recordings || recordings.length == 0) {
    return null
  }
  return <audio controls src={recordings[0].url} className="w-full" />
}
