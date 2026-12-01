'use client'

import {
  addOrgMemberOrganisationsOrgIdMembersPostMutation,
  listOrgMembersOrganisationsOrgIdMembersGetQueryKey,
} from '@/lib/client/@tanstack/react-query.gen'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { toast } from 'sonner'
import {
  AlertDialog,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from '@/components/ui/alert-dialog'

export const AddMemberDialog = ({
  open,
  onOpenChange,
  orgId,
}: {
  open: boolean
  onOpenChange: (open: boolean) => void
  orgId: string
}) => {
  const queryClient = useQueryClient()
  const [email, setEmail] = useState('')
  const [error, setError] = useState<string | null>(null)

  // Seed from scratch every time the dialog opens.
  useEffect(() => {
    if (open) {
      setEmail('')
      setError(null)
    }
  }, [open])

  const { mutate: addMember, isPending } = useMutation({
    ...addOrgMemberOrganisationsOrgIdMembersPostMutation(),
    onSuccess: () => {
      toast.success(`${email.trim()} added to this organisation`, {
        position: 'top-center',
      })
      queryClient.invalidateQueries({
        queryKey: listOrgMembersOrganisationsOrgIdMembersGetQueryKey({
          path: { org_id: orgId },
        }),
      })
      onOpenChange(false)
    },
    onError: (err) => {
      // keep the dialog open so the entered email is not lost
      const detail = (err as { detail?: unknown })?.detail
      setError(
        detail === 'User not found'
          ? 'No account exists for that email address. The user must sign in at least once before they can be added.'
          : 'There is a problem. Try again.'
      )
    },
  })

  const submit = (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault()
    const trimmed = email.trim()
    if (!trimmed) {
      setError('Enter an email address')
      return
    }
    if (!trimmed.includes('@')) {
      setError(
        'Enter an email address in the correct format, like name@example.com'
      )
      return
    }
    addMember({ path: { org_id: orgId }, body: { email: trimmed } })
  }

  return (
    <AlertDialog open={open} onOpenChange={onOpenChange}>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle className="govuk-heading-l">
            Add member
          </AlertDialogTitle>
          <AlertDialogDescription className="govuk-body">
            Add someone to your organisation by their email address. They will
            be added as a member with no admin permissions.
          </AlertDialogDescription>
        </AlertDialogHeader>
        <form onSubmit={submit} noValidate>
          <div
            className={`govuk-form-group ${error ? 'govuk-form-group--error' : ''}`}
          >
            <label className="govuk-label" htmlFor="add-member-email">
              Email address
            </label>
            {error && (
              <p className="govuk-error-message" id="add-member-email-error">
                <span className="govuk-visually-hidden">Error:</span> {error}
              </p>
            )}
            <input
              className={`govuk-input bg-white ${error ? 'govuk-input--error' : ''}`}
              id="add-member-email"
              name="add-member-email"
              type="email"
              value={email}
              aria-invalid={error ? true : undefined}
              aria-describedby={error ? 'add-member-email-error' : undefined}
              onChange={(e) => {
                setEmail(e.target.value)
                if (error) setError(null)
              }}
            />
          </div>
          <AlertDialogFooter className="govuk-button-group sm:justify-start">
            <AlertDialogCancel asChild>
              <button
                type="button"
                className="govuk-button govuk-button--secondary !no-underline"
                disabled={isPending}
              >
                Cancel
              </button>
            </AlertDialogCancel>
            <button type="submit" className="govuk-button" disabled={isPending}>
              Add member
            </button>
          </AlertDialogFooter>
        </form>
      </AlertDialogContent>
    </AlertDialog>
  )
}
