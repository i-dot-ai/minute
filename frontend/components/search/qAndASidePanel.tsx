import { formatTime } from '@/components/audio/audio-player'
import { LoadingBar } from '@/components/ui/loading-bar'
import { DialogueEntry } from '@/lib/client'
import {
  getQuestionAnswerTranscriptionsTranscriptionIdQuestionsQuestionIdGetOptions,
  listQuestionAnswersTranscriptionsTranscriptionIdQuestionsGetOptions,
} from '@/lib/client/@tanstack/react-query.gen'
import { useQuery } from '@tanstack/react-query'
import { citationRegexWithSpace } from '@/lib/citationRegex'
import { sanitizeTemplateHtml } from '@/lib/sanitise'
import { transcriptSearchHash } from '@/lib/search-privacy'
import { Play, Wand2Icon } from 'lucide-react'
import { useState } from 'react'

const QAndASidePanel = ({
  onClose,
  submittedTerm,
  transcriptionId,
  questionId,
  dialogueEntries,
  onPlay,
  askFailed,
  focusable = false,
  onRetry,
}: {
  submittedTerm: string
  onClose?: () => void
  transcriptionId: string
  questionId?: string
  dialogueEntries: DialogueEntry[]
  onPlay?: (time: number) => void
  askFailed?: boolean
  focusable?: boolean
  onRetry?: () => void
}) => {
  const { data: questionAnswer, isError: isAnswerError } = useQuery({
    ...getQuestionAnswerTranscriptionsTranscriptionIdQuestionsQuestionIdGetOptions(
      {
        path: {
          transcription_id: transcriptionId,
          question_id: questionId ?? '',
        },
      }
    ),
    enabled: !!questionId,
    refetchInterval: (query) =>
      query.state.status === 'error' ||
      ['completed', 'failed'].includes(query.state.data?.status ?? '')
        ? false
        : 2000,
  })

  const moments = [
    ...new Set(
      [...(questionAnswer?.answer ?? '').matchAll(citationRegexWithSpace)].map(
        (match) => Number(match[2])
      )
    ),
  ]
    .map((index) => ({ index, entry: dialogueEntries[index] }))
    .filter(({ entry }) => entry)

  const { data: history } = useQuery(
    listQuestionAnswersTranscriptionsTranscriptionIdQuestionsGetOptions({
      path: { transcription_id: transcriptionId },
      // shortcut: the API caps page_size at 50, so older questions are not shown; add paging if users ask more
      query: { page_size: 50 },
    })
  )
  const [showAllHistory, setShowAllHistory] = useState(false)
  const hasFailed =
    (askFailed && !questionId) ||
    isAnswerError ||
    questionAnswer?.status === 'failed'

  const pastQuestions =
    history?.items.filter((item) => item.status !== 'failed') ?? []

  return (
    <aside
      aria-label="AI search results"
      className="govuk-!-padding-4 govuk-!-padding-right-6 min-h-full border-l border-(--govuk-border-colour) bg-[#f3f3f3] md:border-l-0"
    >
      <div className="flex items-start justify-between">
        <h2
          className="govuk-heading-m !flex items-center gap-2"
          id={focusable ? 'ai-summary-title' : undefined}
          tabIndex={focusable ? -1 : undefined}
        >
          {submittedTerm ? (
            <>
              <Wand2Icon className="size-5" />
              AI summary
            </>
          ) : (
            'Search history'
          )}
        </h2>
        <button
          className="govuk-link govuk-!-margin-left-4 text-(--govuk-text-colour)"
          onClick={onClose}
        >
          Close
        </button>
      </div>
      {submittedTerm && (
        <>
          <p className="govuk-body-s">
            Query: <strong>{submittedTerm}</strong>
          </p>
          {hasFailed ? (
            <div className="govuk-!-margin-top-7">
              <p className="govuk-error-message">
                Summary failed, please try again later
              </p>
              {onRetry && (
                <button
                  type="button"
                  className="govuk-button govuk-button--secondary"
                  onClick={onRetry}
                >
                  Try again
                </button>
              )}
            </div>
          ) : questionAnswer?.status === 'completed' ? (
            <>
              <div
                className="govuk-body"
                // nosec: answer is sanitised with DOMPurify (sanitizeTemplateHtml) and nh3 on the backend
                dangerouslySetInnerHTML={{
                  __html: sanitizeTemplateHtml(
                    (questionAnswer.answer ?? '').replace(
                      citationRegexWithSpace,
                      ''
                    )
                  ),
                }}
              />
              {moments.length > 0 && (
                <>
                  <h3 className="govuk-heading-s">Moments</h3>
                  <ul className="govuk-list border-t border-(--govuk-border-colour)">
                    {moments.map(({ index, entry }) => (
                      <li
                        key={entry.start_time}
                        className="govuk-!-padding-bottom-2 govuk-!-padding-top-2 flex items-start gap-4 border-b border-(--govuk-border-colour)"
                      >
                        {onPlay ? (
                          <button
                            type="button"
                            className="govuk-button govuk-button--secondary govuk-!-margin-0"
                            onClick={() => onPlay(entry.start_time)}
                          >
                            <Play className="size-4" />
                            <span className="govuk-visually-hidden">
                              Play from{' '}
                            </span>
                            {formatTime(entry.start_time)}
                          </button>
                        ) : (
                          <span className="govuk-body-s govuk-!-margin-0">
                            {formatTime(entry.start_time)}
                          </span>
                        )}
                        <button
                          type="button"
                          className="govuk-link govuk-link--no-underline line-clamp-3 text-left text-(--govuk-link-colour)"
                          onClick={() =>
                            document
                              .getElementById(`entry-${index}`)
                              ?.scrollIntoView({
                                block: 'center',
                                behavior: 'smooth',
                              })
                          }
                        >
                          &ldquo;{entry.text}&rdquo;
                        </button>
                      </li>
                    ))}
                  </ul>
                </>
              )}
              <p className="govuk-hint govuk-!-font-size-16">
                Generated from the transcript. Check the transcript manually
                before you use them.
              </p>
            </>
          ) : (
            <div className="govuk-!-margin-top-7">
              <p className="govuk-body-s">Generating answer...</p>
              <LoadingBar />
            </div>
          )}
        </>
      )}

      {pastQuestions.length > 0 && (
        <>
          {submittedTerm && (
            <h3 className="govuk-heading-s govuk-!-margin-top-9">
              Search history
            </h3>
          )}
          <ul className="govuk-list">
            {(showAllHistory ? pastQuestions : pastQuestions.slice(0, 5)).map(
              (item) => (
                <li key={item.id}>
                  <a
                    href={transcriptSearchHash(item.question, item.id)}
                    className="govuk-link govuk-link--no-visited-state"
                  >
                    {item.question}
                  </a>
                  {item.created_datetime && (
                    <p className="govuk-body-s">
                      {new Date(item.created_datetime).toLocaleString('en-GB', {
                        day: 'numeric',
                        month: 'short',
                        hour: '2-digit',
                        minute: '2-digit',
                      })}
                    </p>
                  )}
                </li>
              )
            )}
          </ul>
          {pastQuestions.length > 5 && (
            <button
              type="button"
              className="govuk-link govuk-link--no-visited-state govuk-!-font-size-16 text-(--govuk-link-colour)"
              aria-expanded={showAllHistory}
              onClick={() => setShowAllHistory((showAll) => !showAll)}
            >
              {showAllHistory
                ? 'Show fewer'
                : `Show all (${pastQuestions.length})`}
            </button>
          )}
        </>
      )}
    </aside>
  )
}

export default QAndASidePanel
