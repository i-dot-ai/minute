'use client'

import { MicRecorderForm } from '@/components/audio/mic-recorder'
import { TabRecorderForm } from '@/components/audio/tab-recorder/tab-recorder'
import { UploadFileForm } from '@/components/audio/upload-file-form'
import { useRecordingSession } from '@/providers/recording-session-provider'
import { useRouter } from 'next/navigation'
import { useEffect } from 'react'

export default function RecordPage() {
  const router = useRouter()
  const {
    mode,
    screenStream,
    uploadFile,
    uploadTemplate,
    uploadAgenda,
    uploadMeetingTime,
    uploadLanguage,
    devices,
    selectedDeviceId,
    reset,
  } = useRecordingSession()

  const missingSession =
    !mode ||
    (mode === 'virtual-meeting' && !screenStream) ||
    (mode === 'upload-file' && (!uploadFile || !uploadTemplate))

  useEffect(() => {
    if (missingSession) router.replace('/')
  }, [missingSession, router])

  if (missingSession) return null

  // use window.location.assign instead of router.push to avoid
  // hang if a redeployment happens during your meeting
  const handleStarted = (id: string) =>
    window.location.assign(`/new/status/${id}`)

  const handleDiscard = () => {
    reset()
    router.push('/')
  }

  return (
    <div className="govuk-width-container govuk-main-wrapper">
      <div className="govuk-grid-row">
        <div className="govuk-grid-column-full">
          <h1 className="govuk-heading-l">Record a meeting</h1>
          <p className="govuk-hint">
            Please ensure that all participants are aware that they have been
            recorded. Suitable up to <strong>OFFICIAL SENSITIVE</strong>.
          </p>
          {mode === 'in-person' && (
            <MicRecorderForm
              initialDevices={devices}
              initialDeviceId={selectedDeviceId}
              onDiscard={handleDiscard}
              onStarted={handleStarted}
            />
          )}
          {mode === 'virtual-meeting' && (
            <TabRecorderForm
              initialDevices={devices}
              initialDeviceId={selectedDeviceId}
              screenStream={screenStream}
              onDiscard={handleDiscard}
              onStarted={handleStarted}
            />
          )}
          {mode === 'upload-file' && uploadFile && uploadTemplate && (
            <UploadFileForm
              file={uploadFile}
              template={uploadTemplate}
              agenda={uploadAgenda}
              meetingTime={uploadMeetingTime}
              language={uploadLanguage}
              onDiscard={handleDiscard}
              onStarted={handleStarted}
            />
          )}
        </div>
      </div>
    </div>
  )
}
