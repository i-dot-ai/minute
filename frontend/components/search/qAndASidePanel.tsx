import { LoadingBar } from '@/components/ui/loading-bar'
import { Play, Wand2Icon } from 'lucide-react'
import Link from 'next/link'
import { useEffect, useState } from 'react'

const QAndASidePanel = ({
  onClose,
  submittedTerm,
}: {
  submittedTerm: string
  onClose?: () => void
}) => {
  const [isGenerating, setIsGenerating] = useState(true)
  useEffect(() => {
    setIsGenerating(true)
    const timeout = setTimeout(() => setIsGenerating(false), 2_000)
    return () => clearTimeout(timeout)
  }, [submittedTerm])
  return (
    <aside
      aria-label="AI search results"
      className="govuk-!-padding-4 govuk-!-padding-right-6 border-l border-(--govuk-border-colour) bg-[#f3f3f3]"
    >
      <div className="flex items-start justify-between">
        <h2 className="govuk-heading-m !flex items-center gap-2">
          <Wand2Icon className="size-5" />
          AI summary
        </h2>
        <button
          className="govuk-link govuk-!-margin-left-4 text-(--govuk-text-colour)"
          onClick={onClose}
        >
          Close
        </button>
      </div>
      <p className="govuk-body-s">
        Query: <strong>{submittedTerm}</strong>
      </p>
      {isGenerating ? (
        <div className="govuk-!-margin-top-7">
          <p className="govuk-body-s">Generating answer...</p>
          <LoadingBar />
        </div>
      ) : (
        <>
          <p className="govuk-body">
            The budget for next quarter is up on last quarter, mainly because of
            extra licences. The budget owner will send a breakdown by Friday.
            The pilot timeline depends on it.
          </p>
          <h3 className="govuk-heading-s">Moments</h3>
          <ul className="govuk-list border-t border-(--govuk-border-colour)">
            <li className="govuk-!-padding-bottom-2 govuk-!-padding-top-2 flex items-start gap-4 border-b border-(--govuk-border-colour)">
              <button className="govuk-button govuk-button--secondary govuk-!-margin-0">
                <Play className="size-4" />
                00:03
              </button>
              "Where we are on the budget for next quarter"
            </li>
            <li className="govuk-!-padding-bottom-2 govuk-!-padding-top-2 flex items-start gap-4 border-b border-(--govuk-border-colour)">
              <button className="govuk-button govuk-button--secondary govuk-!-margin-0">
                <Play className="size-4" />
                00:39
              </button>
              "the headline figure is up on last quarter"
            </li>
            <li className="govuk-!-padding-bottom-2 govuk-!-padding-top-2 flex items-start gap-4 border-b border-(--govuk-border-colour)">
              <button className="govuk-button govuk-button--secondary govuk-!-margin-0">
                <Play className="size-4" />
                04:12
              </button>
              "send the breakdown round by Friday"
            </li>
          </ul>
          <p className="govuk-hint govuk-!-font-size-16">
            Generated from the transcript. Check the transcript manually before
            you use them.
          </p>
        </>
      )}
      <h2 className="govuk-heading-s govuk-!-margin-top-9">
        Query history for this transcript
      </h2>
      <ul className="govuk-list">
        <li>
          <Link href="#" className="govuk-link govuk-link--no-visited-state">
            23 Nov - How many times should I do this?
          </Link>
          <p className="govuk-body-s">23 Nov - 12:45</p>
        </li>
        <li>
          <Link href="#" className="govuk-link govuk-link--no-visited-state">
            What do we think about the past?
          </Link>
          <p className="govuk-body-s">22 Nov - 14:23</p>
        </li>
        <li>
          <Link href="#" className="govuk-link govuk-link--no-visited-state">
            Does this meeting mention anything else?
          </Link>
          <p className="govuk-body-s">18 Oct - 16:45</p>
        </li>
      </ul>
    </aside>
  )
}

export default QAndASidePanel
