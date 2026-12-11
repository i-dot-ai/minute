'use client'

import {
  getRecordingsForTranscriptionTranscriptionsTranscriptionIdRecordingsGetOptions,
  getTranscriptionTranscriptionsTranscriptionIdGetOptions,
  listMinuteVersionsMinutesMinuteIdVersionsGetOptions,
  listMinutesForTranscriptionTranscriptionTranscriptionIdMinutesGetOptions,
} from '@/lib/client/@tanstack/react-query.gen'
import type {
  SingleRecording,
  TranscriptionGetResponse,
} from '@/lib/client/types.gen'
import { DownloadButton } from '@/components/download-button'
import { NewMinuteDialog } from '@/app/transcriptions/[transcriptionId]/MinuteTab/NewMinuteDialog'
import { RetryTranscriptionDialog } from '@/components/audio/retry-transcription-dialog'
import { DeleteTranscriptionButton } from '@/components/recent-meetings/delete-transcription-button'
import { useQuery } from '@tanstack/react-query'
import { Loader2, Check, X } from 'lucide-react'
import Link from 'next/link'
import { Ref, use, useEffect, useRef, useState } from 'react'
import { ProcessingCard } from '@/components/processing-card'
import { NotFoundError } from '@/components/not-found-error'
import { useNow } from '@/hooks/use-now'
import {
  getIsStalled,
  getRemainingMinutes,
  getSummaryEstimateMinutes,
  getTotalEstimateMinutes,
  ProcessingPhase,
} from '@/lib/processing-estimate'
import { readRecordingDurationSec } from '@/lib/recording-duration'
import {
  getTranscriptionErrorMessage,
  NO_SPEECH_MESSAGE,
} from '@/lib/transcription-error'

const GENERATING_STATUSES = ['awaiting_start', 'in_progress']

type ResultState = 'processing' | 'failed' | 'done'

