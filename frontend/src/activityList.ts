import type { Activity } from './api/activities'
import { nameByTimeOfDay } from './weeks'

/*
 * Was die Liste der Aktivitäten behält, wenn man einen Lauf öffnet und zurückkommt
 * (US-07): die Suche und welcher Lauf offen war, damit es dort weitergeht.
 */
let savedQuery = ''
let opened: number | null = null

export function rememberOpened(id: number): void {
  opened = id
}

/** Der zuletzt geöffnete Lauf. */
export function getOpened(): number | null {
  return opened
}

export function forgetOpened(): void {
  opened = null
}

let deleted: string | null = null

/** Nach dem Löschen eines Laufs, damit die Liste es bestätigen kann (US-12). */
export function rememberDeleted(name: string): void {
  deleted = name
}

/** Name des eben gelöschten Laufs, nur einmal. */
export function takeDeleted(): string | null {
  const name = deleted
  deleted = null
  return name
}

export function getSavedQuery(): string {
  return savedQuery
}

export function saveQuery(query: string): void {
  savedQuery = query
}

const weekdayFormat = new Intl.DateTimeFormat('de-DE', { weekday: 'long' })
const monthFormat = new Intl.DateTimeFormat('de-DE', { month: 'long' })

/** Alles, wonach man einen Lauf finden kann: Name, Wochentag, Monat und Datum. */
function searchText(run: Activity): string {
  const start = new Date(run.start_time)
  const day = start.getDate()
  const month = start.getMonth() + 1
  const year = start.getFullYear()
  const pad = (value: number) => String(value).padStart(2, '0')
  return [
    run.title ?? nameByTimeOfDay(run.start_time),
    weekdayFormat.format(start),
    monthFormat.format(start),
    year,
    // "06.12.2026" und "6.12.2026", damit beide Schreibweisen passen.
    `${pad(day)}.${pad(month)}.${year}`,
    `${day}.${month}.${year}`,
  ]
    .join(' ')
    .toLocaleLowerCase('de-DE')
}

/** Passt jedes Wort der Suche zum Lauf? */
export function matchesQuery(run: Activity, query: string): boolean {
  const words = query.toLocaleLowerCase('de-DE').split(/\s+/).filter(Boolean)
  const text = searchText(run)
  return words.every((word) => text.includes(word))
}
