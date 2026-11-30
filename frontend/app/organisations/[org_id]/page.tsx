'use client'

import { ArchiveOrgDialog } from './archive-org-dialog'
import { OrgMembers } from './org-members'
import { OrgRetentionDialog } from './org-retention-dialog'
import { RenameOrgDialog } from './rename-org-dialog'
import { useAuthz } from '@/hooks/use-authz'
import { getOrgOrganisationsOrgIdGetOptions } from '@/lib/client/@tanstack/react-query.gen'
import { useQuery } from '@tanstack/react-query'
import { Loader2 } from 'lucide-react'
import { useParams } from 'next/navigation'
import { useState } from 'react'

const retentionLabel = (days: number | null | undefined): string =>
  days === null || days === undefined
    ? 'No organisation limit'
    : `${days} day${days === 1 ? '' : 's'}`

export default function OrgPage() {
  const { org_id: orgId } = useParams<{ org_id: string }>()
  const { can, isLoading: authzLoading } = useAuthz()
  const [renameOpen, setRenameOpen] = useState(false)
  const [archiveOpen, setArchiveOpen] = useState(false)
  const [retentionOpen, setRetentionOpen] = useState(false)

  const { data: org, isLoading } = useQuery({
    ...getOrgOrganisationsOrgIdGetOptions({ path: { org_id: orgId } }),
    retry: false,
  })

  if (isLoading || authzLoading) {
    return (
      <div className="govuk-width-container govuk-main-wrapper">
        <p className="govuk-body">
          <Loader2 className="animate-spin" /> Loading
        </p>
      </div>
    )
  }

  if (!org) {
    return (
      <div className="govuk-width-container govuk-main-wrapper">
        <h1 className="govuk-heading-l">Organisation not found</h1>
        <p className="govuk-body">
          You do not have access to this organisation, or it does not exist.
        </p>
      </div>
    )
  }

  const canManageMembers = can('membership.manage', orgId)
  const canRename = can('org.update', orgId)
  const canRetention = can('org.update', orgId)
  const canArchive = can('org.archive', orgId)

  return (
    <div className="govuk-width-container govuk-main-wrapper">
      <div className="govuk-grid-row">
        <div className="govuk-grid-column-two-thirds-from-desktop">
          <h1 className="govuk-heading-l">{org.name}</h1>

          <p className="govuk-body">
            Data retention:{' '}
            <span className="govuk-!-font-weight-bold">
              {retentionLabel(org.data_retention_days)}
            </span>
            . Content in this organisation is kept for the stricter of this and
            each member&rsquo;s own retention setting.
          </p>

          {(canRename || canArchive || canRetention) && (
            <div className="govuk-button-group govuk-!-margin-bottom-6">
              {canRename && (
                <button
                  type="button"
                  className="govuk-button govuk-button--secondary govuk-!-margin-bottom-0"
                  onClick={() => setRenameOpen(true)}
                >
                  Rename organisation
                </button>
              )}
              {canRetention && (
                <button
                  type="button"
                  className="govuk-button govuk-button--secondary govuk-!-margin-bottom-0"
                  onClick={() => setRetentionOpen(true)}
                >
                  Data retention
                </button>
              )}
              {canRetention && (
                <OrgRetentionDialog
                  open={retentionOpen}
                  onOpenChange={setRetentionOpen}
                  orgId={orgId}
                  currentDays={org.data_retention_days}
                />
              )}
              {canArchive && (
                <button
                  type="button"
                  className="govuk-button govuk-button--warning govuk-!-margin-bottom-0"
                  onClick={() => setArchiveOpen(true)}
                >
                  Archive organisation
                </button>
              )}
            </div>
          )}

          {canManageMembers ? (
            <OrgMembers orgId={orgId} />
          ) : (
            <p className="govuk-body">
              You do not have permission to manage this organisation&rsquo;s
              members.
            </p>
          )}
        </div>
      </div>

      {canRename && (
        <RenameOrgDialog
          open={renameOpen}
          onOpenChange={setRenameOpen}
          orgId={orgId}
          currentName={org.name}
        />
      )}
      {canArchive && (
        <ArchiveOrgDialog
          open={archiveOpen}
          onOpenChange={setArchiveOpen}
          orgId={orgId}
          orgName={org.name}
        />
      )}
    </div>
  )
}