export default function RecordStatusPage({
  params,
}: {
  params: Promise<{ id: string }>
}) {
  const { id } = use(params)
  const {
    data: transcription,
    isLoading,
    error,
  } = useQuery({
    ...getTranscriptionTranscriptionsTranscriptionIdGetOptions({
      path: { transcription_id: id },
    }),
    refetchInterval: (query) =>
      query.state.data?.status &&
      GENERATING_STATUSES.includes(query.state.data.status)
        ? 2000
        : false,
  })

  const transcriptionStatus = transcription?.status
  const transcriptionDone = transcriptionStatus === 'completed'
  const noSpeech = transcription?.no_speech_detected ?? false

  const minutesQuery = useQuery({
    ...listMinutesForTranscriptionTranscriptionTranscriptionIdMinutesGetOptions(
      {
        path: { transcription_id: id },
      }
    ),
  })
  const minutes = minutesQuery.data ?? []
  const minuteId = minutes[0]?.id

  const minuteVersionsQuery = useQuery({
    ...listMinuteVersionsMinutesMinuteIdVersionsGetOptions({
      path: { minute_id: minuteId! },
    }),
    enabled: !!minuteId && transcriptionDone && !noSpeech,
    refetchInterval: (query) =>
      query.state.data?.[0]?.status &&
      GENERATING_STATUSES.includes(query.state.data[0].status)
        ? 2000
        : false,
  })
  const summaryStatus = minuteVersionsQuery.data?.[0]?.status

  // Once transcription completes, the summary state is unknown until the
  // minutes list and the (just-enabled) versions query have returned; keep
  // showing the processing state to avoid a flash of "Ready".
  const summaryStatusPending =
    transcriptionDone &&
    !noSpeech &&
    (minutesQuery.isLoading || (!!minuteId && minuteVersionsQuery.isLoading))

  const { data: recordings = [] } = useQuery({
    ...getRecordingsForTranscriptionTranscriptionsTranscriptionIdRecordingsGetOptions(
      {
        path: { transcription_id: id },
      }
    ),
  })
  const recordingUrl = recordings[0]?.url

  const [audioDurationSec, setAudioDurationSec] = useState<number | null>(null)
  // The recorder stashes the measured length keyed by this id, so the estimate
  // can show while transcribing — before the transcript or audio URL exists.
  const [storedDurationSec, setStoredDurationSec] = useState<number | null>(
    null
  )
  useEffect(() => {
    setStoredDurationSec(readRecordingDurationSec(id))
  }, [id])
  const durationSec =
    audioDurationSec ??
    transcription?.dialogue_entries?.at(-1)?.end_time ??
    storedDurationSec ??
    null

  const isProcessing =
    transcriptionStatus === 'in_progress' ||
    transcriptionStatus === 'awaiting_start' ||
    (!noSpeech && summaryStatus === 'in_progress') ||
    (!noSpeech && summaryStatus === 'awaiting_start') ||
    summaryStatusPending
  const isFailed =
    transcriptionStatus === 'failed' ||
    (!noSpeech && summaryStatus === 'failed')

  const now = useNow({ enabled: isProcessing })

  // The summary phase re-anchors on when its version was last touched: the
  // worker flips the version to in_progress as summary generation starts,
  // bumping updated_datetime, so both the countdown and the stall check
  // restart when transcription hands over rather than counting from the
  // version row's creation (which happens back at transcription-creation time).
  const phase: ProcessingPhase = transcriptionDone ? 'summary' : 'transcription'
  const phaseStartedAt = transcriptionDone
    ? minuteVersionsQuery.data?.[0]?.updated_datetime
    : transcription?.created_datetime

  const isStalled =
    isProcessing &&
    getIsStalled({ startedAt: phaseStartedAt, durationSec, phase, now })

  // While transcribing, the countdown covers the whole job but is held back at
  // the summary estimate, so it never reaches zero with the summary still to
  // run. Once the summary starts it counts that estimate down on its own.
  const summaryEstimateMinutes = getSummaryEstimateMinutes(durationSec)
  const remainingMinutes = getRemainingMinutes({
    startedAt: phaseStartedAt,
    estimateMinutes: transcriptionDone
      ? summaryEstimateMinutes
      : getTotalEstimateMinutes(durationSec),
    minimumMinutes: transcriptionDone ? 0 : summaryEstimateMinutes,
    now,
  })

  // Land keyboard/screen-reader focus on the page heading after the client-side
  // navigation from the recorder, which otherwise leaves focus on <body>.
  const headingRef = useRef<HTMLHeadingElement>(null)
  useEffect(() => {
    headingRef.current?.focus()
  }, [])

  if (isLoading) {
    return (
      <StatusPageWrapper headingRef={headingRef}>
        <div className="govuk-grid-row">
          <div className="govuk-grid-column-full">
            <div className="flex items-center gap-2">
              <Loader2 className="animate-spin" />
              <p className="govuk-body govuk-!-margin-bottom-0">Loading...</p>
            </div>
          </div>
        </div>
      </StatusPageWrapper>
    )
  }

  if (error || !transcription) {
    return (
      <StatusPageWrapper headingRef={headingRef}>
        <div className="govuk-grid-row">
          <div className="govuk-grid-column-full">
            <NotFoundError
              error={error}
              title="404 - Transcription not found"
              message="The transcription you are looking for does not exist."
              backLink="/transcriptions"
              backLinkText="View transcriptions"
            />
          </div>
        </div>
      </StatusPageWrapper>
    )
  }

  const resultState: ResultState = isProcessing
    ? 'processing'
    : isFailed
      ? 'failed'
      : 'done'

  return (
    <StatusPageWrapper headingRef={headingRef} transcription={transcription}>
      {recordingUrl && (
        <RecordingPlayer
          recordings={recordings}
          recordingUrl={recordingUrl}
          onDuration={setAudioDurationSec}
        />
      )}
      {resultState === 'processing' && (
        <ProcessingCard
          className="govuk-!-margin-top-5"
          heading={transcriptionDone ? 'Generating summary' : 'Transcribing'}
          remainingMinutes={remainingMinutes}
          isStalled={isStalled}
        />
      )}
      {resultState === 'failed' && (
        <FailedResult
          transcriptionId={id}
          transcriptionDone={transcriptionDone}
          agenda={minutes[0]?.agenda ?? undefined}
          hasRecording={!!recordings[0]}
        />
      )}
      {resultState === 'done' && (
        <ReadyResult transcriptionId={id} noSpeech={noSpeech} />
      )}
    </StatusPageWrapper>
  )
}

