import type { Page } from '@playwright/test'
import type {
  PaginatedQuestionAnswersResponse,
  QuestionAnswer,
  QuestionAnswerCreateRequest,
} from '@/lib/client/types.gen'
import { json } from './general'

// Cites meeting1 entries 0 (00:00) and 1 (00:17).
export const QUESTION_ANSWER = '<p>Students skip on Fridays [0][1].</p>'

/**
 * Stateful question routes: a POST saves the question as question-1,
 * question-2, ... and a GET returns it as completed with QUESTION_ANSWER.
 *
 * Tests can override a single response by registering page.route(...)
 * after mockBackend(page).
 */
export async function routeQuestions(
  page: Page,
  { transcriptionId }: { transcriptionId: string }
): Promise<void> {
  const questions: QuestionAnswer[] = []

  await page.route(
    `**/api/proxy/transcriptions/${transcriptionId}/questions**`,
    (route) => {
      const request = route.request()
      const { pathname } = new URL(request.url())
      const questionId = pathname.split('/questions/')[1]

      if (request.method() === 'POST') {
        const body = request.postDataJSON() as QuestionAnswerCreateRequest
        const question: QuestionAnswer = {
          id: `question-${questions.length + 1}`,
          transcription_id: transcriptionId,
          question: body.question,
          answer: '',
          status: 'awaiting_start',
          error: null,
          created_datetime: new Date().toISOString(),
        }
        questions.unshift(question)
        return route.fulfill(json(202, question))
      }

      if (questionId) {
        const question = questions.find((item) => item.id === questionId)
        if (!question) return route.fulfill(json(404, { detail: 'Not found' }))
        return route.fulfill(
          json(200, {
            ...question,
            status: 'completed',
            answer: QUESTION_ANSWER,
          })
        )
      }

      return route.fulfill(
        json(200, {
          items: questions,
          total_count: questions.length,
          page: 1,
          page_size: 50,
          total_pages: 1,
        } satisfies PaginatedQuestionAnswersResponse)
      )
    }
  )
}
