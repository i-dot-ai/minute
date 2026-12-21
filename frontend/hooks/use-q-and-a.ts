import {
  createQuestionAnswerTranscriptionsTranscriptionIdQuestionsPostMutation,
  listQuestionAnswersTranscriptionsTranscriptionIdQuestionsGetQueryKey,
  listQuestionAnswersTranscriptionsTranscriptionIdQuestionsGetOptions,
} from '@/lib/client/@tanstack/react-query.gen'
import {
  readTranscriptQuestionHash,
  readTranscriptSearchHash,
  transcriptSearchHash,
} from '@/lib/search-privacy'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'

export function useQAndA(transcriptionId: string, onSearchChange?: () => void) {
  const [searchTerm, setSearchTerm] = useState('')
  const [submittedTerm, setSubmittedTerm] = useState('')
  const [questionId, setQuestionId] = useState<string>()
  const [showQAndASidePanel, setShowQAndASidePanel] = useState(false)
  const [shortcutLabel, setShortcutLabel] = useState<string | null>(null)
  const searchInputRef = useRef<HTMLInputElement>(null)
  const onSearchChangeRef = useRef(onSearchChange)
  onSearchChangeRef.current = onSearchChange

  const queryClient = useQueryClient()
  const { data: questionHistory } = useQuery(
    listQuestionAnswersTranscriptionsTranscriptionIdQuestionsGetOptions({
      path: { transcription_id: transcriptionId },
      query: { page_size: 50 },
    })
  )
  const hasQuestionHistory = questionHistory?.items.some(
    (item) => item.status !== 'failed'
  )

  useEffect(() => {
    const readHash = () => {
      if (window.location.hash.startsWith('#entry-')) return

      const term = readTranscriptSearchHash(window.location.hash)
      const id = readTranscriptQuestionHash(window.location.hash)
      setSearchTerm(term)
      setSubmittedTerm(term.trim())
      setQuestionId(id)
      setShowQAndASidePanel(!!id)
      onSearchChangeRef.current?.()
    }
    readHash()
    window.addEventListener('hashchange', readHash)
    return () => window.removeEventListener('hashchange', readHash)
  }, [])

  useEffect(() => {
    setShortcutLabel(
      /Mac|iPhone|iPad/.test(navigator.platform) ? '⌘K' : 'Ctrl K'
    )

    const focusSearch = (event: KeyboardEvent) => {
      const input = searchInputRef.current
      if (
        !input ||
        !(event.metaKey || event.ctrlKey) ||
        event.key.toLowerCase() !== 'k'
      )
        return
      event.preventDefault()
      input.select()
    }
    window.addEventListener('keydown', focusSearch)
    return () => window.removeEventListener('keydown', focusSearch)
  }, [])

  const {
    mutate: askQuestion,
    isError: askFailed,
    isPending: isAsking,
  } = useMutation(
    createQuestionAnswerTranscriptionsTranscriptionIdQuestionsPostMutation()
  )

  const search = (term: string) => {
    setSearchTerm(term)
    setSubmittedTerm('')
    setQuestionId(undefined)
    setShowQAndASidePanel(false)
    onSearchChangeRef.current?.()
    window.history.replaceState(
      null,
      '',
      window.location.pathname + window.location.search
    )
  }

  const ask = (term: string) => {
    setSubmittedTerm(term)
    setQuestionId(undefined)
    setShowQAndASidePanel(true)
    onSearchChangeRef.current?.()
    window.history.replaceState(null, '', transcriptSearchHash(term))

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
  }

  const openQAndASidePanel = () => {
    if (!questionId && submittedTerm && !isAsking) {
      ask(submittedTerm)
      return
    }
    setShowQAndASidePanel(true)
  }

  return {
    searchTerm,
    setSearchTerm,
    submittedTerm,
    questionId,
    showQAndASidePanel,
    openQAndASidePanel,
    closeQAndASidePanel: () => setShowQAndASidePanel(false),
    hasQuestionHistory,
    ask,
    retryQuestion: () => ask(submittedTerm),
    askFailed,
    search,
    searchInputRef,
    shortcutLabel,
  }
}