function StatusPageWrapper({
  headingRef,
  transcription,
  children,
}: {
  headingRef: Ref<HTMLHeadingElement>
  transcription?: TranscriptionGetResponse
  children: React.ReactNode
}) {
  return (
    <div className="govuk-width-container govuk-main-wrapper">
      <div className="govuk-grid-row">
        <div className="govuk-grid-column-three-quarters">
          <h1 ref={headingRef} tabIndex={-1} className="govuk-heading-l">
            Record a meeting
          </h1>
        </div>
        <div className="govuk-grid-column-one-quarter">
          <div className="govuk-button-group flex justify-end">
            {transcription && (
              <DeleteTranscriptionButton transcription={transcription} />
            )}
          </div>
        </div>
      </div>
      <div className="govuk-grid-row">
        <div className="govuk-grid-column-full">
          {transcription && (
            <p className="govuk-body">
              You can leave this page and view the transcription and summary
              when it is ready.
            </p>
          )}
        </div>
      </div>
      {children}
    </div>
  )
}

function RecordingPlayer({
  recordings,
  recordingUrl,
  onDuration,
}: {
  recordings: SingleRecording[]
  recordingUrl: string
  onDuration: (durationSec: number) => void
}) {
  return (
    <div className="govuk-grid-row govuk-!-margin-top-5">
      <div className="govuk-grid-column-one-half">
        <audio
          controls
          src={recordingUrl}
          className="w-full"
          onLoadedMetadata={(e) => {
            const d = e.currentTarget.duration
            if (Number.isFinite(d)) onDuration(d)
          }}
        />
      </div>
      <div className="govuk-grid-column-one-half">
        <div className="govuk-button-group govuk-!-margin-bottom-0 govuk-!-margin-top-1">
          <DownloadButton recordings={recordings} />
          <Link href="/" className="govuk-button govuk-button--secondary">
            Record another meeting
          </Link>
        </div>
      </div>
    </div>
  )
}

function FailedResult({
  transcriptionId,
  transcriptionDone,
  agenda,
  hasRecording,
}: {
  transcriptionId: string
  transcriptionDone: boolean
  agenda?: string
  hasRecording: boolean
}) {
  return (
    <div className="govuk-!-padding-5 govuk-!-padding-top-8 govuk-!-margin-top-5 bg-(--govuk-surface-background-colour)">
      <div className="govuk-!-margin-bottom-4 inline-flex items-center gap-2">
        <X className="size-4 text-(--govuk-error-colour)" />
        <h2 className="govuk-heading-m govuk-!-margin-bottom-0">
          Failed to process
        </h2>
      </div>
      <p className="govuk-body">
        The recording is safe, only the transcription failed.
      </p>

      <p className="govuk-body">
        {getTranscriptionErrorMessage()}
        <Link href="/support" className="govuk-link">
          contact support
        </Link>
        .
      </p>
      <div className="govuk-button-group govuk-!-margin-top-6">
        {transcriptionDone ? (
          <NewMinuteDialog
            transcriptionId={transcriptionId}
            agenda={agenda}
            buttonLabel="Try again"
            buttonClassName="govuk-button"
          />
        ) : (
          hasRecording && (
            <RetryTranscriptionDialog
              transcriptionId={transcriptionId}
              agenda={agenda}
            />
          )
        )}
        <Link
          href={`/transcriptions/${transcriptionId}`}
          className="govuk-button govuk-button--secondary"
        >
          View details
        </Link>
      </div>
    </div>
  )
}

function ReadyResult({
  transcriptionId,
  noSpeech,
}: {
  transcriptionId: string
  noSpeech: boolean
}) {
  return (
    <div className="govuk-!-padding-5 govuk-!-padding-top-8 govuk-!-margin-top-5 bg-(--govuk-surface-background-colour)">
      <div className="inline-flex items-center gap-2">
        <Check className="size-4 text-[#0f7a52]" />
        <h2 className="govuk-heading-m govuk-!-margin-bottom-0">
          {noSpeech ? 'No speech detected' : 'Ready'}
        </h2>
      </div>
      <p className="govuk-body govuk-!-margin-top-3">
        {noSpeech
          ? NO_SPEECH_MESSAGE
          : 'View and edit the transcription and summary at any time.'}
      </p>
      <div className="govuk-button-group govuk-!-margin-top-6">
        <Link
          href={`/transcriptions/${transcriptionId}`}
          className="govuk-button"
        >
          {noSpeech ? 'View recording' : 'View transcription'}
        </Link>
      </div>
    </div>
  )
}
