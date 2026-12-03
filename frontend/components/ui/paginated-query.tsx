'use client'

import { Pagination } from '@/components/ui/Pagination'
import {
  keepPreviousData,
  type QueryKey,
  useQuery,
  type UseQueryOptions,
} from '@tanstack/react-query'
import { usePathname, useSearchParams } from 'next/navigation'
import { type ReactNode } from 'react'

type PaginatedResponse<TItem> = {
  items: TItem[]
  page: number
  total_pages: number
}

const DEFAULT_PAGE_SIZE = 50

/**
 * Encapsulates URL-driven pagination
 */
export function PaginatedQuery<
  TResponse extends PaginatedResponse<unknown>,
  TError,
  TQueryKey extends QueryKey,
>({
  pageSize = DEFAULT_PAGE_SIZE,
  queryOptions,
  children,
}: {
  pageSize?: number
  queryOptions: (pagination: {
    page: number
    page_size: number
  }) => UseQueryOptions<TResponse, TError, TResponse, TQueryKey>
  children: (
    items: TResponse['items'],
    pagination: { page: number; totalPages: number }
  ) => ReactNode
}) {
  const pathname = usePathname()
  const searchParams = useSearchParams()
  const page = Number(searchParams.get('page')) || 1

  const { data, isLoading, isError } = useQuery({
    ...queryOptions({ page, page_size: pageSize }),
    placeholderData: keepPreviousData,
  })

  if (isLoading || isError || !data) return null

  const buildHref = (targetPage: number) => {
    const params = new URLSearchParams(searchParams)
    if (targetPage > 1) {
      params.set('page', String(targetPage))
    } else {
      params.delete('page')
    }
    const query = params.toString()
    return query ? `${pathname}?${query}` : pathname
  }

  return (
    <>
      {children(data.items, { page: data.page, totalPages: data.total_pages })}
      <Pagination
        currentPage={data.page}
        totalPages={data.total_pages}
        buildHref={buildHref}
      />
    </>
  )
}
