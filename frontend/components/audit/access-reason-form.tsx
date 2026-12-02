'use client'

import { ChangeEvent, useState } from 'react'

const REASON_ERROR = 'Enter a reason for accessing this content'

const FormError = ({ show }: { show: boolean }) => {
  if (!show) return null
  return (
    <div
      className="govuk-error-summary"
      aria-labelledby="error-summary-title"
      role="alert"
      tabIndex={-1}
    >
      <h2 className="govuk-error-summary__title" id="error-summary-title">
        There is a problem
      </h2>
      <div className="govuk-error-summary__body">
        <ul className="govuk-list govuk-error-summary__list">
          <li>
            <a href="#access-reason">{REASON_ERROR}</a>
          </li>
        </ul>
      </div>
    </div>
  )
}

export function AccessReasonForm({
  onSubmit,
  onCancel,
}: {
  onSubmit: (reason: string) => void
  onCancel: () => void
}) {
  const [reason, setReason] = useState('')
  const [showError, setShowError] = useState(false)

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault()
    const trimmed = reason.trim()
    if (!trimmed) {
      setShowError(true)
      return
    }
    onSubmit(trimmed)
  }

  const handleChange = (e: ChangeEvent<HTMLTextAreaElement>) => {
    setReason(e.target.value)
    if (showError && e.target.value.trim()) {
      setShowError(false)
    }
  }

  return (
    <div className="govuk-main-wrapper govuk-width-container">
      <h1 className="govuk-heading-l govuk-!-margin-bottom-2">
        Reason for access required
      </h1>
      <p className="govuk-body govuk-!-padding-bottom-2">
        This content belongs to another user, you must provide a justification
        to view it.
        <br />
        This will be recorded in the access log along with your name, which will
        be visible to the content owner.
      </p>

      <FormError show={showError} />

      <form onSubmit={handleSubmit}>
        <div
          className={`govuk-form-group govuk-!-margin-top-2 ${
            showError ? 'govuk-form-group--error' : ''
          }`}
        >
          <label className="govuk-label" htmlFor="access-reason">
            Reason for accessing this content.
          </label>
          {showError && (
            <p id="access-reason-error" className="govuk-error-message">
              <span className="govuk-visually-hidden">Error:</span>{' '}
              {REASON_ERROR}
            </p>
          )}
          <textarea
            id="access-reason"
            className={`govuk-textarea govuk-!-margin-bottom-0 ${
              showError ? 'govuk-input--error' : ''
            }`}
            rows={3}
            value={reason}
            onChange={handleChange}
            aria-describedby={showError ? 'access-reason-error' : undefined}
            autoFocus
          />
        </div>
        <div className="govuk-button-group">
          <button type="submit" className="govuk-button">
            View content
          </button>
          <button
            type="button"
            className="govuk-button govuk-button--secondary"
            onClick={onCancel}
          >
            Cancel
          </button>
        </div>
      </form>
    </div>
  )
}
