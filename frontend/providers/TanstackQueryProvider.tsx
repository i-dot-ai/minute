'use client'

import { API_PROXY_PATH } from '@/lib/api-proxy-path'
import { getActiveReason, shouldAttachReason } from '@/lib/access-reason-store'
import { client } from '@/lib/client/client.gen'
import { httpStatusOf } from '@/lib/http-status'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { ReactNode } from 'react'

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 60_000,
      refetchOnWindowFocus: false,
      // 4xx responses are client errors, retrying them is pointless and just
      // adds latency, only retry 5xx / network failures.
      retry: (failureCount, error) => {
        const status = httpStatusOf(error)
        if (status !== undefined && status >= 400 && status < 500) {
          return false
        }
        return failureCount < 3
      },
    },
  },
})

client.setConfig({ baseUrl: API_PROXY_PATH })

// Stamp the HTTP status onto thrown errors (the SDK otherwise throws just the
// parsed body) so the query retry policy above can reason about it.
client.interceptors.error.use((error, response) => {
  if (error && typeof error === 'object' && response) {
    ;(error as Record<string, unknown>).__status = response.status
  }
  return error
})

// Attach the file access reason (where needed) to audited content requests.
client.interceptors.request.use((request) => {
  if (shouldAttachReason(request.path, request.url)) {
    request.headers.set('X-Access-Reason', getActiveReason()!.reason)
  }
})

export const TanstackQueryProvider = ({
  children,
}: {
  children: ReactNode
}) => {
  return (
    <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
  )
}
