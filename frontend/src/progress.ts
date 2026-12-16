import type { ProgressWeek } from './api/progress'
import { groupSessions } from './weeks'

/** So viele Wochen zeigt der Verlauf, so viele zählen für den Vergleich. */
export const CHART_WEEKS = 12
export const COMPARISON_WEEKS = 4

/** Index der ersten Woche mit einem Lauf, -1 ohne Läufe. */
export function firstRunWeek(weeks: ProgressWeek[]): number {
  return weeks.findIndex((week) => week.runs.length > 0)
}

/** Schnitt pro Woche. */
export type Comparison = {
  week_count: number
  distance_m: number
  moving_time_s: number
  /** null, wenn keine der Wochen Höhenmeter hat. */
  elevation_gain_m: number | null
  run_count: number
}

/**
 * Schnitt der Wochen vor `index`, höchstens COMPARISON_WEEKS. Wochen vor dem ersten Lauf
 * zählen nicht mit, sonst drückten sie den Schnitt. null, wenn es keine solche Woche gibt.
 */
export function comparisonFor(weeks: ProgressWeek[], index: number): Comparison | null {
  const first = firstRunWeek(weeks)
  const from = Math.max(first, index - COMPARISON_WEEKS)
  if (first < 0 || from >= index) return null
  const before = weeks.slice(from, index)
  const average = (value: (week: ProgressWeek) => number) =>
    before.reduce((sum, week) => sum + value(week), 0) / before.length
  return {
    week_count: before.length,
    distance_m: average((week) => week.distance_m),
    moving_time_s: average((week) => week.moving_time_s),
    elevation_gain_m: before.some((week) => week.elevation_gain_m !== null)
      ? average((week) => week.elevation_gain_m ?? 0)
      : null,
    run_count: average((week) => groupSessions(week.runs, (run) => run.activity).length),
  }
}

/**
 * Die Wochen, die der Verlauf zeigt, als [von, bis). Meist die letzten CHART_WEEKS. Liegt
 * die gewählte Woche weiter zurück, wandert der Ausschnitt mit, sodass sie in der Mitte steht.
 */
export function chartWindow(count: number, selected: number): [number, number] {
  const size = Math.min(CHART_WEEKS, count)
  const latest = count - size
  const from = selected >= latest ? latest : Math.max(0, selected - Math.floor(size / 2))
  return [from, from + size]
}

/** Runde Teilung der y-Achse: höchstens vier Striche, der oberste über dem höchsten Wert. */
export function axisTicks(highest: number): number[] {
  const step = [1, 2, 5, 10, 20, 25, 50, 100].find((size) => highest / size <= 4) ?? 200
  const count = Math.max(1, Math.ceil(highest / step))
  return Array.from({ length: count }, (_, index) => (index + 1) * step)
}

/** "2026-11-30", 3 → "2026-12-03", ohne Umweg über UTC. */
export function addDays(day: string, days: number): string {
  const [year, month, date] = day.split('-').map(Number)
  const result = new Date(year, month - 1, date + days)
  const pad = (value: number) => String(value).padStart(2, '0')
  return `${result.getFullYear()}-${pad(result.getMonth() + 1)}-${pad(result.getDate())}`
}

const MONTHS = ['JAN', 'FEB', 'MÄR', 'APR', 'MAI', 'JUN', 'JUL', 'AUG', 'SEP', 'OKT', 'NOV', 'DEZ']

/** Monat, der in dieser Woche beginnt, z. B. "DEZ" für die Woche ab 30.11. Sonst null. */
export function monthStarting(start: string): string | null {
  const sunday = addDays(start, 6)
  const starts = start.slice(5, 7) !== sunday.slice(5, 7) || start.endsWith('-01')
  return starts ? MONTHS[Number(sunday.slice(5, 7)) - 1] : null
}

/*
 * Welche Woche offen war, als ein Lauf geöffnet wurde. Beim Zurückkommen geht es dort
 * weiter, wie in der Liste der Aktivitäten.
 */
let returnWeek: string | null = null

export function rememberWeek(start: string): void {
  returnWeek = start
}

/** Die gemerkte Woche, nur einmal. */
export function takeReturnWeek(): string | null {
  const start = returnWeek
  returnWeek = null
  return start
}
