import { AccessReasonGate } from '@/components/audit/access-reason-gate'
import { ReactNode } from 'react'

export default function TranscriptionLayout({
  children,
}: {
  children: ReactNode
}) {
  return <AccessReasonGate>{children}</AccessReasonGate>
}
