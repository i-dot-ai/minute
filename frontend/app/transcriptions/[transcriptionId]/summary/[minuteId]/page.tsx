'use client'

import { AiEditPopover } from '@/app/transcriptions/[transcriptionId]/MinuteTab/minute-editor/ai-edit-popover'
import {
  MinuteEditState,
  MinuteEditor,
  MinuteExportState,
} from '@/app/transcriptions/[transcriptionId]/MinuteTab/minute-editor/minute-editor'
import { DeleteMinuteButton } from '@/app/transcriptions/[transcriptionId]/MinuteTab/components/delete-minute-button'
import { ExportSummaryDialog } from '@/app/transcriptions/[transcriptionId]/MinuteTab/ExportSummaryDialog'
import {
  applySpeakerRenames,
  SpeakerEditorDialog,
  SpeakerRenames,
} from '@/app/transcriptions/[transcriptionId]/TranscriptionTab/SpeakerEditor'
import {
  formatMeetingTime,
  MeetingTime,
  MeetingTimeField,
  toMeetingTime,
} from '@/components/audio/meeting-time-field'
import { useRenameTranscription } from '@/components/recent-meetings/rename-transcription'
import QAndASidePanel from '@/components/search/qAndASidePanel'
import { ResizeHandle } from '@/components/ui/resize-handle'
import { useGenerateSummaryFromMinute } from '@/hooks/use-generate-summary-from-minute'
import { usePanelResize } from '@/hooks/use-panel-resize'
import { useQAndA } from '@/hooks/use-q-and-a'
import { useSaveMeetingTime } from '@/hooks/use-save-meeting-time'
import { useSaveTranscription } from '@/hooks/use-save-transcription'
import {
  getRecordingsForTranscriptionTranscriptionsTranscriptionIdRecordingsGetOptions,
  getTranscriptionTranscriptionsTranscriptionIdGetOptions,
  listMinutesForTranscriptionTranscriptionTranscriptionIdMinutesGetOptions,
} from '@/lib/client/@tanstack/react-query.gen'
import { useQuery } from '@tanstack/react-query'
import {
  Loader2,
  PencilIcon,
  Save,
  User,
  CircleArrowRight,
  Search,
} from 'lucide-react'
import Link from 'next/link'
import { useRouter, useSearchParams } from 'next/navigation'
import { use, useCallback, useEffect, useRef, useState } from 'react'
import { FormProvider, useForm } from 'react-hook-form'
import { NewMinuteDialog } from '@/app/transcriptions/[transcriptionId]/MinuteTab/NewMinuteDialog'
import { SkipLink } from '@i-dot-ai-npm/component-library-react'

