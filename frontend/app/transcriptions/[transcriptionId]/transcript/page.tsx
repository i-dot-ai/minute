'use client'

import { SpeakerEditor } from '@/app/transcriptions/[transcriptionId]/TranscriptionTab/SpeakerEditor'
import { SpeakerNamePopover } from '@/app/transcriptions/[transcriptionId]/TranscriptionTab/SpeakerNamePopover'
import { DialogueEntryForm } from '@/types/transcriptions'
import { ExportTranscriptDialog } from '@/app/transcriptions/[transcriptionId]/TranscriptionTab/ExportTranscriptDialog'
import { formatTime } from '@/components/audio/audio-player'
import { ProcessingCard } from '@/components/processing-card'
import {
  formatMeetingTime,
  MeetingTime,
  MeetingTimeField,
  toMeetingTime,
} from '@/components/audio/meeting-time-field'
import { useRenameTranscription } from '@/components/recent-meetings/rename-transcription'
import { useSaveMeetingTime } from '@/hooks/use-save-meeting-time'
import { useSaveTranscription } from '@/hooks/use-save-transcription'
import { usePanelResize } from '@/hooks/use-panel-resize'
import {
  TranscriptMatch,
  useTranscriptSearch,
} from '@/hooks/use-transcript-search'
import {
  readTranscriptQuestionHash,
  readTranscriptSearchHash,
  transcriptSearchHash,
} from '@/lib/search-privacy'
import {
  createQuestionAnswerTranscriptionsTranscriptionIdQuestionsPostMutation,
  listQuestionAnswersTranscriptionsTranscriptionIdQuestionsGetQueryKey,
  listQuestionAnswersTranscriptionsTranscriptionIdQuestionsGetOptions,
  getRecordingsForTranscriptionTranscriptionsTranscriptionIdRecordingsGetOptions,
  getTranscriptionTranscriptionsTranscriptionIdGetOptions,
} from '@/lib/client/@tanstack/react-query.gen'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  ArrowDown,
  Loader2,
  Pause,
  Pencil,
  Play,
  Save,
  CircleUserRound,
  CircleArrowRight,
  Search,
  ArrowUp,
} from 'lucide-react'
import Link from 'next/link'
import { useRouter } from 'next/navigation'
import posthog from 'posthog-js'
import { Fragment, Ref, use, useEffect, useMemo, useRef, useState } from 'react'
import { FormProvider, useFieldArray, useForm } from 'react-hook-form'
import { NewMinuteDialog } from '@/app/transcriptions/[transcriptionId]/MinuteTab/NewMinuteDialog'
import QAndASidePanel from '@/components/search/qAndASidePanel'
import InPageSearchResults from '@/components/search/inPageSearchResults'
import { ResizeHandle } from '@/components/ui/resize-handle'
import { SkipLink } from '@i-dot-ai-npm/component-library-react'

