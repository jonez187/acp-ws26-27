import type { BestDistance, BestEntry } from './api/progress'
import { formatDuration } from './format'

/** Namen der Distanzen für Bestzeiten (US-23). */
export const DISTANCE_NAMES: Record<BestDistance, string> = {
  '400m': '400 m',
  half_mi: '1/2 Meile',
  '1k': '1000 m',
  '1mi': '1 Meile',
  '2mi': '2 Meilen',
  '5k': '5000 m',
  '10k': '10 km',
  half: 'Halbmarathon',
  '30k': '30 km',
  marathon: 'Marathon',
  '50k': '50 km',
}

/** "über 5000 m", "im Halbmarathon" */
export function overDistance(distance: BestDistance): string {
  const isRace = distance === 'half' || distance === 'marathon'
  return `${isRace ? 'im' : 'über'} ${DISTANCE_NAMES[distance]}`
}

/** 40 → "40 s", 161 → "2:41 min" */
export function formatGain(seconds: number): string {
  return seconds < 60 ? `${seconds} s` : `${formatDuration(seconds)} ${seconds < 3600 ? 'min' : 'h'}`
}

/** Medaillen der drei besten Zeiten, zugleich CSS-Klassen. */
export const METALS = ['gold', 'silver', 'bronze']

/** So viele Läufe zeigt der Graph höchstens. Langsamere sagen nichts über die Bestform. */
export const CHART_TOP = 10

/** Die schnellsten Läufe der letzten zwölf Monate, der älteste zuerst. */
export function yearBests(runs: BestEntry[], today: string): BestEntry[] {
  const since = new Date(`${today}T00:00:00`)
  since.setFullYear(since.getFullYear() - 1)
  const recent = runs.filter((run) => new Date(run.start_time) >= since)
  const fastest = [...recent].sort((a, b) => a.seconds - b.seconds).slice(0, CHART_TOP)
  return recent.filter((run) => fastest.includes(run))
}

let returnTo: BestDistance | null = null

/** Merkt sich die offene Distanz, wenn man von dort einen Lauf öffnet. */
export function rememberBest(distance: BestDistance): void {
  returnTo = distance
}

/** Die gemerkte Distanz, wenn man gerade vom Lauf zurückkommt. */
export function returnBest(): BestDistance | null {
  return returnTo
}

export function forgetBest(): void {
  returnTo = null
}
