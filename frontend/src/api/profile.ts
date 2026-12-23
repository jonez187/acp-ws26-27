import { requestJson } from './client'

export type Goal = '10k' | 'half_marathon' | 'marathon' | 'fitness'

export type Profile = {
  goal: Goal
  /** null: geschätzt aus Geburtsjahr und Läufen. */
  max_hr: number | null
  /** Freiwillig, nur zum Schätzen des maximalen Pulses (US-35). */
  birth_year: number | null
  /** Obergrenzen der Pulszonen 1 bis 4 (US-22). null: geschätzt aus dem maximalen Puls. */
  hr_zones: number[] | null
  hr_zones_source: 'custom' | 'garmin' | null
}

export type ZoneSource = 'custom' | 'garmin' | 'estimate'

/** Die geltenden Pulszonen: Obergrenzen der Zonen 1 bis 4, Zone 5 reicht bis max_hr. */
export type Zones = { upper: number[]; max_hr: number; source: ZoneSource }

/** Das Profil mit dem, was die App daraus ableitet. */
export type ProfileView = Profile & {
  hr_zones_synced_at: string | null
  /**
   * Höchster gehaltener Puls aus den Läufen, wenn er deutlich über dem üblichen liegt. Gilt,
   * solange max_hr und birth_year fehlen.
   */
  measured_max_hr: number | null
  /** Dasselbe ohne diese Bedingung. Mit birth_year gilt der höhere Wert aus Formel und Läufen. */
  highest_hr: number | null
  /** null, wenn es weder eigene Zonen noch einen maximalen Puls gibt. */
  zones: Zones | null
}

/** Wie im Backend (app/coach/zones.py): Obergrenzen der Zonen 1 bis 4 in Prozent. */
export const ESTIMATE_SHARES = [0.6, 0.75, 0.82, 0.9]

export function estimateZones(maxHr: number): number[] {
  return ESTIMATE_SHARES.map((share) => Math.round(share * maxHr))
}

/** Wie im Backend (app/coach/training.py): maximaler Puls nach dem Alter. */
export function maxHrByAge(birthYear: number): number {
  return Math.round(208 - 0.7 * (new Date().getFullYear() - birthYear))
}

export function fetchProfile(signal: AbortSignal): Promise<ProfileView | null> {
  return requestJson<ProfileView | null>('/api/profile', { signal })
}

/** Wird ausgelöst, wenn das Profil gespeichert wurde, z. B. für die Kopfzeile. */
export const PROFILE_SAVED = 'profile-saved'

export async function saveProfile(profile: Profile): Promise<ProfileView> {
  const saved = await requestJson<ProfileView>('/api/profile', {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(profile),
  })
  window.dispatchEvent(new Event(PROFILE_SAVED))
  return saved
}
