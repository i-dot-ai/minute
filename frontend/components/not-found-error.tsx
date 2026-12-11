'use client'

import Link from 'next/link'

import { AuditReasonForm } from '@/components/audit/audit-reason-form'
import { parseAuditReasonRequiredError } from '@/lib/audit-reason-error'

export function NotFoundError({
  title = '404 - Not found',
  message = 'The item you are looking for does not exist.',
  backLink,
  backLinkText,
  error,
}: {
  title?: string
  message?: string
  backLink?: string
  backLinkText?: string
  error?: unknown
}) {
  const auditReasonError = parseAuditReasonRequiredError(error)

  if (auditReasonError) {
    return (
      <AuditReasonForm
        scope={auditReasonError.scope}
        backLink={backLink}
        backLinkText={backLinkText}
      />
    )
  }

  return (
    <>
      <h1 className="govuk-heading-l govuk-!-margin-bottom-2">{title}</h1>
      <p className="govuk-body">{message}</p>
      {backLink && (
        <div className="govuk-button-group">
          <Link href={backLink} className="govuk-button">
            {backLinkText}
          </Link>
        </div>
      )}
    </>
  )
}
