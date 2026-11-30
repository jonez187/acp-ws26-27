import { requestJson } from './client'

export type Week = {
  /** Montag der Woche, z. B. "2026-11-30". */
  start: string
  iso_week: number
  distance_m: number
  moving_time_s: number
  run_count: number
  /** Verschiedene Tage, an denen gelaufen wurde. */
  run_days: number
  is_current: boolean
}

/** Durchschnitt pro Woche über die letzten abgeschlossenen Wochen. */
export type Comparison = {
  week_count: number
  distance_m: number
  moving_time_s: number
  run_count: number
  pace_s_per_km: number | null
}

export type Dashboard = {
  run_count: number
  /** Geplante Lauftage aus dem Profil, null ohne Profil. */
  planned_days: number | null
  /** Älteste zuerst, die letzte ist die laufende Woche. */
  weeks: Week[]
  comparison: Comparison | null
}

export function fetchDashboard(signal: AbortSignal): Promise<Dashboard> {
  return requestJson<Dashboard>('/api/dashboard', { signal })
}
