'use client'

import { useCallback, useEffect, useRef, useState } from 'react'

import posthog from 'posthog-js'

import { Alert, AlertDescription } from '@/components/ui/alert'

import { DiscardConfirmDialog } from '@/components/audio/discard-dialog'
import { AudioDevice } from '@/components/audio/microphone-permission'
import RecordingControl from '@/components/audio/recording-control'
import { TranscriptionForm } from '@/components/audio/types'
import { useTabCloseWarning } from '@/hooks/use-tab-close-warning'
import { useWakeLock } from '@/hooks/use-wake-lock'
import { useStartTranscription } from '@/hooks/useStartTranscription'
import { toMeetingTime } from '@/components/audio/meeting-time-field'
import { useRecordingDb } from '@/providers/transcription-db-provider'
import { Controller, FormProvider, useFormContext } from 'react-hook-form'
import { RecordingFinishedState } from '@/components/audio/recording-finished-state'

export const TabRecorderForm = ({
  initialDeviceId,
  initialDevices,
  screenStream,
  onDiscard,
  onStarted,
}: {
  initialDeviceId?: string
  initialDevices?: AudioDevice[]
  screenStream?: MediaStream | null
  onDiscard?: () => void
  onStarted?: (transcriptionId: string) => void
} = {}) => {
  const { isPending, isError, onSubmit, form } = useStartTranscription(
    undefined,
    onStarted
  )
  const watchBlob = form.watch('file')
  // Set when the user chooses "Generate summary" in the stop dialog. Stopping the
  // recorder is async, so we wait for the audio blob to land before submitting.
  const [generateRequested, setGenerateRequested] = useState(false)
  const isFinishing = generateRequested || isPending

  useEffect(() => {
    if (generateRequested && watchBlob) {
      setGenerateRequested(false)
      form.handleSubmit(onSubmit)()
    }
  }, [generateRequested, watchBlob, form, onSubmit])

  return (
    <FormProvider {...form}>
      <form onSubmit={form.handleSubmit(onSubmit)}>
        {isFinishing && <RecordingFinishedState />}
        <Controller
          control={form.control}
          name="file"
          render={({ field: { onChange, value } }) => (
            <TabRecorder
              recordedAudio={value}
              setRecordedAudio={(blob) => onChange(blob)}
              initialDeviceId={initialDeviceId}
              initialDevices={initialDevices}
              initialScreenStream={screenStream}
              onDiscard={onDiscard}
              onGenerate={() => setGenerateRequested(true)}
              isFinishing={isFinishing}
            />
          )}
        />
        {isError && (
          <div className="govuk-!-margin-top-4">
            <p className="govuk-body">
              Something went wrong starting your summary. Please try again.
            </p>
            <button type="button" onClick={onDiscard} className="govuk-button">
              Start again
            </button>
          </div>
        )}
      </form>
    </FormProvider>
  )
}

