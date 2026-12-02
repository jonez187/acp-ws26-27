import type { Focus, Intervals, RunKind, Session, SessionKind } from './api/today'

/** Ein Abschnitt im Ablauf. Die Dauer bestimmt nur das Verhältnis der Breiten. */
export type SessionStep = { minutes: number; effort: 'easy' | 'hard' }

type SessionText = {
  title: string
  intensity: string
  summary: string
  steps: SessionStep[]
}

/** Kurz für die Wochenleiste. */
export const SESSION_LABELS: Record<SessionKind, string> = {
  rest: 'Pause',
  short: 'locker',
  easy: 'locker',
  long: 'lang',
  hard: 'hart',
}

export const RUN_KINDS: Record<RunKind, string> = {
  hard: 'hart',
  long: 'lang',
  easy: 'locker',
  unknown: 'unklar',
}

const TALKING = 'Gleichmäßig und ruhig, du kannst dich dabei unterhalten.'
const WARM_UP_MINUTES = 10

const numberFormat = new Intl.NumberFormat('de-DE', { maximumFractionDigits: 1 })

/** 240 → "4 Minuten", 150 → "2,5 Minuten", 90 → "90 Sekunden" */
function formatSpan(seconds: number): string {
  return seconds < 120 ? `${seconds} Sekunden` : `${numberFormat.format(seconds / 60)} Minuten`
}

function intervalSteps({ count, work_s: work, rest_s: rest }: Intervals): SessionStep[] {
  const blocks = Array.from({ length: count }, (_, index): SessionStep[] => [
    ...(index > 0 ? [{ minutes: rest / 60, effort: 'easy' } as const] : []),
    { minutes: work / 60, effort: 'hard' },
  ])
  const warmUp: SessionStep = { minutes: WARM_UP_MINUTES, effort: 'easy' }
  return [warmUp, ...blocks.flat(), warmUp]
}

const FOCUS_TEXTS: Record<Focus, { name: string; pace: string; feeling: string }> = {
  threshold: {
    name: 'Schwellenintervalle',
    pace: 'angenehm hart',
    feeling: 'Angenehm hart heißt: Kurze Sätze gehen noch.',
  },
  vo2max: {
    name: 'VO2max-Intervalle',
    pace: 'zügig',
    feeling: 'Zügig heißt: Du bringst nur noch einzelne Worte heraus.',
  },
}

/** Texte und Ablauf einer Einheit. Entschieden wird im Backend. */
export function describeSession({ kind, intervals, focus }: Session): SessionText {
  if (kind === 'hard' && intervals) {
    // Geschützte Leerzeichen, damit "3 × 5 Minuten" nicht auseinanderbricht.
    const work = `${intervals.count} × ${formatSpan(intervals.work_s).replace(' ', ' ')}`
    const texts = focus ? FOCUS_TEXTS[focus] : null
    return {
      title: `${texts?.name ?? 'Intervalle'} ${work}`,
      intensity: 'hart',
      summary:
        `${WARM_UP_MINUTES} Minuten locker einlaufen, dann ${work} ${texts?.pace ?? 'zügig'} mit ` +
        `${formatSpan(intervals.rest_s)} Traben dazwischen, zum Schluss ${WARM_UP_MINUTES} ` +
        'Minuten auslaufen. ' +
        (texts?.feeling ?? 'Wähle das Tempo so, dass du alle Abschnitte gleich schnell schaffst.'),
      steps: intervalSteps(intervals),
    }
  }
  const single: SessionStep[] = [{ minutes: 1, effort: 'easy' }]
  switch (kind) {
    case 'rest':
      return {
        title: 'Ruhetag',
        intensity: 'Pause',
        summary: 'Kein Lauf. Ein Spaziergang ist in Ordnung.',
        steps: [],
      }
    case 'short':
      return {
        title: 'Kurzer lockerer Lauf',
        intensity: 'locker',
        summary: TALKING,
        steps: single,
      }
    case 'long':
      return {
        title: 'Langer Lauf',
        intensity: 'locker',
        summary: `${TALKING} Das gilt auch für den letzten Kilometer.`,
        steps: single,
      }
    default:
      return { title: 'Lockerer Lauf', intensity: 'locker', summary: TALKING, steps: single }
  }
}

/** [25, 35] → "25–35 min" */
export function formatMinutes([low, high]: [number, number]): string {
  return `${low}–${high} min`
}
