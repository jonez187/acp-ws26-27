import type { RunKind, SessionKind } from './api/today'

/** Ein Abschnitt im Ablauf. Die Dauer bestimmt nur das Verhältnis der Breiten. */
export type SessionStep = { minutes: number; effort: 'easy' | 'hard' }

type SessionText = {
  title: string
  /** Kurz für die Wochenleiste. */
  label: string
  intensity: string
  summary: string
  steps: SessionStep[]
}

const TALKING = 'Gleichmäßig und ruhig, du kannst dich dabei unterhalten.'

const HARD_STEPS: SessionStep[] = [
  { minutes: 10, effort: 'easy' },
  ...Array.from({ length: 5 }, (_, index): SessionStep[] => [
    { minutes: 3, effort: 'hard' },
    ...(index < 4 ? [{ minutes: 2, effort: 'easy' } as const] : []),
  ]).flat(),
  { minutes: 10, effort: 'easy' },
]

/** Feste Texte und Abläufe pro Art. Entschieden wird im Backend. */
export const SESSIONS: Record<SessionKind, SessionText> = {
  rest: {
    title: 'Ruhetag',
    label: 'Pause',
    intensity: 'Pause',
    summary: 'Kein Lauf. Ein Spaziergang ist in Ordnung.',
    steps: [],
  },
  short: {
    title: 'Kurzer lockerer Lauf',
    label: 'locker',
    intensity: 'locker',
    summary: TALKING,
    steps: [{ minutes: 30, effort: 'easy' }],
  },
  easy: {
    title: 'Lockerer Lauf',
    label: 'locker',
    intensity: 'locker',
    summary: TALKING,
    steps: [{ minutes: 45, effort: 'easy' }],
  },
  long: {
    title: 'Langer Lauf',
    label: 'lang',
    intensity: 'locker',
    summary: `${TALKING} Das gilt auch für den letzten Kilometer.`,
    steps: [{ minutes: 90, effort: 'easy' }],
  },
  hard: {
    title: 'Intervalle 5 × 3 Minuten',
    label: 'hart',
    intensity: 'hart',
    summary:
      '10 Minuten locker einlaufen, dann fünfmal 3 Minuten zügig mit 2 Minuten Traben dazwischen, ' +
      'zum Schluss 10 Minuten auslaufen. Zügig heißt: Du bringst nur noch einzelne Worte heraus.',
    steps: HARD_STEPS,
  },
}

export const RUN_KINDS: Record<RunKind, string> = {
  hard: 'hart',
  long: 'lang',
  easy: 'locker',
  unknown: 'unklar',
}

/** [25, 35] → "25–35 min" */
export function formatMinutes([low, high]: [number, number]): string {
  return `${low}–${high} min`
}
