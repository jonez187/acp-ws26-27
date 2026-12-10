import { requestJson } from './client'

export type Goal = '10k' | 'half_marathon' | 'marathon' | 'fitness'

export type Profile = {
  goal: Goal
  /** null: Es gilt der höchste gemessene Wert. */
  max_hr: number | null
}

export function fetchProfile(signal: AbortSignal): Promise<Profile | null> {
  return requestJson<Profile | null>('/api/profile', { signal })
}

/** Wird ausgelöst, wenn das Profil gespeichert wurde, z. B. für die Kopfzeile. */
export const PROFILE_SAVED = 'profile-saved'

export async function saveProfile(profile: Profile): Promise<Profile> {
  const saved = await requestJson<Profile>('/api/profile', {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(profile),
  })
  window.dispatchEvent(new Event(PROFILE_SAVED))
  return saved
}
