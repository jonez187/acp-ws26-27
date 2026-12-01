import { requestJson } from './client'

export type Goal = '10k' | 'half_marathon' | 'marathon' | 'fitness'
export type ExperienceLevel = 'beginner' | 'intermediate' | 'advanced'
export type RunningDays = 2 | 3 | 4 | 5 | 6

export type Profile = {
  goal: Goal
  experience_level: ExperienceLevel
  running_days: RunningDays
  /** null: Es gilt der höchste gemessene Wert. */
  max_hr: number | null
}

export function fetchProfile(signal: AbortSignal): Promise<Profile | null> {
  return requestJson<Profile | null>('/api/profile', { signal })
}

export function saveProfile(profile: Profile): Promise<Profile> {
  return requestJson<Profile>('/api/profile', {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(profile),
  })
}
