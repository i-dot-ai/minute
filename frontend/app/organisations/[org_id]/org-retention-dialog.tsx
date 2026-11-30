'use client'

import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogTitle,
} from '@/components/ui/dialog'
import {
  getMyOrganisationsUsersMeOrganisationsGetQueryKey,
  getOrgOrganisationsOrgIdGetQueryKey,
  listOrganisationsOrganisationsGetQueryKey,
  updateOrgOrganisationsOrgIdPatchMutation,
} from '@/lib/client/@tanstack/react-query.gen'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { Loader2 } from 'lucide-react'
import { FormEvent, useEffect, useState } from 'react'

// "none" = no org cap; otherwise a number of days. Mirrors the personal
// retention options in settings-dialog.
const OPTIONS: { value: string; label: string }[] = [
  { value: 'none', label: 'No organisation limit' },
  { value: '1', label: '1 day' },
  { value: '7', label: '7 days' },
  { value: '30', label: '30 days' },
  { value: '90', label: '90 days' },
]

const toSelectValue = (days: number | null | undefined): string =>
  days === null || days === undefined ? 'none' : String(days)

export const OrgRetentionDialog = ({
  open,
  onOpenChange,
  orgId,
  currentDays,
}: {
  open: boolean
  onOpenChange: (open: boolean) => void
  orgId: string
  currentDays: number | null | undefined
}) => {
  const [value, setValue] = useState('none')
  const [error, setError] = useState<string | null>(null)
  const queryClient = useQueryClient()

  useEffect(() => {
    if (open) {
      setValue(toSelectValue(currentDays))
      setError(null)
    }
  }, [open, currentDays])

  const { mutate: updateOrg, isPending } = useMutation({
    ...updateOrgOrganisationsOrgIdPatchMutation(),
    onSuccess: async () => {
      await Promise.all([
        queryClient.invalidateQueries({
          queryKey: getOrgOrganisationsOrgIdGetQueryKey({
            path: { org_id: orgId },
          }),
        }),
        queryClient.invalidateQueries({
          queryKey: listOrganisationsOrganisationsGetQueryKey(),
        }),
        queryClient.invalidateQueries({
          queryKey: getMyOrganisationsUsersMeOrganisationsGetQueryKey(),
        }),
      ])
      onOpenChange(false)
    },
    onError: () => setError('There is a problem. Try again.'),
  })

  const submit = (e: FormEvent) => {
    e.preventDefault()
    const days = value === 'none' ? null : Number(value)
    updateOrg({ path: { org_id: orgId }, body: { data_retention_days: days } })
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <form onSubmit={submit}>
          <div
            className={`govuk-form-group ${error ? 'govuk-form-group--error' : ''}`}
          >
            <DialogTitle className="govuk-heading-m govuk-!-margin-bottom-1">
              <div className="govuk-label-wrapper">
                <label
                  className="govuk-label govuk-label--m"
                  htmlFor="org-retention"
                >
                  Organisation data retention
                </label>
              </div>
            </DialogTitle>
            <DialogDescription className="govuk-hint">
              Content owned by this organisation is deleted after this period.
              Members&rsquo; own shorter retention still applies - whichever is
              stricter wins.
            </DialogDescription>
            {error && (
              <p className="govuk-error-message" id="org-retention-error">
                <span className="govuk-visually-hidden">Error:</span> {error}
              </p>
            )}
            <select
              id="org-retention"
              className="govuk-select"
              value={value}
              aria-invalid={error ? true : undefined}
              aria-describedby={error ? 'org-retention-error' : undefined}
              onChange={(e) => {
                setValue(e.target.value)
                if (error) setError(null)
              }}
            >
              {OPTIONS.map((o) => (
                <option key={o.value} value={o.value}>
                  {o.label}
                </option>
              ))}
            </select>
          </div>
          <div className="govuk-button-group govuk-!-margin-top-4 justify-end">
            <button
              type="button"
              className="govuk-button govuk-button--secondary"
              onClick={() => onOpenChange(false)}
              disabled={isPending}
            >
              Cancel
            </button>
            <button type="submit" className="govuk-button" disabled={isPending}>
              {isPending && <Loader2 className="size-4 animate-spin" />}
              Save
            </button>
          </div>
        </form>
      </DialogContent>
    </Dialog>
  )
}
