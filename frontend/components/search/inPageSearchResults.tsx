import { TranscriptMatch } from '@/hooks/use-transcript-search'
import { ArrowDown, ArrowUp } from 'lucide-react'
import { RefObject } from 'react'

const InPageSearchResults = ({
  goToMatch,
  currentMatchIndex,
  matches,
  showQAndASidePanel,
  openQAndASidePanel,
  historyOnlyVersion = false,
}: {
  search: (term: string) => void
  searchInputRef: RefObject<HTMLInputElement>
  goToMatch: (step: 1 | -1) => void
  currentMatchIndex: number
  matches: TranscriptMatch[]
  showQAndASidePanel: boolean
  openQAndASidePanel: () => void
  historyOnlyVersion?: boolean
}) => {
  if (!matches.length && showQAndASidePanel) {
    return null
  }
  return (
    <div className="govuk-!-margin-top-4 flex items-center justify-end">
      {!showQAndASidePanel && (
        <button
          className="govuk-link govuk-!-margin-left-2 text-(--govuk-link-colour)"
          onClick={openQAndASidePanel}
        >
          {' '}
          {historyOnlyVersion ? 'Open search history' : 'Open AI summary'}
        </button>
      )}
      {matches.length > 0 && (
        <>
          <p
            className="govuk-body govuk-!-margin-bottom-0 govuk-!-margin-right-4 govuk-!-margin-left-4"
            aria-live="polite"
          >
            {`Exact match: ${currentMatchIndex + 1} of ${matches.length}`}
          </p>
          <div className="govuk-button-group govuk-!-margin-0 flex-row! gap-2">
            <button
              type="button"
              className="govuk-button govuk-button--tertiary govuk-!-margin-0"
              onClick={() => goToMatch(-1)}
            >
              <ArrowUp className="size-4" />
              <span className="govuk-visually-hidden">Previous match</span>
            </button>

            <button
              type="button"
              className="govuk-button govuk-button--tertiary govuk-!-margin-0"
              onClick={() => goToMatch(1)}
            >
              <ArrowDown className="size-4" />
              <span className="govuk-visually-hidden">Next match</span>
            </button>
          </div>
        </>
      )}
    </div>
  )
}

export default InPageSearchResults
