import {
  getMyOrganisationsUsersMeOrganisationsGetOptions,
  getUserUsersMeGetOptions,
} from '@/lib/client/@tanstack/react-query.gen'
import { useQuery } from '@tanstack/react-query'

export const useLowerOfOrgAndPersonalDataRetention = () => {
  const { data: user } = useQuery(getUserUsersMeGetOptions())
  const { data: organisations } = useQuery(
    getMyOrganisationsUsersMeOrganisationsGetOptions()
  )
  const userDays = user?.data_retention_days ?? null
  const availableOrgRetentionDays =
    organisations?.orgs[0]?.data_retention_days ?? null
  // null means no limit, so it can't go through Math.min.
  const dataRetentionDays =
    userDays === null
      ? availableOrgRetentionDays
      : availableOrgRetentionDays === null
        ? userDays
        : Math.min(userDays, availableOrgRetentionDays)
  return { dataRetentionDays, availableOrgRetentionDays }
}
