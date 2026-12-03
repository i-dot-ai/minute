import { DialogueEntry } from '@/lib/client'
import { useMemo } from 'react'

export type TranscriptMatch = {
  entryIndex: number
  start: number
  end: number
}

export function useTranscriptSearch(
  entries: DialogueEntry[] | null | undefined,
  term: string
): TranscriptMatch[] {
  return useMemo(() => {
    const needle = term.trim().toLowerCase()
    if (!entries || !needle) return []

    return entries.flatMap((entry, entryIndex) => {
      const text = entry.text.toLowerCase()
      const matches: TranscriptMatch[] = []
      let start = text.indexOf(needle)
      while (start !== -1) {
        matches.push({ entryIndex, start, end: start + needle.length })
        start = text.indexOf(needle, start + needle.length)
      }
      return matches
    })
  }, [entries, term])
}
