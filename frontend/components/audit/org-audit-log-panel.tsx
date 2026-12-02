'use client'

import { AuditLogTable } from '@/components/audit/audit-log-table'
import { listOrgAuditLogOrganisationsOrgIdAuditLogGetOptions } from '@/lib/client/@tanstack/react-query.gen'
import { useQuery } from '@tanstack/react-query'

export function OrgAuditLogPanel({ orgId }: { orgId: string }) {
  const { data, isLoading, isError } = useQuery({
    ...listOrgAuditLogOrganisationsOrgIdAuditLogGetOptions({
      path: { org_id: orgId },
    }),
    retry: false,
  })

  if (isLoading || isError || !data) {
    return null
  }

  return <AuditLogTable items={data.items} />
}
