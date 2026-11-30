'use client'

import { getTranscriptionKeywordsTranscriptionsTranscriptionIdKeywordsGetOptions } from '@/lib/client/@tanstack/react-query.gen'
import { useQuery } from '@tanstack/react-query'
import { useParams } from 'next/navigation'

export default function KeywordsPage() {
  const { transcriptionId } = useParams<{ transcriptionId: string }>()
  const {
    data: keywords,
    isLoading,
    isError,
  } = useQuery({
    ...getTranscriptionKeywordsTranscriptionsTranscriptionIdKeywordsGetOptions({
      path: { transcription_id: transcriptionId },
    }),
    retry: false,
  })

  return (
    <div className="govuk-main-wrapper govuk-width-container govuk-width-container--with-secondary-nav">
      <h1 className="govuk-heading-l">Search keywords</h1>
      {isLoading ? (
        <p className="govuk-body" role="status">
          Loading...
        </p>
      ) : isError ? (
        <p className="govuk-body" role="alert">
          Unable to load search keywords. Check the transcription URL and try
          again.
        </p>
      ) : keywords?.length ? (
        <ul className="flex flex-wrap gap-2" aria-label="Keywords">
          {keywords.map((keyword) => (
            <li
              className="govuk-tag govuk-!-margin-0 govuk-!-font-size-16 govuk-!-font-weight-regular !max-w-full break-words"
              key={keyword}
            >
              {keyword}
            </li>
          ))}
        </ul>
      ) : (
        <p className="govuk-body">No search keywords have been generated.</p>
      )}
    </div>
  )
}
