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
import {
  addMemberRolesOrganisationsOrgIdMembersUserIdRolesPost,
  removeMemberRoleOrganisationsOrgIdMembersUserIdRolesRoleNameDelete,
} from '@/lib/client/sdk.gen'
import { OrgMember } from '@/lib/client/types.gen'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { toast } from 'sonner'

// Role model simplified to Admin/member for now - other RoleName variants ignored
const ADMIN_ROLE = 'permissions_admin' as const

export const MemberRolesDialog = ({
  open,
  onOpenChange,
  orgId,
  member,
}: {
  open: boolean
  onOpenChange: (open: boolean) => void
  orgId: string
  member: OrgMember | null
}) => {
  const queryClient = useQueryClient()
  const promote = member ? !member.roles.includes(ADMIN_ROLE) : false
  const email = member?.email
  const [error, setError] = useState<string | null>(null)

  const { mutate: changeRole, isPending } = useMutation({
    mutationFn: async () => {
      if (!member) throw new Error('No member selected')
      if (promote) {
        const { data } =
          await addMemberRolesOrganisationsOrgIdMembersUserIdRolesPost({
            path: { org_id: orgId, user_id: member.user_id },
            body: { roles: [ADMIN_ROLE] },
            throwOnError: true,
          })
        return data
      }
      const { data } =
        await removeMemberRoleOrganisationsOrgIdMembersUserIdRolesRoleNameDelete(
          {
            path: {
              org_id: orgId,
              user_id: member.user_id,
              role_name: ADMIN_ROLE,
            },
            throwOnError: true,
          }
        )
      return data
    },
    onSuccess: () => {
      toast.success(
        promote ? `${email} is now an admin` : `${email} is no longer an admin`,
        { position: 'top-center' }
      )
      queryClient.invalidateQueries({
        queryKey: listOrgMembersOrganisationsOrgIdMembersGetQueryKey({
          path: { org_id: orgId },
        }),
      })
      onOpenChange(false)
    },
    onError: (err) => {
      // keep the dialog open and show the error on the dialog itself
      const detail = (err as { detail?: unknown })?.detail
      setError(
        typeof detail === 'string' ? detail : 'There is a problem. Try again.'
      )
    },
  })

  return (
    <AlertDialog
      open={open}
      onOpenChange={(next) => {
        if (next) setError(null)
        onOpenChange(next)
      }}
    >
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle className="govuk-heading-l">
            {promote ? 'Make admin' : 'Remove admin'}
          </AlertDialogTitle>
          <AlertDialogDescription className="govuk-body">
            {promote ? (
              <>
                Are you sure you want to make <strong>{email}</strong> an admin?
                They will be able to manage the organisation and its members.
              </>
            ) : (
              <>
                Are you sure you want to remove <strong>{email}</strong> as an
                admin? They will no longer be able to manage the organisation
                and its members.
              </>
            )}
          </AlertDialogDescription>
        </AlertDialogHeader>
        {error && (
          <p className="govuk-error-message" id="member-roles-error">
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
            className={`govuk-button ${promote ? '' : 'govuk-button--warning'}`}
            disabled={isPending}
            onClick={() => changeRole()}
          >
            {promote ? 'Make admin' : 'Remove admin'}
          </button>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  )
}
