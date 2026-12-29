import type { Activity } from './activities'
import { requestJson } from './client'
import type { Zones } from './profile'
import type { RunKind } from './today'

export type ProgressRun = {
  /** Tag in Ortszeit, z. B. "2026-12-01". */
  day: string
  kind: RunKind
  /** Art der ganzen Einheit, wenn die Aufzeichnung zu einer gehört, sonst wie kind. */
  session_kind: RunKind
  activity: Activity
}

export type ProgressWeek = {
  /** Montag der Woche, z. B. "2026-11-30". */
  start: string
  distance_m: number
  /** Ohne Pausen. */
  moving_time_s: number
  /** null, wenn kein Lauf der Woche Höhenmeter hat. */
  elevation_gain_m: number | null
  /** Der Reihe nach. */
  runs: ProgressRun[]
  /** Sekunden pro Pulszone aller Läufe mit Puls (US-22). null ohne Zonen oder ohne Puls. */
  zone_seconds: number[] | null
}

export type BestDistance =
  | '400m'
  | 'half_mi'
  | '1k'
  | '1mi'
  | '2mi'
  | '5k'
  | '10k'
  | 'half'
  | '30k'
  | 'marathon'
  | '50k'

/** Schnellster Abschnitt eines Laufs über eine Distanz, Pausen zählen mit. */
export type BestEntry = {
  activity_id: number
  start_time: string
  seconds: number
  /** Aus GPS-Punkten geschätzt, z. B. bei GPX. */
  distance_estimated: boolean
}

/** Bestzeiten über eine Distanz (US-23). */
export type DistanceBests = {
  distance: BestDistance
  distance_m: number
  /** Höchstens drei, die schnellste zuerst. */
  best: BestEntry[]
  /** Die Zeiten aller Läufe, der älteste zuerst. */
  runs: BestEntry[]
}

export type Progress = {
  today: string
  /** Vom ersten Lauf bis zur laufenden Woche, mindestens zwölf. Die älteste zuerst. */
  weeks: ProgressWeek[]
  zones: Zones | null
  /** Nur Distanzen, die schon gelaufen wurden, die kürzeste zuerst. */
  best_times: DistanceBests[]
}

export function fetchProgress(signal: AbortSignal): Promise<Progress> {
  return requestJson<Progress>('/api/progress', { signal })
}
