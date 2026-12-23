import type { ImportResult } from './activities'
import { request, requestJson } from './client'
import type { ProfileView } from './profile'

/** Verbindung zu Garmin Connect (US-20). Den Schlüssel gibt das Backend nie zurück. */
export type GarminStatus = {
  connected: boolean
  connected_at: string | null
  /** Aus der Laufzeit berechnet, die beim Eintragen gewählt wurde. */
  key_expires_at: string | null
  last_fetch_at: string | null
}

/** Laufzeiten, die Garmin für den Schlüssel anbietet. */
export const KEY_VALID_DAYS = [30, 90, 180, 365] as const
export type KeyValidDays = (typeof KEY_VALID_DAYS)[number]

export const NOT_CONNECTED: GarminStatus = {
  connected: false,
  connected_at: null,
  key_expires_at: null,
  last_fetch_at: null,
}

/** Ganze Tage bis zum Ablauf des Schlüssels, negativ wenn abgelaufen. */
export function daysUntilExpiry(status: GarminStatus, now = new Date()): number | null {
  if (!status.key_expires_at) return null
  const ms = new Date(status.key_expires_at).getTime() - now.getTime()
  return Math.floor(ms / 86_400_000)
}

/** Warum ein Schlüssel nicht gespeichert wurde. */
export type GarminProblem = 'invalid' | 'rejected' | 'unavailable' | 'failed'

export class GarminKeyError extends Error {
  readonly problem: GarminProblem

  constructor(problem: GarminProblem) {
    super(`Garmin-Schlüssel nicht gespeichert: ${problem}`)
    this.problem = problem
  }
}

/** Wird ausgelöst, wenn Garmin verbunden oder getrennt wurde. */
export const GARMIN_CHANGED = 'garmin-changed'

function announceChange(): void {
  window.dispatchEvent(new Event(GARMIN_CHANGED))
}

export function fetchGarmin(signal: AbortSignal): Promise<GarminStatus> {
  return requestJson<GarminStatus>('/api/garmin', { signal })
}

/** Prüft den Schlüssel bei Garmin und speichert ihn. Wirft GarminKeyError. */
export async function connectGarmin(apiKey: string, validDays: KeyValidDays): Promise<GarminStatus> {
  let response: Response
  try {
    response = await fetch('/api/garmin', {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ api_key: apiKey, valid_days: validDays }),
    })
  } catch {
    throw new GarminKeyError('failed')
  }
  if (response.ok) {
    announceChange()
    return (await response.json()) as GarminStatus
  }
  const detail = await response
    .json()
    .then((body: { detail?: unknown }) => body.detail)
    .catch(() => null)
  const known: GarminProblem[] = ['invalid', 'rejected', 'unavailable']
  throw new GarminKeyError(known.find((problem) => problem === detail) ?? 'failed')
}

export async function disconnectGarmin(): Promise<void> {
  await request('/api/garmin', { method: 'DELETE' })
  announceChange()
}

export type GarminPlannedRun = { activity_id: number; start_time: string }

/** Warum nicht abgerufen werden konnte. */
export type GarminFetchProblem = 'not_connected' | 'rejected' | 'unavailable' | 'failed'

export class GarminFetchError extends Error {
  readonly problem: GarminFetchProblem

  constructor(problem: GarminFetchProblem) {
    super(`Abruf bei Garmin fehlgeschlagen: ${problem}`)
    this.problem = problem
  }
}

/** POST mit leerem JSON. Wirft GarminFetchError. */
async function postGarmin<T>(path: string): Promise<T> {
  let response: Response
  try {
    response = await fetch(path, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: '{}',
    })
  } catch {
    throw new GarminFetchError('failed')
  }
  if (response.ok) return (await response.json()) as T
  const detail = await response
    .json()
    .then((body: { detail?: unknown }) => body.detail)
    .catch(() => null)
  // Ohne secret.key ist der gespeicherte Schlüssel nicht mehr lesbar: neu eintragen.
  if (detail === 'key_unreadable') throw new GarminFetchError('rejected')
  if (detail === 'no_zones') throw new GarminZonesError('no_zones')
  const known: GarminFetchProblem[] = ['not_connected', 'rejected', 'unavailable']
  throw new GarminFetchError(known.find((problem) => problem === detail) ?? 'failed')
}

/** Neue Läufe bei Garmin, die ältesten zuerst. */
export async function planGarminFetch(): Promise<GarminPlannedRun[]> {
  return (await postGarmin<{ runs: GarminPlannedRun[] }>('/api/garmin/fetch')).runs
}

/** Holt einen Lauf und importiert ihn. */
export async function fetchGarminRun(activityId: number): Promise<ImportResult[]> {
  return (await postGarmin<{ results: ImportResult[] }>(`/api/garmin/fetch/${activityId}`))
    .results
}

/** Alle Läufe sind da: Datum des Abrufs speichern. */
export function finishGarminFetch(): Promise<GarminStatus> {
  return postGarmin<GarminStatus>('/api/garmin/fetch/done')
}

/** Warum die Pulszonen nicht übernommen werden konnten. */
export type GarminZonesProblem = GarminFetchProblem | 'no_zones'

export class GarminZonesError extends Error {
  readonly problem: GarminZonesProblem

  constructor(problem: GarminZonesProblem) {
    super(`Pulszonen von Garmin nicht übernommen: ${problem}`)
    this.problem = problem
  }
}

/** Übernimmt Pulszonen und maximalen Puls aus dem neuesten Lauf bei Garmin (US-22). */
export async function takeGarminZones(): Promise<ProfileView> {
  try {
    return await postGarmin<ProfileView>('/api/garmin/zones')
  } catch (error) {
    if (error instanceof GarminZonesError) throw error
    throw new GarminZonesError(error instanceof GarminFetchError ? error.problem : 'failed')
  }
}
