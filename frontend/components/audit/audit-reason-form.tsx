'use client'

import { ChangeEvent, useState } from 'react'
import Link from 'next/link'
import { useMutation, useQueryClient } from '@tanstack/react-query'

import type { ResourceType } from '@/lib/client/types.gen'
import { createAuditAccessGrantMutation } from '@/lib/client/@tanstack/react-query.gen'
import { AuditReasonScope } from '@/lib/audit-reason-error'

export function AuditReasonForm({
  scope,
  backLink,
  backLinkText,
}: {
  scope: AuditReasonScope
  backLink?: string
  backLinkText?: string
}) {
  const queryClient = useQueryClient()
  const { mutateAsync, isPending } = useMutation({
    ...createAuditAccessGrantMutation(),
  })

  const [reason, setReason] = useState('')
  const [errorMessage, setErrorMessage] = useState<string | null>(null)

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    const trimmed = reason.trim()
    if (!trimmed) {
      setErrorMessage('Enter a reason for accessing this content')
      return
    }
    try {
      await mutateAsync({
        path: { org_id: scope.orgId },
        body: {
          scope: {
            type: scope.type as ResourceType,
            id: scope.id,
            action: scope.action,
          },
          reason: trimmed,
        },
      })
    } catch {
      setErrorMessage('Could not record your reason. Please try again.')
      return
    }

    queryClient.invalidateQueries()
  }

  const handleChange = (e: ChangeEvent<HTMLTextAreaElement>) => {
    setReason(e.target.value)
    if (errorMessage && e.target.value.trim()) {
      setErrorMessage(null)
    }
  }

  return (
    <>
      <h1 className="govuk-heading-l govuk-!-margin-bottom-2">
        Reason for access required
      </h1>
      <p className="govuk-body govuk-!-padding-bottom-2">
        {scope.message}
        <br />
        This will be recorded in the access log along with your name, which will
        be visible to the content owner.
      </p>

      <form onSubmit={handleSubmit}>
        <div
          className={`govuk-form-group govuk-!-margin-top-2 ${
            errorMessage ? 'govuk-form-group--error' : ''
          }`}
        >
          <label className="govuk-label" htmlFor="audit-reason">
            Reason for accessing this content.
          </label>
          {errorMessage && (
            <p id="audit-reason-error" className="govuk-error-message">
              <span className="govuk-visually-hidden">Error:</span>{' '}
              {errorMessage}
            </p>
          )}
          <textarea
            id="audit-reason"
            className={`govuk-textarea govuk-!-margin-bottom-0 ${
              errorMessage ? 'govuk-input--error' : ''
            }`}
            rows={3}
            maxLength={1000}
            value={reason}
            onChange={handleChange}
            aria-describedby={errorMessage ? 'audit-reason-error' : undefined}
            autoFocus
          />
        </div>
        <div className="govuk-button-group">
          <button type="submit" className="govuk-button" disabled={isPending}>
            {isPending ? 'Submitting...' : 'Submit'}
          </button>
          {backLink && (
            <Link
              href={backLink}
              className="govuk-button govuk-button--secondary"
            >
              {backLinkText ?? 'Back'}
            </Link>
          )}
        </div>
      </form>
    </>
  )
}
