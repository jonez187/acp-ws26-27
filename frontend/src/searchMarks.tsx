import type { ReactNode } from 'react'

function escape(word: string): string {
  return word.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
}

/** Markiert die Wörter der Suche im Text, z. B. "Abend" in "Lauf am Abend". */
export function markMatches(text: string, search: string): ReactNode {
  const words = search.split(/\s+/).filter(Boolean).map(escape)
  if (words.length === 0) return text
  const parts = text.split(new RegExp(`(${words.join('|')})`, 'gi'))
  return parts.map((part, index) => (index % 2 === 1 ? <mark key={index}>{part}</mark> : part))
}