export default function SummaryPage({
  params,
}: {
  params: Promise<{ transcriptionId: string; minuteId: string }>
}) {
  const { transcriptionId, minuteId } = use(params)
  const { data: transcription, isLoading } = useQuery({
    ...getTranscriptionTranscriptionsTranscriptionIdGetOptions({
      path: { transcription_id: transcriptionId },
    }),
  })

  const { data: minutes = [] } = useQuery({
    ...listMinutesForTranscriptionTranscriptionTranscriptionIdMinutesGetOptions(
      {
        path: { transcription_id: transcriptionId },
      }
    ),
  })

  const { data: recordings } = useQuery({
    ...getRecordingsForTranscriptionTranscriptionsTranscriptionIdRecordingsGetOptions(
      { path: { transcription_id: transcriptionId } }
    ),
  })

  const noSummaries =
    !!transcription?.error || !!transcription?.no_speech_detected

  const [exportState, setExportState] = useState<MinuteExportState | null>(null)
  const [editState, setEditState] = useState<MinuteEditState | null>(null)
  const [speakerEditorOpen, setSpeakerEditorOpen] = useState(false)
  const [isSavingSpeakers, setIsSavingSpeakers] = useState(false)

  const router = useRouter()
  const searchParams = useSearchParams()
  const versionParam = searchParams.get('version')
  const appliedVersionFromUrl = useRef(false)
  const {
    searchTerm,
    setSearchTerm,
    submittedTerm,
    questionId,
    showQAndASidePanel,
    openQAndASidePanel,
    closeQAndASidePanel,
    hasQuestionHistory,
    ask,
    retryQuestion,
    askFailed,
    search,
    searchInputRef,
    shortcutLabel,
  } = useQAndA(transcriptionId)
  const {
    containerRef: summaryLayoutRef,
    panelStyle: qAndAPanelStyle,
    handleProps,
  } = usePanelResize()

  const handleSearchSubmit = (event: React.FormEvent) => {
    event.preventDefault()
    const term = searchTerm.trim()

    if (!term) return search('')
    if (term === submittedTerm) return openQAndASidePanel()

    ask(term)
  }

  useEffect(() => {
    if (!isLoading && noSummaries) {
      router.replace(`/transcriptions/${transcriptionId}`)
    }
  }, [isLoading, noSummaries, router, transcriptionId])

  // add minute version to query params
  useEffect(() => {
    if (!editState?.minuteVersionId) return

    // apply the version from the url once, on first load
    if (!appliedVersionFromUrl.current) {
      appliedVersionFromUrl.current = true
      if (versionParam) {
        const index = editState.minuteVersions.findIndex(
          (version) => version.id === versionParam
        )
        if (index !== -1) {
          if (index !== editState.version) editState.setVersion(index)
          return
        }
      }
    }

    // update query params if viewing a new minute version
    const url = new URL(window.location.href)

    if (url.searchParams.get('version') === editState.minuteVersionId) return

    url.searchParams.set('version', editState.minuteVersionId)
    window.history.replaceState(null, '', url) // update address history without triggering app router
  }, [editState, versionParam])

  const { saveTranscription } = useSaveTranscription(transcriptionId)
  const { generateSummary, isGenerating } =
    useGenerateSummaryFromMinute(transcriptionId)

  const { save: saveTitle } = useRenameTranscription({
    id: transcriptionId,
    title: transcription?.title,
    status: transcription?.status ?? 'completed',
  })

  const { save: saveMeetingTime } = useSaveMeetingTime(transcriptionId)
  const editForm = useForm<{ title: string; meeting_datetime?: MeetingTime }>()

  const titleRef = useRef(transcription?.title)
  titleRef.current = transcription?.title
  const meetingDatetimeRef = useRef(transcription?.meeting_datetime)
  meetingDatetimeRef.current = transcription?.meeting_datetime
  const resetEditForm = useCallback(
    () =>
      editForm.reset({
        title: titleRef.current ?? '',
        meeting_datetime: meetingDatetimeRef.current
          ? toMeetingTime(new Date(meetingDatetimeRef.current))
          : undefined,
      }),
    [editForm]
  )
  useEffect(() => {
    if (editState?.isEditable) resetEditForm()
  }, [editState?.isEditable, resetEditForm])

  const handleSave = editForm.handleSubmit(({ title, meeting_datetime }) => {
    saveMeetingTime(meeting_datetime, transcription?.meeting_datetime)
    saveTitle(title)
    editState?.onSave()
  })

  const handleDiscard = useCallback(() => {
    resetEditForm()
    editState?.onCancel()
  }, [editState, resetEditForm])

  const handleSaveSpeakersAndGenerate = useCallback(
    async (renames: SpeakerRenames) => {
      if (!transcription?.dialogue_entries) return
      setIsSavingSpeakers(true)
      try {
        await saveTranscription({
          entries: applySpeakerRenames(transcription.dialogue_entries, renames),
        })
        const newMinute = await generateSummary(minuteId)
        setSpeakerEditorOpen(false)
        router.push(
          `/transcriptions/${transcriptionId}/summary/${newMinute.id}`
        )
      } catch {
        // keep dialog open so changes are not lost
      } finally {
        setIsSavingSpeakers(false)
      }
    },
    [
      generateSummary,
      minuteId,
      router,
      saveTranscription,
      transcription?.dialogue_entries,
      transcriptionId,
    ]
  )

  if (isLoading) {
    return (
      <div className="govuk-width-container govuk-!-padding-top-4 govuk-width-container--with-secondary-nav">
        <div className="flex items-center gap-2">
          <Loader2 className="animate-spin" />
          <p className="govuk-body govuk-!-margin-bottom-0">Loading...</p>
        </div>
      </div>
    )
  }

  if (!transcription) {
    return (
      <>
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
      </>
    )
  }

  const minute = minutes.find((m) => m.id === minuteId)

  return (
    <div className="flex h-full flex-col">
      <div className="govuk-!-padding-top-4 govuk-!-padding-bottom-4 shrink-0 border-b border-(--govuk-border-colour) bg-white">
        <div className="govuk-width-container govuk-width-container--with-secondary-nav">
          {!editState?.isEditable && (
            <div className="flex flex-wrap items-center gap-4 gap-x-2 sm:justify-end">
              <nav
                className="govuk-breadcrumbs govuk-!-margin-top-2 govuk-!-margin-bottom-0 sm:mb-0"
                aria-label="Breadcrumb"
              >
                <ol className="govuk-breadcrumbs__list">
                  <li className="govuk-breadcrumbs__list-item">
                    <Link
                      className="govuk-breadcrumbs__link"
                      href="/transcriptions"
                    >
                      Back
                    </Link>
                  </li>
                </ol>
              </nav>
              <NewMinuteDialog
                transcriptionId={transcriptionId}
                icon
                buttonClassName="govuk-button govuk-button--secondary govuk-!-margin-bottom-0 whitespace-nowrap !mr-auto"
                onCreated={() =>
                  router.push(`/transcriptions/${transcriptionId}/summary`)
                }
              />
              <Link
                href={`/transcriptions/${transcriptionId}/transcript`}
                className="govuk-button govuk-!-margin-bottom-0 sm:!hidden"
              >
                <CircleArrowRight className="size-4" /> Go to transcript
              </Link>
              {editState && (
                <>
                  <ExportSummaryDialog
                    exportState={exportState}
                    title={transcription.title}
                    dialogueEntries={transcription.dialogue_entries}
                    disabled={editState.isEditable}
                  />
                  <button
                    className="govuk-button govuk-!-margin-0 !hidden sm:!flex"
                    onClick={() => editState.setIsEditable(true)}
                    type="button"
                    disabled={editState.isEditable}
                    id="tour-edit-summary"
                  >
                    <PencilIcon className="size-4" /> Edit
                  </button>
                  <button
                    className="govuk-button govuk-button--secondary govuk-!-margin-bottom-0 sm:!hidden"
                    onClick={() => editState.setIsEditable(true)}
                    type="button"
                    disabled={editState.isEditable}
                    id="tour-edit-summary"
                  >
                    <PencilIcon className="size-4" /> Edit
                  </button>
                </>
              )}
              {minute && (
                <div className="hidden md:block lg:hidden">
                  <DeleteMinuteButton
                    minute={minute}
                    transcriptionId={transcriptionId}
                  />
                </div>
              )}
              <form
                role="search"
                className="govuk-form-group govuk-!-margin-0 relative mt-0 h-[36px] w-full sm:w-[calc(100%-63px)] md:w-full lg:ml-4 lg:w-75 xl:w-106"
                onSubmit={handleSearchSubmit}
              >
                <Search
                  className="pointer-events-none absolute top-1/2 left-3 size-5 -translate-y-1/2 text-(--govuk-text-colour)"
                  aria-hidden="true"
                />
                <input
                  ref={searchInputRef}
                  id="search-transcript"
                  name="search-transcript"
                  aria-label="Search or ask a question"
                  aria-keyshortcuts="Control+K Meta+K"
                  type="search"
                  className="govuk-input govuk-input--subtle h-[36px]! !pl-10"
                  placeholder={`Search or ask a question ${shortcutLabel ? `(${shortcutLabel})` : ''}`}
                  value={searchTerm}
                  onChange={(event) => setSearchTerm(event.target.value)}
                />
              </form>
              {minute && (
                <div className="md:hidden lg:block">
                  <DeleteMinuteButton
                    minute={minute}
                    transcriptionId={transcriptionId}
                  />
                </div>
              )}
            </div>
          )}
          {!editState?.isEditable &&
            (submittedTerm || hasQuestionHistory) &&
            !showQAndASidePanel && (
              <div className="govuk-!-margin-top-4 flex justify-end">
                <button
                  type="button"
                  className="govuk-link govuk-!-margin-left-2 text-(--govuk-link-colour)"
                  onClick={openQAndASidePanel}
                >
                  {submittedTerm ? 'Open AI summary' : 'Open search history'}
                </button>
              </div>
            )}
          {editState && editState.isEditable && (
            <div className="flex flex-col justify-between lg:flex-row">
              <div className="govuk-form-group govuk-!-margin-bottom-3 flex items-center gap-2">
                <label className="govuk-label" htmlFor="version">
                  Version history
                </label>
                <select
                  className="govuk-select"
                  id="version"
                  name="version"
                  onChange={(e) => editState.setVersion(Number(e.target.value))}
                  value={editState.version}
                >
                  {editState.minuteVersions.map((version, index) => {
                    const versionDate = new Date(
                      version.created_datetime
                    ).toLocaleDateString('en-GB', {
                      day: 'numeric',
                      month: 'short',
                      hour: 'numeric',
                      minute: 'numeric',
                    })
                    return (
                      <option value={`${index}`} key={version.id}>
                        {version.content_source === 'ai_edit' && 'AI edit'}
                        {version.content_source === 'manual_edit' && 'edit'}
                        {version.content_source === 'initial_generation' &&
                          'Initial'}{' '}
                        - {versionDate}
                      </option>
                    )
                  })}
                </select>
              </div>
              <div className="govuk-button-group !items-end">
                <button
                  type="button"
                  className="govuk-button govuk-button--secondary sm:mb-0"
                  onClick={() => setSpeakerEditorOpen(true)}
                >
                  <User className="size-4" />
                  Edit all speaker names
                </button>
                <SpeakerEditorDialog
                  entries={transcription.dialogue_entries ?? []}
                  src={recordings?.length ? recordings[0].url : undefined}
                  open={speakerEditorOpen}
                  onOpenChange={setSpeakerEditorOpen}
                  description="This will update the transcript and generate a new summary using this summary's template."
                  isBusy={isSavingSpeakers || isGenerating}
                  onSaveAndGenerate={handleSaveSpeakersAndGenerate}
                  cancelLabel="Close"
                />
                <AiEditPopover
                  minuteId={editState.minuteId}
                  minuteVersionId={editState.minuteVersionId}
                  onSuccess={editState.onSuccess}
                />
                <button
                  type="button"
                  className="govuk-button govuk-button--secondary sm:mb-0"
                  onClick={handleDiscard}
                >
                  Discard
                </button>
                <button
                  type="submit"
                  form="summary-edit-form"
                  className="govuk-button sm:mb-0"
                >
                  <Save className="size-4" /> Save
                </button>
              </div>
            </div>
          )}
        </div>
      </div>
      <div className="flex min-h-0 w-full flex-1 flex-col">
        <div
          ref={summaryLayoutRef}
          className="flex min-h-0 flex-1 flex-col overflow-y-auto md:flex-row md:overflow-visible"
        >
          {!editState?.isEditable && showQAndASidePanel && (
            <div className="md:hidden">
              <QAndASidePanel
                onClose={closeQAndASidePanel}
                submittedTerm={submittedTerm}
                transcriptionId={transcriptionId}
                questionId={questionId}
                dialogueEntries={transcription.dialogue_entries ?? []}
                askFailed={askFailed}
                onRetry={retryQuestion}
              />
            </div>
          )}
          <div
            tabIndex={0}
            role="region"
            aria-label="Summary content"
            className={`md:min-h-0 md:flex-1 md:overflow-y-auto ${
              editState?.isEditable ? 'govuk-!-padding-4 bg-[#f3f3f3]' : ''
            }`}
          >
            {!editState?.isEditable && showQAndASidePanel && (
              <div className="hidden md:block">
                <SkipLink
                  href="#ai-summary-title"
                  onClick={(event) => {
                    event.preventDefault()
                    document.getElementById('ai-summary-title')?.focus()
                  }}
                >
                  {submittedTerm
                    ? 'Skip to AI summary'
                    : 'Skip to search history'}
                </SkipLink>
              </div>
            )}
            <div
              className="govuk-width-container govuk-width-container--with-secondary-nav"
              id="tour-summary"
            >
              {editState?.isEditable ? (
                <form
                  id="summary-edit-form"
                  className="govuk-form-group govuk-!-margin-bottom-6 govuk-!-margin-top-4"
                  onSubmit={handleSave}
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
                    className="govuk-input bg-white"
                    type="text"
                    placeholder="Add title"
                    {...editForm.register('title')}
                  />
                  <div className="govuk-!-margin-top-6">
                    <FormProvider {...editForm}>
                      <MeetingTimeField variant="edit" />
                    </FormProvider>
                  </div>
                </form>
              ) : (
                <>
                  <h1 className="govuk-heading-l govuk-!-margin-top-4 govuk-!-margin-bottom-2">
                    {transcription.title}
                  </h1>
                  <p className="govuk-body govuk-hint govuk-!-margin-bottom-4">
                    {formatMeetingTime(
                      new Date(transcription.meeting_datetime)
                    )}
                  </p>
                </>
              )}
              {!minute ? (
                <p className="govuk-body">Summary not found.</p>
              ) : (
                <>
                  <div className="govuk-grid-row">
                    <div className="govuk-grid-column-full govuk-!-margin-bottom-8">
                      <MinuteEditor
                        key={minute.id}
                        transcription={transcription}
                        minute={minute}
                        onExportStateChange={setExportState}
                        onEditStateChange={setEditState}
                      />
                    </div>
                  </div>
                </>
              )}
            </div>
          </div>
          {!editState?.isEditable && showQAndASidePanel && (
            <>
              <ResizeHandle panelId="q-and-a-panel" {...handleProps} />
              <div
                id="q-and-a-panel"
                className="hidden min-w-0 shrink-0 overflow-y-auto md:block"
                style={qAndAPanelStyle}
              >
                <QAndASidePanel
                  onClose={closeQAndASidePanel}
                  submittedTerm={submittedTerm}
                  transcriptionId={transcriptionId}
                  focusable
                  questionId={questionId}
                  dialogueEntries={transcription.dialogue_entries ?? []}
                  askFailed={askFailed}
                  onRetry={retryQuestion}
                />
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  )
}
