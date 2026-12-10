'use client'

import {
  AlertDialog,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from '@/components/ui/alert-dialog'
import { listOrgMembersOrganisationsOrgIdMembersGetQueryKey } from '@/lib/client/@tanstack/react-query.gen'
import { removeOrgMemberOrganisationsOrgIdMembersUserIdDelete } from '@/lib/client/sdk.gen'
import { OrgMember } from '@/lib/client/types.gen'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { toast } from 'sonner'

export const RemoveMembersDialog = ({
  open,
  setOpen,
  orgId,
  members,
  onRemoved,
}: {
  open: boolean
  setOpen: (open: boolean) => void
  orgId: string
  members: OrgMember[]
  onRemoved: () => void
}) => {
  const queryClient = useQueryClient()
  const count = members.length
  const [error, setError] = useState<string | null>(null)

  const { mutate: removeMembers, isPending } = useMutation({
    mutationFn: async (userIds: string[]) => {
      await Promise.all(
        userIds.map((userId) =>
          removeOrgMemberOrganisationsOrgIdMembersUserIdDelete({
            path: { org_id: orgId, user_id: userId },
            throwOnError: true,
          })
        )
      )
    },
    onSuccess: () => {
      toast.success(
        count === 1 ? 'Member removed' : `${count} members removed`,
        { position: 'top-center' }
      )
      queryClient.invalidateQueries({
        queryKey: listOrgMembersOrganisationsOrgIdMembersGetQueryKey({
          path: { org_id: orgId },
        }),
      })
      setOpen(false)
      onRemoved()
    },
    onError: (err) => {
      // keep the dialog open and show the error on the dialog itself
      const detail = (err as { detail?: unknown })?.detail
      setError(
        typeof detail === 'string'
          ? detail
          : 'Could not remove member. Try again.'
      )
    },
  })

  return (
    <AlertDialog
      open={open}
      onOpenChange={(next) => {
        if (next) setError(null)
        setOpen(next)
      }}
    >
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle className="govuk-heading-l">
            {count === 1 ? 'Remove member' : `Remove ${count} members`}
          </AlertDialogTitle>
          <AlertDialogDescription className="govuk-body">
            {count === 1 ? (
              <>
                Are you sure you want to remove{' '}
                <strong>{members[0]?.email}</strong> from this organisation?
                This action cannot be undone.
              </>
            ) : (
              <>
                Are you sure you want to remove {count} members from this
                organisation? This action cannot be undone.
              </>
            )}
          </AlertDialogDescription>
        </AlertDialogHeader>
        {error && (
          <p className="govuk-error-message" id="remove-members-error">
            <span className="govuk-visually-hidden">Error:</span> {error}
          </p>
        )}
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
          <button
            type="button"
            className="govuk-button govuk-button--warning"
            disabled={isPending}
            onClick={() =>
              removeMembers(members.map((member) => member.user_id))
            }
          >
            Remove
          </button>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  )
}