function TabRecorder({
  setRecordedAudio,
  recordedAudio,
  initialDeviceId,
  initialDevices,
  initialScreenStream,
  onDiscard,
  onGenerate,
  isFinishing,
}: {
  recordedAudio: Blob | null
  setRecordedAudio: (blob: Blob | null) => void
  initialDeviceId?: string
  initialDevices?: AudioDevice[]
  initialScreenStream?: MediaStream | null
  onDiscard?: () => void
  onGenerate?: () => void
  isFinishing?: boolean
}) {
  // When a device is handed in pre-resolved (from the home page), permission is
  // already granted upstream — so skip the cold flow and start recording immediately.
  const autoStart = !!(initialDeviceId && initialDevices?.length)
  const { requestWakeLock, releaseWakeLock } = useWakeLock()
  const { updateRecording, addRecording, removeRecording } = useRecordingDb()
  const [err, setError] = useState<string | null>(null)
  const [warning, setWarning] = useState<string | null>(null)
  const [tabAudioHeard, setTabAudioHeard] = useState(false)
  const tabAnalyserRef = useRef<AnalyserNode | null>(null)
  const [isRecording, setIsRecording] = useState(false)
  const [isDialogOpen, setIsDialogOpen] = useState(false)
  // Set when discarding mid-recording so onstop drops the audio instead of saving it.
  const discardingRef = useRef(false)
  const audioContext = useRef<AudioContext | null>(null)
  const recordingGain = useRef<GainNode | null>(null)
  const form = useFormContext<TranscriptionForm>()
  const selectedDeviceId = initialDeviceId ?? ''
  const mediaRecorderRef = useRef<MediaRecorder | null>(null)
  const mediaChunksRef = useRef<Blob[]>([])
  const streamRef = useRef<MediaStream | null>(null)
  const screenStreamRef = useRef<MediaStream | null>(null)
  const micStreamRef = useRef<MediaStream | null>(null)
  useTabCloseWarning((isRecording || !!recordedAudio) && !isFinishing)

  const stopAllTracks = useCallback(() => {
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((track) => {
        track.stop()
      })
    }
    if (screenStreamRef.current) {
      screenStreamRef.current.getTracks().forEach((track) => track.stop())
    }
    if (micStreamRef.current) {
      micStreamRef.current.getTracks().forEach((track) => track.stop())
    }
    streamRef.current = null
    micStreamRef.current = null
    screenStreamRef.current = null
    mediaRecorderRef.current = null

    // Close the audio context here (on actual stop) rather than in a mount
    // cleanup — under Strict Mode the mount cleanup fires mid-start and would
    // close the freshly created context, silencing the recording.
    if (audioContext.current) {
      audioContext.current.close().catch(console.error)
      audioContext.current = null
    }

    setIsRecording(false)
    releaseWakeLock()
  }, [releaseWakeLock])

  // Define wakelock changed  before it's used in useEffect
  const stopRecording = useCallback(() => {
    // Prevent multiple calls to stopRecording
    if (!mediaRecorderRef.current || !isRecording) {
      return
    }
    try {
      // Only call stop() if the state is not 'inactive'
      if (mediaRecorderRef.current.state !== 'inactive') {
        mediaRecorderRef.current.stop()
      } else {
        stopAllTracks()
      }
    } catch {
      // Clean up streams even if stop fails
      stopAllTracks()
    }
  }, [isRecording, stopAllTracks])

  // stop recording on page unmount
  useEffect(() => {
    return () => {
      stopRecording()
    }
  }, [stopRecording])

  // Handle pause state changes
  const handlePauseStateChange = useCallback((paused: boolean) => {
    if (!mediaRecorderRef.current) {
      return
    }
    if (paused) {
      mediaRecorderRef.current.pause()
    } else {
      mediaRecorderRef.current.resume()
    }
  }, [])

  const startRecording = useCallback(async () => {
    setError(null)
    mediaChunksRef.current = []

    try {
      // The home page opens the share picker on click and hands the stream in.
      const screenStream = initialScreenStream
      if (!screenStream) {
        throw new Error('No screen share available. Please start again.')
      }

      // Check if we have an audio track from the tab
      if (!screenStream.getAudioTracks().length) {
        // Clean up the stream if no audio tracks
        screenStream.getTracks().forEach((track) => track.stop())
        throw new Error(
          "No audio track available from the tab. When sharing, please switch on 'Share audio' in the dialog."
        )
      }
      screenStreamRef.current = screenStream

      // Create a new audio context for processing audio and for pausing
      const newAudioContext = new AudioContext()
      // Browsers create the context suspended unless started from a user gesture.
      // Since recording now auto-starts after the share picker, resume it so audio
      // actually flows into the recording destination.
      if (newAudioContext.state === 'suspended') {
        await newAudioContext.resume()
      }
      const destination = newAudioContext.createMediaStreamDestination()
      audioContext.current = newAudioContext

      // Create a gain node for pause/resume functionality
      const gainNode = newAudioContext.createGain()
      gainNode.gain.value = 1.0 // Start with full volume
      recordingGain.current = gainNode

      // Add screen audio to the composed stream
      const screenSource = newAudioContext.createMediaStreamSource(screenStream)
      const screenGain = newAudioContext.createGain()
      screenGain.gain.value = 1.0
      screenSource.connect(screenGain).connect(gainNode).connect(destination)
      const tabAnalyser = newAudioContext.createAnalyser()
      screenSource.connect(tabAnalyser)
      tabAnalyserRef.current = tabAnalyser
      screenStream.getAudioTracks()[0].addEventListener('ended', () => {
        setWarning(
          'Screen sharing has stopped. Your microphone is still being recorded. If you still need to record meeting audio, please save and start a new meeting.'
        )
        posthog.capture('screen_share_ended_mid_recording')
      })

      // Merge both audio streams with gain control
      try {
        const micStream = await navigator.mediaDevices.getUserMedia({
          audio: { deviceId: { exact: selectedDeviceId } },
        })
        micStreamRef.current = micStream
        // Add mic audio to the composed stream
        const micSource = newAudioContext.createMediaStreamSource(micStream)
        const micGain = newAudioContext.createGain()
        micGain.gain.value = 1.0
        micSource.connect(micGain).connect(gainNode).connect(destination)

        // Add the merged audio track
      } catch (micError) {
        console.warn(
          'Could not access microphone. Recording only tab audio.',
          micError
        )
        posthog.capture('mic_start_failed', {
          source: 'tab_recorder',
          recording_continued: true,
        })
        setWarning(
          "We couldn't access your microphone. Only the meeting audio is being recorded. Please save this meeting and start a new meeting."
        )
      }

      const composedStream = new MediaStream()
      destination.stream.getAudioTracks().forEach((track) => {
        composedStream.addTrack(track)
      })
      streamRef.current = composedStream

      // Create a media recorder from the composed stream
      const options = { mimeType: 'audio/webm' }
      const mediaRecorder = new MediaRecorder(composedStream, options)
      mediaRecorderRef.current = mediaRecorder

      mediaRecorder.onstart = async () => {
        form.setValue('meeting_datetime', toMeetingTime(new Date()))
        const recordingId = await addRecording(new Blob())
        form.setValue('recordingId', recordingId)
      }

      mediaRecorder.ondataavailable = async (event) => {
        if (event.data.size > 0) {
          mediaChunksRef.current.push(event.data)
          const recordingId = form.getValues('recordingId')
          if (recordingId && mediaChunksRef.current.length % 60 == 0) {
            const audioBlob = new Blob(mediaChunksRef.current, {
              type: 'audio/webm',
            })
            await updateRecording(recordingId, audioBlob)
          }
        }
      }

      mediaRecorder.onerror = () => {
        setError('Recording error occurred. Please try again.')
        // Don't call stopRecording here as it might cause a loop
        // Just clean up manually if needed
        stopAllTracks()
      }

      mediaRecorder.onstop = async () => {
        if (discardingRef.current) {
          discardingRef.current = false
          setRecordedAudio(null)
          const recordingId = form.getValues('recordingId')
          if (recordingId) {
            await removeRecording(recordingId)
          }
          stopAllTracks()
          onDiscard?.()
          return
        }
        if (mediaChunksRef.current.length > 0) {
          const audioBlob = new Blob(mediaChunksRef.current, {
            type: 'audio/webm',
          })
          setRecordedAudio(audioBlob)
          const recordingId = form.getValues('recordingId')
          if (recordingId) {
            await updateRecording(recordingId, audioBlob)
          }
        } else {
          setError(
            'No audio data was recorded. Please try again and ensure audio is shared.'
          )
        }
        stopAllTracks()
      }

      // Start recording
      await requestWakeLock()
      mediaRecorder.start(1000) // Collect data every second
      setIsRecording(true)
    } catch (error) {
      setError(
        error instanceof Error ? error.message : 'An unknown error occurred'
      )
      setIsRecording(false)
    }
  }, [
    addRecording,
    form,
    initialScreenStream,
    onDiscard,
    removeRecording,
    requestWakeLock,
    selectedDeviceId,
    setRecordedAudio,
    stopAllTracks,
    updateRecording,
  ])

  const hasAutoStarted = useRef(false)
  useEffect(() => {
    if (autoStart && !hasAutoStarted.current) {
      hasAutoStarted.current = true
      startRecording()
    }
  }, [autoStart, startRecording])

  useEffect(() => {
    const analyser = tabAnalyserRef.current
    if (!isRecording || !analyser || tabAudioHeard) return
    const data = new Uint8Array(analyser.frequencyBinCount)
    const id = setInterval(() => {
      analyser.getByteFrequencyData(data)
      if (data.some((v) => v > 0)) setTabAudioHeard(true)
    }, 1000)
    return () => clearInterval(id)
  }, [isRecording, tabAudioHeard])

  return (
    <div className="space-y-4">
      {isRecording ? (
        <RecordingControl
          stream={streamRef.current}
          isRecording={isRecording}
          onStopRecording={stopRecording}
          onPauseStateChange={handlePauseStateChange}
          onDiscard={() => setIsDialogOpen(true)}
          onGenerate={onGenerate}
          warning={warning}
          silenceMessage={
            tabAudioHeard
              ? undefined
              : "We can't hear any audio from your microphone or the meeting. Please save this recording, check your sound and sharing settings, and start a new meeting."
          }
        />
      ) : (
        err && (
          <div className="govuk-button-group">
            <button
              type="button"
              onClick={() => onDiscard?.()}
              className="govuk-link link--warning"
            >
              Back
            </button>
          </div>
        )
      )}

      {err && (
        <Alert variant="destructive">
          <AlertDescription>{err}</AlertDescription>
        </Alert>
      )}

      <DiscardConfirmDialog
        open={isDialogOpen}
        setOpen={setIsDialogOpen}
        onClickConfirm={() => {
          setIsDialogOpen(false)
          // Mid-recording: stop first; onstop handles cleanup once the recorder flushes.
          if (isRecording && mediaRecorderRef.current) {
            discardingRef.current = true
            stopRecording()
            return
          }
          setRecordedAudio(null)
          const recordingId = form.getValues('recordingId')
          if (recordingId) {
            removeRecording(recordingId)
          }
          onDiscard?.()
        }}
      />
    </div>
  )
}

export default TabRecorder