export default function TranscriptPage({
  params,
}: {
  params: Promise<{ transcriptionId: string }>
}) {
  const { transcriptionId } = use(params)
  const router = useRouter()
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
  const { data: questionHistory } = useQuery(
    listQuestionAnswersTranscriptionsTranscriptionIdQuestionsGetOptions({
      path: { transcription_id: transcriptionId },
      query: { page_size: 50 },
    })
  )

  const [isEditing, setIsEditing] = useState(false)
  const [draftTitle, setDraftTitle] = useState('')
  const [submittedTerm, setSubmittedTerm] = useState('')
  const [showQAndASidePanel, setShowQAndASidePanel] = useState(false)
  const [questionId, setQuestionId] = useState<string>()
  const {
    containerRef: transcriptLayoutRef,
    panelStyle: qAndAPanelStyle,
    handleProps,
  } = usePanelResize()
  const queryClient = useQueryClient()
  const hasQuestionHistory = questionHistory?.items.find(
    (item) => item.status !== 'failed'
  )

  const { save: saveTitle, isPending: isSavingTitle } = useRenameTranscription({
    id: transcriptionId,
    title: transcription?.title,
    status: transcription?.status ?? 'completed',
  })

  const methods = useForm<
    DialogueEntryForm & { meeting_datetime?: MeetingTime }
  >({
    defaultValues: { entries: transcription?.dialogue_entries || [] },
    mode: 'onBlur',
  })
  const {
    control,
    register,
    handleSubmit,
    formState: { dirtyFields },
    reset,
    setValue,
  } = methods

  const transcriptionString = useMemo(
    () =>
      (transcription?.dialogue_entries || [])
        .map((entry) => `<p><b>${entry.speaker}:</b> ${entry.text}</p>`)
        .join('\n\n'),
    [transcription?.dialogue_entries]
  )

  useEffect(() => {
    reset({ entries: transcription?.dialogue_entries || [] })
  }, [reset, transcription?.dialogue_entries])

  // A failed or no-speech transcription has no transcript to show; the index page owns the
  // failure UI (retry / download), so send the user there.
  useEffect(() => {
    if (
      transcription?.status === 'failed' ||
      transcription?.no_speech_detected
    ) {
      router.replace(`/transcriptions/${transcriptionId}`)
    }
  }, [
    transcription?.status,
    transcription?.no_speech_detected,
    router,
    transcriptionId,
  ])

  const { saveTranscription } = useSaveTranscription(transcriptionId)
  const { save: saveMeetingTime } = useSaveMeetingTime(transcriptionId)

  const startEditing = () => {
    setDraftTitle(transcription?.title ?? '')
    if (transcription?.meeting_datetime) {
      setValue(
        'meeting_datetime',
        toMeetingTime(new Date(transcription.meeting_datetime))
      )
    }
    search('')
    setIsEditing(true)
  }

  const handleSave = handleSubmit(async (data) => {
    try {
      await saveTranscription(data)
      if (dirtyFields.entries) {
        posthog.capture('transcript_text_edited')
      }
      if (draftTitle !== (transcription?.title ?? '')) {
        saveTitle(draftTitle)
      }
      saveMeetingTime(data.meeting_datetime, transcription?.meeting_datetime)
      reset(data)
      setIsEditing(false)
    } catch {
      // keep edit mode open so changes are not lost
    }
  })

  const handleDiscard = () => {
    reset({ entries: transcription?.dialogue_entries || [] })
    setIsEditing(false)
  }

  const { fields, update } = useFieldArray({ control, name: 'entries' })

  const { data: recordings } = useQuery({
    ...getRecordingsForTranscriptionTranscriptionsTranscriptionIdRecordingsGetOptions(
      { path: { transcription_id: transcriptionId } }
    ),
  })

  const audioEls = useRef<Set<HTMLAudioElement>>(new Set())
  const playingRef = useRef<HTMLDivElement | null>(null)
  const [time, setTime] = useState(0)
  const [isAudioPlaying, setIsAudioPlaying] = useState(false)
  const [playingOffscreen, setPlayingOffscreen] = useState<
    'above' | 'below' | null
  >(null)
  const playingIndex = time
    ? fields.findLastIndex((entry) => time >= entry.start_time)
    : -1

  useEffect(() => {
    const playing = playingRef.current
    if (!playing) return setPlayingOffscreen(null)
    const observer = new IntersectionObserver(([entry]) =>
      setPlayingOffscreen(
        entry.isIntersecting
          ? null
          : entry.boundingClientRect.top < window.innerHeight / 2
            ? 'above'
            : 'below'
      )
    )
    observer.observe(playing)
    return () => observer.disconnect()
  }, [playingIndex])

  const registerAudio = (el: HTMLAudioElement | null) => {
    if (el) {
      audioEls.current.add(el)
    }
  }

  const getAudioEls = () => {
    const els = [...audioEls.current].filter((el) => el.isConnected)
    audioEls.current = new Set(els)
    return els
  }

  // The page renders separate audio elements for desktop and mobile layouts,
  // so playback must always target the one that is currently visible
  const getActiveAudio = () => {
    const els = getAudioEls()
    return els.find((el) => el.offsetParent !== null) ?? els[0] ?? null
  }

  const audioHandlers = {
    onSeeked: () => delayedScroll(),
    onTimeUpdate: (e: React.SyntheticEvent<HTMLAudioElement>) =>
      setTime(e.currentTarget.currentTime),
    onPlay: (e: React.SyntheticEvent<HTMLAudioElement>) => {
      const current = e.currentTarget
      getAudioEls().forEach((el) => {
        if (el !== current && !el.paused) {
          el.pause()
        }
      })
      setIsAudioPlaying(true)
    },
    onPause: () => setIsAudioPlaying(getAudioEls().some((el) => !el.paused)),
  }

  const scrollToPlaying = () => {
    if (playingRef.current) {
      playingRef.current.scrollIntoView({
        block: 'center',
        behavior: 'smooth',
      })
    }
  }

  const hasRecordings = !!recordings && !!recordings.length

  const playFrom = (time: number) => {
    const audio = getActiveAudio()
    if (!audio) return
    audio.currentTime = time
    audio.play()
  }

  const [searchTerm, setSearchTerm] = useState('')
  const [currentMatchIndex, setCurrentMatchIndex] = useState(0)
  const currentMatchRef = useRef<HTMLElement | null>(null)
  const searchInputRef = useRef<HTMLInputElement>(null)
  const [shortcutLabel, setShortcutLabel] = useState<string | null>(null)
  const matches = useTranscriptSearch(
    transcription?.dialogue_entries,
    submittedTerm
  )
  const currentMatch = matches[currentMatchIndex]
  const matchesByEntry = useMemo(() => {
    const grouped = new Map<number, TranscriptMatch[]>()
    for (const match of matches) {
      const entryMatches = grouped.get(match.entryIndex)
      if (entryMatches) entryMatches.push(match)
      else grouped.set(match.entryIndex, [match])
    }
    return grouped
  }, [matches])

  useEffect(() => {
    const readHash = () => {
      const term = readTranscriptSearchHash(window.location.hash)
      const id = readTranscriptQuestionHash(window.location.hash)
      setSearchTerm(term)
      setSubmittedTerm(term.trim())
      setQuestionId(id)
      setShowQAndASidePanel(!!id)
      setCurrentMatchIndex(0)
    }
    readHash()
    window.addEventListener('hashchange', readHash)
    return () => window.removeEventListener('hashchange', readHash)
  }, [])

  useEffect(() => {
    setShortcutLabel(
      /Mac|iPhone|iPad/.test(navigator.platform) ? '⌘K' : 'Ctrl K'
    )

    const focusSearch = (e: KeyboardEvent) => {
      const input = searchInputRef.current
      if (!input || !(e.metaKey || e.ctrlKey) || e.key.toLowerCase() !== 'k')
        return
      e.preventDefault()
      input.select()
    }
    window.addEventListener('keydown', focusSearch)
    return () => window.removeEventListener('keydown', focusSearch)
  }, [])

  useEffect(() => {
    currentMatchRef.current?.scrollIntoView({
      block: 'center',
      behavior: 'smooth',
    })
  }, [currentMatch, fields])

  const search = (term: string) => {
    setSearchTerm(term)
    setSubmittedTerm('')
    setQuestionId(undefined)
    setShowQAndASidePanel(false)
    setCurrentMatchIndex(0)
    window.history.replaceState(null, '', window.location.pathname)
  }

  const goToMatch = (step: 1 | -1) =>
    setCurrentMatchIndex(
      (index) => (index + step + matches.length) % matches.length
    )

  const { mutate: askQuestion, isError: askFailed } = useMutation(
    createQuestionAnswerTranscriptionsTranscriptionIdQuestionsPostMutation()
  )

  const ask = (term: string) =>
    askQuestion(
      { path: { transcription_id: transcriptionId }, body: { question: term } },
      {
        onSuccess: (qa) => {
          queryClient.invalidateQueries({
            queryKey:
              listQuestionAnswersTranscriptionsTranscriptionIdQuestionsGetQueryKey(
                { path: { transcription_id: transcriptionId } }
              ),
          })
          // A history click or cleared search since asking wins over this response
          if (window.location.hash !== transcriptSearchHash(term)) return
          setQuestionId(qa.id)
          window.history.replaceState(
            null,
            '',
            transcriptSearchHash(term, qa.id)
          )
        },
      }
    )

  const retryQuestion = () => {
    setQuestionId(undefined)
    window.history.replaceState(null, '', transcriptSearchHash(submittedTerm))
    ask(submittedTerm)
  }

  const handleSearchSubmit = (e: React.FormEvent) => {
    e.preventDefault()
    const term = searchTerm.trim()
    if (!term) return search('')
    if (term === submittedTerm) {
      if (matches.length) goToMatch(1)
      return
    }
    setSubmittedTerm(term)
    setQuestionId(undefined)
    ask(term)
    setShowQAndASidePanel(true)
    setCurrentMatchIndex(0)
    window.history.replaceState(null, '', transcriptSearchHash(term))
  }

  const delayedScroll = () =>
    new Promise((resolve) => setTimeout(resolve, 100)).then(scrollToPlaying)

  if (isLoading) {
    return (
      <div className="govuk-main-wrapper govuk-width-container govuk-width-container--with-secondary-nav">
        <div className="govuk-grid-row">
          <div className="govuk-grid-column-full">
            <div className="flex items-center gap-2">
              <Loader2 className="animate-spin" />
              <p className="govuk-body govuk-!-margin-bottom-0">Loading...</p>
            </div>
          </div>
        </div>
      </div>
    )
  }

  if (!transcription) {
    return (
      <div className="govuk-main-wrapper govuk-width-container govuk-width-container--with-secondary-nav">
        <div className="govuk-grid-row">
          <div className="govuk-grid-column-full">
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
        </div>
      </div>
    )
  }

  if (
    transcription.status &&
    ['awaiting_start', 'in_progress'].includes(transcription.status)
  ) {
    return (
      <div className="govuk-main-wrapper govuk-width-container govuk-width-container--with-secondary-nav">
        <div className="govuk-grid-row">
          <div className="govuk-grid-column-three-quarters">
            <nav className="govuk-breadcrumbs" aria-label="Breadcrumb">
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
            <h1 className="govuk-heading-l govuk-!-margin-bottom-2 govuk-!-margin-top-4">
              Generating transcript
            </h1>
            <p className="govuk-body">
              The transcription is being processed. Return later to view the
              transcript.
            </p>
            <ProcessingCard
              className="govuk-!-margin-top-5"
              heading="Transcribing"
            />
            {hasRecordings && (
              <>
                <h2 className="govuk-heading-m govuk-!-margin-top-6">Audio</h2>
                <audio controls src={recordings[0].url} className="w-full" />
              </>
            )}
          </div>
        </div>
      </div>
    )
  }

  return (
    <FormProvider {...methods}>
      <div className="flex h-full flex-col">
        <div className="govuk-!-padding-bottom-4 govuk-!-padding-top-4 shrink-0 border-b border-(--govuk-border-colour) bg-white">
          <div className="govuk-width-container govuk-width-container--with-secondary-nav">
            <div className="flex-wrap sm:flex sm:items-center sm:justify-between">
              {!isEditing ? (
                <nav
                  className="govuk-breadcrumbs govuk-!-margin-top-2 sm:mb-0"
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
              ) : (
                <div className="govuk-button-group govuk-!-margin-bottom-0">
                  <SpeakerEditor
                    transcription={transcription}
                    src={hasRecordings ? recordings[0].url : undefined}
                    onSaved={(data) => {
                      reset(data)
                      setIsEditing(false)
                    }}
                  />
                </div>
              )}
              {hasRecordings && (
                <audio
                  controls
                  src={recordings[0].url}
                  className="mb-4 max-h-11 w-full sm:mx-4 sm:mb-0 sm:flex-1"
                  ref={registerAudio}
                  {...audioHandlers}
                />
              )}
              {!isEditing ? (
                <>
                  <div className="govuk-button-group govuk-!-margin-bottom-0 !items-center justify-end">
                    <Link
                      href={`/transcriptions/${transcriptionId}/summary`}
                      className="govuk-button sm:!hidden"
                    >
                      <CircleArrowRight className="size-4" /> Go to summary
                    </Link>
                    <NewMinuteDialog
                      transcriptionId={transcriptionId}
                      icon
                      buttonClassName="govuk-button govuk-button--secondary sm:!hidden"
                      onCreated={() =>
                        router.push(
                          `/transcriptions/${transcriptionId}/transcript`
                        )
                      }
                    />
                    <ExportTranscriptDialog
                      transcriptionString={transcriptionString}
                      recordings={recordings}
                    />
                    <button
                      type="button"
                      className="transcript-edit-button govuk-button govuk-!-margin-bottom-0 !hidden sm:!flex"
                      onClick={startEditing}
                    >
                      <Pencil className="size-4" /> Edit
                    </button>
                    <button
                      type="button"
                      className="transcript-edit-button govuk-button govuk-button--secondary sm:!hidden"
                      onClick={startEditing}
                    >
                      <Pencil className="size-4" /> Edit
                    </button>
                  </div>
                  <form
                    role="search"
                    className="govuk-form-group govuk-!-margin-bottom-0 relative mt-4 h-[36px] w-full lg:mt-0 lg:mr-[15px] lg:ml-4 lg:w-80 xl:w-106"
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
                      onChange={(e) => setSearchTerm(e.target.value)}
                      onKeyDown={(e) => {
                        if (e.key !== 'Enter' || !e.shiftKey || !matches.length)
                          return
                        e.preventDefault()
                        goToMatch(-1)
                      }}
                    />
                  </form>
                </>
              ) : (
                <div className="govuk-button-group govuk-!-margin-bottom-0 justify-end">
                  <button
                    type="button"
                    className="govuk-button govuk-button--secondary govuk-!-margin-bottom-0"
                    onClick={handleDiscard}
                  >
                    Discard
                  </button>
                  <button
                    type="button"
                    className="govuk-button govuk-!-margin-bottom-0"
                    onClick={handleSave}
                    disabled={isSavingTitle}
                  >
                    <Save className="size-4" /> Save
                  </button>
                </div>
              )}
            </div>
            {!isEditing && (submittedTerm || hasQuestionHistory) && (
              <InPageSearchResults
                historyOnlyVersion={!submittedTerm}
                goToMatch={goToMatch}
                showQAndASidePanel={showQAndASidePanel}
                openQAndASidePanel={() => {
                  if (!questionId && submittedTerm) ask(submittedTerm)
                  setShowQAndASidePanel(true)
                }}
                matches={matches}
                currentMatchIndex={currentMatchIndex}
                searchInputRef={searchInputRef}
                search={search}
              />
            )}
          </div>
        </div>
        <div className="flex min-h-0 w-full flex-1 flex-col">
          <div
            ref={transcriptLayoutRef}
            className="flex min-h-0 flex-1 flex-col overflow-y-auto md:flex-row md:overflow-visible"
          >
            {!isEditing && showQAndASidePanel && (
              <div className="md:hidden">
                <QAndASidePanel
                  onClose={() => setShowQAndASidePanel(false)}
                  submittedTerm={submittedTerm}
                  transcriptionId={transcriptionId}
                  questionId={questionId}
                  dialogueEntries={transcription.dialogue_entries ?? []}
                  onPlay={hasRecordings ? playFrom : undefined}
                  askFailed={askFailed}
                  onRetry={retryQuestion}
                />
              </div>
            )}
            <div className="md:min-h-0 md:flex-1 md:overflow-y-auto">
              {!isEditing && showQAndASidePanel && (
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
              <div className="govuk-width-container govuk-width-container--with-secondary-nav">
                <div
                  className={`govuk-grid-row ${isEditing ? 'bg-(--govuk-surface-background-colour)' : ''}`}
                >
                  <div className="govuk-grid-column-full">
                    {isEditing ? (
                      <div className="govuk-form-group govuk-!-padding-top-4">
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
                          value={draftTitle}
                          onChange={(e) => setDraftTitle(e.target.value)}
                        />
                        <div className="govuk-!-margin-top-6">
                          <MeetingTimeField variant="edit" />
                        </div>
                      </div>
                    ) : (
                      <>
                        <h1 className="govuk-heading-m govuk-!-margin-top-4 govuk-!-margin-bottom-2">
                          {transcription.title}
                        </h1>
                        <p className="govuk-body govuk-hint govuk-!-margin-bottom-4">
                          {formatMeetingTime(
                            new Date(transcription.meeting_datetime)
                          )}
                        </p>
                      </>
                    )}
                    <form onSubmit={handleSave}>
                      <div className="flex flex-col gap-6">
                        {fields.map((entry, index) => {
                          const isPlaying = index === playingIndex
                          return (
                            <div
                              id={`entry-${index}`}
                              className={`govuk-!-margin-bottom-4 govuk-!-padding-top-4 govuk-!-padding-bottom-4 ${isPlaying ? 'bg-[#d2e2f1]' : ''}`}
                              key={index}
                              ref={isPlaying ? playingRef : null}
                            >
                              <div className="flex justify-between">
                                <div className="govuk-!-margin-bottom-3 govuk-!-padding-top-1 flex items-center gap-2">
                                  <CircleUserRound />
                                  <h2
                                    className={`govuk-heading-s govuk-!-margin-bottom-0 ${isPlaying ? '' : 'govuk-!-font-weight-regular'}`}
                                  >
                                    {entry.speaker}
                                  </h2>

                                  {isEditing && (
                                    <SpeakerNamePopover
                                      entry={entry}
                                      index={index}
                                      update={update}
                                    />
                                  )}
                                </div>
                                <div className="govuk-button-group govuk-!-margin-right-0 govuk-!-margin-bottom-0">
                                  {hasRecordings && (
                                    <button
                                      type="button"
                                      onClick={() => {
                                        const audio = getActiveAudio()
                                        if (!audio) return
                                        if (isPlaying && !audio.paused) {
                                          audio.pause()
                                          return
                                        }
                                        if (!isPlaying) {
                                          audio.currentTime = entry.start_time
                                        }
                                        audio.play()
                                      }}
                                      className={`govuk-button ${isPlaying ? 'govuk-button--inverse' : 'govuk-button--secondary'}`}
                                    >
                                      {isPlaying && isAudioPlaying ? (
                                        <Pause className="size-4" />
                                      ) : (
                                        <Play className="size-4" />
                                      )}
                                      <span className="govuk-visually-hidden">
                                        {isPlaying && isAudioPlaying
                                          ? 'Pause section from '
                                          : 'Play section from '}
                                      </span>
                                      {formatTime(entry.start_time)}
                                    </button>
                                  )}
                                </div>
                              </div>
                              {isEditing ? (
                                <textarea
                                  className="govuk-textarea govuk-!-margin-bottom-0 bg-white"
                                  id={`transcript-entry-${index}`}
                                  aria-label={`Transcript text for entry ${index + 1}`}
                                  {...register(`entries.${index}.text`)}
                                />
                              ) : (
                                <p className="govuk-body govuk-!-margin-bottom-0">
                                  <HighlightedText
                                    text={entry.text}
                                    matches={matchesByEntry.get(index) ?? []}
                                    currentMatch={currentMatch}
                                    currentMatchRef={currentMatchRef}
                                  />
                                </p>
                              )}
                            </div>
                          )
                        })}
                      </div>
                    </form>
                  </div>
                </div>
              </div>
            </div>
            {!isEditing && showQAndASidePanel && (
              <>
                <ResizeHandle panelId="q-and-a-panel" {...handleProps} />
                <div
                  id="q-and-a-panel"
                  className="hidden min-w-0 shrink-0 overflow-y-auto md:block"
                  style={qAndAPanelStyle}
                >
                  <QAndASidePanel
                    onClose={() => setShowQAndASidePanel(false)}
                    submittedTerm={submittedTerm}
                    transcriptionId={transcriptionId}
                    focusable
                    questionId={questionId}
                    dialogueEntries={transcription.dialogue_entries ?? []}
                    onPlay={hasRecordings ? playFrom : undefined}
                    askFailed={askFailed}
                    onRetry={retryQuestion}
                  />
                </div>
              </>
            )}
          </div>
        </div>
        {isAudioPlaying && playingOffscreen && (
          <div className="govuk-!-padding-top-3 govuk-!-padding-bottom-3 fixed inset-x-0 bottom-0 z-10 shrink-0 border-t border-(--govuk-border-colour) bg-white sm:static">
            <div className="govuk-width-container govuk-width-container--with-secondary-nav flex justify-center">
              <button
                type="button"
                onClick={scrollToPlaying}
                className="govuk-link govuk-link--no-visited-state govuk-body-s govuk-!-margin-0 flex cursor-pointer items-center gap-2 text-(--govuk-link-colour)!"
              >
                {playingOffscreen === 'above' ? (
                  <ArrowUp className="size-4" aria-hidden="true" />
                ) : (
                  <ArrowDown className="size-4" aria-hidden="true" />
                )}
                Scroll to current section
              </button>
            </div>
          </div>
        )}
      </div>
    </FormProvider>
  )
}

function HighlightedText({
  text,
  matches,
  currentMatch,
  currentMatchRef,
}: {
  text: string
  matches: TranscriptMatch[]
  currentMatch?: TranscriptMatch
  currentMatchRef: Ref<HTMLElement>
}) {
  let offset = 0
  return (
    <>
      {matches.map((match) => {
        const before = text.slice(offset, match.start)
        const isCurrent = match === currentMatch
        offset = match.end
        return (
          <Fragment key={match.start}>
            {before}
            <mark
              ref={isCurrent ? currentMatchRef : null}
              className={
                isCurrent
                  ? 'bg-(--govuk-focus-colour) outline-2 outline-(--govuk-focus-text-colour)'
                  : 'bg-[#fff2b3]'
              }
            >
              {text.slice(match.start, match.end)}
            </mark>
          </Fragment>
        )
      })}
      {text.slice(offset)}
    </>
  )
}
