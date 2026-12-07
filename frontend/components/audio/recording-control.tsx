'use client'

import React, { useEffect, useRef, useState } from 'react'
import { Pause, Play } from 'lucide-react'
import posthog from 'posthog-js'
import {
  Toggle,
  ToggleItem,
  ToggleLabel,
} from '@i-dot-ai-npm/component-library-react'
import RecordingTimer from './recording-timer'
import { GenerateSummaryDialog } from './generate-summary-dialog'
import MinuteVisualizer from './minute-visualizer'
import { useSilenceAlerts } from '@/hooks/use-silence-alerts'

const SILENCE_WARNING_MS = 30_000
const DEFAULT_SILENCE_MESSAGE =
  "We can't hear any audio. Check your microphone isn't muted."

interface RecordingControlProps {
  stream: MediaStream | null
  isRecording: boolean
  onStopRecording: () => void
  recorderControls?: {
    togglePauseResume?: () => void
    isPaused?: boolean
  }
  onPauseStateChange?: (isPaused: boolean) => void
  onDiscard?: () => void
  onGenerate?: () => void
  silenceMessage?: string
  warning?: string | null
}

export default function RecordingControl({
  stream,
  isRecording,
  onStopRecording,
  recorderControls,
  onPauseStateChange,
  onDiscard,
  onGenerate,
  silenceMessage = DEFAULT_SILENCE_MESSAGE,
  warning,
}: RecordingControlProps) {
  const [showStopDialog, setShowStopDialog] = useState(false)
  const [isPaused, setIsPaused] = useState(false)
  const [mediaTracks, setMediaTracks] = useState<MediaStreamTrack[]>([])
  const [announcement, setAnnouncement] = useState('')
  const [audioSilent, setAudioSilent] = useState(false)
  const [showSilenceWarning, setShowSilenceWarning] = useState(false)
  const alerts = useSilenceAlerts()
  const { notify } = alerts
  const recordingHeadingRef = useRef<HTMLHeadingElement>(null)

  useEffect(() => {
    if (!audioSilent || !isRecording || isPaused) {
      setShowSilenceWarning(false)
      return
    }
    const id = setTimeout(() => setShowSilenceWarning(true), SILENCE_WARNING_MS)
    return () => clearTimeout(id)
  }, [audioSilent, isRecording, isPaused])

  useEffect(() => {
    if (!showSilenceWarning) return
    posthog.capture('recording_silence_warning_shown')
    notify(silenceMessage)
    const title = document.title
    document.title = '⚠ No audio – Minute'
    return () => {
      document.title = title
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps -- fire once per warning, with the message at that moment
  }, [showSilenceWarning])

  // The start button unmounts when the recorder UI replaces it, which would
  // drop keyboard/screen-reader focus to <body>. Land it on the heading instead.
  useEffect(() => {
    if (isRecording) {
      setAnnouncement('Recording started')
      const id = setTimeout(() => recordingHeadingRef.current?.focus(), 0)
      return () => clearTimeout(id)
    }
  }, [isRecording])

  // Initialize media tracks from the stream if available
  useEffect(() => {
    if (stream) {
      const tracks = stream.getAudioTracks()
      setMediaTracks(tracks)
    }
  }, [stream])

  // Handle the recorder controls isPaused state if available
  useEffect(() => {
    if (recorderControls?.isPaused !== undefined) {
      setIsPaused(recorderControls.isPaused)
    }
  }, [recorderControls?.isPaused])

  const togglePause = () => {
    setAnnouncement(isPaused ? 'Recording resumed' : 'Recording paused')
    if (recorderControls?.togglePauseResume) {
      recorderControls.togglePauseResume()
    } else if (stream && mediaTracks.length > 0) {
      const newPausedState = !isPaused
      mediaTracks.forEach((track) => {
        const newTrack = track
        newTrack.enabled = !newPausedState
      })
      setIsPaused(newPausedState)
      if (onPauseStateChange) {
        onPauseStateChange(newPausedState)
      }
    }
  }

  const handleStopRecording = () => {
    setShowStopDialog(true)
  }

  const confirmStop = () => {
    onGenerate?.()
    onStopRecording()
    setShowStopDialog(false)
  }

  const warningMessage = warning ?? (showSilenceWarning ? silenceMessage : null)

  return (
    <div className="space-y-4">
      <p className="govuk-visually-hidden" role="status">
        {announcement}
      </p>
      <div className="govuk-!-padding-5 bg-(--govuk-surface-background-colour)">
        {isRecording && (
          <div className="flex justify-between">
            <h2
              ref={recordingHeadingRef}
              tabIndex={-1}
              className="govuk-heading-m flex items-center gap-2"
            >
              <span
                aria-hidden="true"
                className="relative mr-2 inline-flex size-3"
              >
                <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-red-500 opacity-75 motion-reduce:animate-none" />
                <span className="relative inline-flex size-3 rounded-full bg-red-600" />
              </span>
              Recording
            </h2>
            <RecordingTimer isRecording={isRecording} isPaused={isPaused} />
          </div>
        )}
        <div className="govuk-!-margin-bottom-4 mx-auto border-[#8eb8dc]">
          <div className="mx-auto">
            <div role="status">
              {warningMessage && (
                <div className="govuk-warning-text govuk-!-margin-0">
                  <span className="govuk-warning-text__icon" aria-hidden="true">
                    !
                  </span>
                  <strong className="govuk-warning-text__text">
                    <span className="govuk-visually-hidden">Warning</span>
                    {warningMessage}
                  </strong>
                </div>
              )}
            </div>
            <MinuteVisualizer
              stream={stream}
              isRecording={isRecording}
              isPaused={isPaused}
              onSilenceChange={setAudioSilent}
            />
            {!isRecording && (
              <p className="govuk-body">
                Audio visualization will appear here when recording
              </p>
            )}
            {isRecording && !stream && (
              <p className="govuk-body">Connecting to audio stream...</p>
            )}
          </div>
        </div>
        {isRecording && (
          <div className="govuk-button-group govuk-!-margin-bottom-0 flex w-full gap-2">
            <button
              type="button"
              onClick={togglePause}
              className="govuk-button govuk-button--secondary min-w-32"
            >
              {isPaused ? (
                <>
                  <Play className="size-4" />
                  Resume
                </>
              ) : (
                <>
                  <Pause className="size-4" />
                  Pause
                </>
              )}
            </button>
            <button
              type="button"
              onClick={handleStopRecording}
              className="govuk-button"
            >
              Stop recording and save
            </button>
            {onDiscard && (
              <button
                type="button"
                className="govuk-link link--warning ml-auto"
                onClick={onDiscard}
              >
                Discard recording
              </button>
            )}
          </div>
        )}
      </div>
      {isRecording && alerts.permission !== 'unsupported' && (
        <ToggleItem>
          <ToggleLabel htmlFor="silence-alerts">
            Notify me if Minute can&apos;t hear audio
          </ToggleLabel>
          <Toggle
            id="silence-alerts"
            checked={alerts.enabled}
            disabled={alerts.permission === 'denied'}
            aria-describedby={
              alerts.permission === 'denied' ? 'silence-alerts-hint' : undefined
            }
            onChange={(e) => alerts.setEnabled(e.target.checked)}
          />
          {alerts.permission === 'denied' && (
            <p id="silence-alerts-hint" className="govuk-hint">
              Notifications are blocked. Allow them for Minute in your
              browser&apos;s site settings.
            </p>
          )}
        </ToggleItem>
      )}

      <GenerateSummaryDialog
        open={showStopDialog}
        warningText="You won't be able to resume recording after stopping."
        onOpenChange={setShowStopDialog}
        onConfirm={confirmStop}
      />
    </div>
  )
}
