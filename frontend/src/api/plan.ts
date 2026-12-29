import { requestJson } from './client'
import type { Session } from './today'

/** Was sich planen lässt. Wie genau die Einheit aussieht, entscheidet der Coach. */
export type PlanKind = 'rest' | 'easy' | 'hard' | 'long'
export type PlanLevel = 'fits' | 'not_ideal' | 'impossible'

export type Verdict = {
  level: PlanLevel
  /** Nennt auch die Tage, an denen es liegt. */
  reason: string | null
}

export type PlanDay = {
  day: string
  kind: PlanKind
  session: Session
  /** Was der Coach vorgeschlagen hatte. */
  coach_kind: PlanKind
}

/** Ein Tag nach den planbaren. lost: Die Einheit fällt aus. own: Sie wurde hierher gelegt. */
export type AfterDay = { day: string; kind: PlanKind; state: 'expected' | 'lost' | 'own' }

/** Eine Einheit, die auf einen Tag nach den planbaren gelegt wurde. */
export type PlannedLater = { day: string; kind: 'hard' | 'long' }

/** Die Planung, wie sie gespeichert wird: die Art für jeden der 7 Tage und was danach kommt. */
export type PlanState = { kinds: PlanKind[]; later: PlannedLater[] }

/** Ein früherer Stand, mit den Vorschlägen des Coaches von damals. */
export type PlanSnapshot = PlanState & { coachKinds: PlanKind[] }

/** Eine zweite Einheit, die verschoben wird, damit die Planung passt. */
export type PlanSolution = PlanState & { kind: PlanKind; day: string }

export type PlanChange = { day: string; kind: PlanKind; verdict: Verdict }

/** Die nächsten 7 Tage und die 7 danach (US-33). Was geht, entscheidet immer das Backend. */
export type Plan = {
  today: string
  days: PlanDay[]
  after: AfterDay[]
  later: PlannedLater[]
  verdict: Verdict
  /** Zu einem Hinweis auf eine Einheit, die ausfällt. */
  solution: PlanSolution | null
  /** Geplante Einheiten, die inzwischen nicht mehr gehen. */
  problems: PlanChange[]
  /** Ob etwas vom Vorschlag des Coaches abweicht. */
  is_own: boolean
  /** Tage, an denen der Coach nur wegen des gestiegenen Umfangs locker plant. */
  held_back: string[]
  /** Was passiert, wenn zwei Tage tauschen. Paare mit derselben Art fehlen. */
  moves: { days: [string, string]; verdict: Verdict }[]
  /** Was passiert, wenn ein Tag so geändert wird. */
  changes: PlanChange[]
}

export type PlanResult = {
  plan: Plan
  /** Warum es nicht geht, dann ist plan unverändert. null: übernommen. */
  rejected: Verdict | null
  solution: PlanSolution | null
}

export function fetchPlan(signal: AbortSignal): Promise<Plan> {
  return requestJson<Plan>('/api/plan', { signal })
}

/** target: der Tag, auf den etwas verschoben wurde. Eine Lösung lässt ihn, wie er ist. */
export function savePlan(
  day: string,
  { kinds, later, coachKinds }: PlanState & Partial<PlanSnapshot>,
  target: string | null,
): Promise<PlanResult> {
  return requestJson<PlanResult>('/api/plan', {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ day, kinds, later, target, coach_kinds: coachKinds }),
  })
}

/** Zurück zum Vorschlag des Coaches. */
export function resetPlan(): Promise<Plan> {
  return requestJson<Plan>('/api/plan', { method: 'DELETE' })
}
