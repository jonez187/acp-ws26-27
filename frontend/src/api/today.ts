import type { Activity } from './activities'
import { requestJson } from './client'
import type { BestDistance } from './progress'

/** short ist ein lockerer, kurzer Lauf. */
export type SessionKind = 'rest' | 'short' | 'easy' | 'long' | 'hard'
/** unknown: Die Daten reichen nicht, um zu sagen, ob der Lauf hart war. */
export type RunKind = 'hard' | 'long' | 'easy' | 'unknown'

export type Intervals = { count: number; work_s: number; rest_s: number }
/** Schwellen- oder VO2max-Intervalle. */
export type Focus = 'threshold' | 'vo2max'

export type Session = {
  kind: SessionKind
  /** Spanne, null beim Ruhetag. */
  minutes: [number, number] | null
  /** Nur bei harten Einheiten: Ablauf, Art und Stufe (1 bis 3). */
  intervals: Intervals | null
  focus: Focus | null
  stage: number | null
}

export type Recommendation = {
  rule: string
  rule_text: string
  /** Zu wenig Daten für eine persönliche Empfehlung. */
  is_general: boolean
  session: Session
  /** Höchstens so belastend wie die Empfehlung, die belastendste zuerst. */
  alternatives: Session[]
  facts: string[]
  /** Warum die eigene Planung für diesen Tag nicht mehr geht. null, wenn sie gilt. */
  plan_problem: string | null
}

export type ProposalChoice = 'accept' | 'decline'
/** Rückmeldung zur Empfehlung eines Tages. fits: Die Empfehlung passt so. */
export type Reaction = 'fits' | 'less_time' | 'unwell'

/**
 * Vorschlag: make_up holt eine ausgefallene Einheit nach, offer ist hart statt locker, short
 * kurz und locker statt Pause nach einem harten oder langen Tag (US-30).
 */
export type Proposal = {
  kind: 'make_up' | 'offer' | 'short'
  /** Nur beim Nachholen. */
  missed_day: string | null
  session: Session
  /** null: noch nicht entschieden. */
  choice: ProposalChoice | null
}

/** Hinweis zum Tag und was die KI daraufhin gewählt hat (US-15). */
export type Note = {
  text: string
  /** Was die Regeln geplant hatten. */
  planned: Session
  /** Was zur Wahl oder als Vorschlag bereitstand, chosen ist der Index der Wahl. */
  options: Session[]
  chosen: number
  /** Begründung der KI. */
  reason: string
  model: string
  /** Klingt nach Beschwerden. Dann gab es nur Leichteres zur Wahl. */
  complaint: boolean
  /**
   * Vorschlag: lockerer Lauf statt eines nicht möglichen Wunsches (US-26) oder ein Wunsch, der
   * geht, aber nicht ideal ist (US-27). null ohne.
   */
  alternative: Session | null
  /** true: übernommen, dann ist sie die Empfehlung. false: verworfen. null: noch offen. */
  accepted: boolean | null
  /** Ob es auch um andere Tage geht. Die ändert man selbst in der Planung (US-36). */
  to_plan: boolean
  /** Der Tag, wenn es genau einer ist. */
  plan_day: string | null
}

export type FeedbackRating = 'helpful' | 'not_helpful'

/** Feedback zur Empfehlung des Tages (US-11). */
export type Feedback = {
  rating: FeedbackRating
  comment: string | null
}

/** Welche Begründung zu sehen war. null: Sie war nicht aufgeklappt. */
export type TextSource = 'ai' | 'rules' | null

export type RunSummary = {
  id: number
  /** Tag in Ortszeit, z. B. "2026-12-01". */
  day: string
  distance_m: number
  minutes: number
  kind: RunKind
  /** Aufzeichnungen der Einheit, etwa mit getrenntem Ein- und Auslaufen. id ist die wichtigste. */
  parts: number
  /** Ihre ids, die älteste zuerst. Leer bei einer einzelnen Aufzeichnung. */
  part_ids: number[]
}

export type WeekDay = {
  day: string
  runs: RunSummary[]
}

/** Voraussichtliche Einheit an einem Tag nach der Empfehlung. */
export type PreviewDay = {
  day: string
  session: Session
  /** Selbst geplant, anders als vom Coach vorgeschlagen (US-33). */
  is_own: boolean
}

export type Pause = {
  start: string
  /** Erster Tag, an dem es wieder ging. null: noch nicht. */
  fit: string | null
  /** Spätester Tag, der sich dafür angeben lässt. */
  latest: string
  /** Ob sich fit noch ändern lässt. */
  can_change: boolean
}

/** Verbesserte Bestzeit im letzten Lauf, bei mehreren die über die längste Distanz (US-23). */
export type NewBest = {
  activity_id: number
  distance: BestDistance
  seconds: number
  improvement_s: number
  others: number
}

export type TodayContent = {
  today: string
  /** Tag der Empfehlung: heute, nach einem heutigen Lauf morgen. */
  day: string
  headline: string
  recommendation: Recommendation
  proposal: Proposal | null
  reaction: Reaction | null
  /** Letzte Pause nach "Fühl mich nicht gut" (US-38), null ohne. */
  pause: Pause | null
  /** Ob "weniger Zeit" etwas ändern würde. An Ruhetagen nicht. */
  can_shorten: boolean
  /** Hinweis zum Tag, nach dem die KI gewählt hat. */
  note: Note | null
  /** Kennt die Empfehlung, die zu sehen ist. Für das Feedback. */
  recommendation_key: string
  /** Feedback zu diesem Tag, null ohne. */
  feedback: Feedback | null
  used_runs: RunSummary[]
  /** Montag bis Sonntag der laufenden Woche. */
  week: WeekDay[]
  /**
   * Voraussichtliche Einheiten nach dem Tag der Empfehlung bis Sonntag. Leer ohne Rhythmus
   * und bei zu wenig Daten.
   */
  preview: PreviewDay[]
  /** Ob sich die nächsten Tage planen lassen (US-33). */
  can_plan: boolean
  /** Ob nach Sonntag schon etwas selbst geplant ist. */
  has_later_plan: boolean
  last_run: RunSummary
  new_best: NewBest | null
  /** Die Läufe aus used_runs und last_run mit Namen und Streckenform. */
  activities: Activity[]
}

export type Today =
  | { missing: 'profile' | 'runs'; content: null }
  | { missing: null; content: TodayContent }

/**
 * Warum es keinen Text der KI gibt: kein Schlüssel, im Profil ausgeschaltet, Fehler oder
 * Zeitüberschreitung, eine Antwort mit Angaben, die nicht übergeben wurden, oder
 * "Fühl mich nicht gut".
 */
export type ExplanationReason = 'no_key' | 'off' | 'error' | 'invalid' | 'unwell'

/** Erklärung der Empfehlung durch die KI (US-10). fallback: Es gilt die Begründung der Regeln. */
export type Explanation = {
  source: 'ai' | 'fallback'
  /** Nur bei source "ai". */
  text: string | null
  reason: ExplanationReason | null
  model: string | null
}

export function fetchToday(signal: AbortSignal): Promise<Today> {
  return requestJson<Today>('/api/today', { signal })
}

/** Erklärung der aktuellen Empfehlung. Pro Empfehlung fragt das Backend die KI nur einmal. */
export function fetchExplanation(signal: AbortSignal): Promise<Explanation> {
  return requestJson<Explanation>('/api/today/explanation', { signal })
}

/** Nimmt den Vorschlag an, verwirft ihn oder nimmt die Entscheidung zurück (null). */
export function decideProposal(day: string, choice: ProposalChoice | null): Promise<Today> {
  return requestJson<Today>('/api/today/choice', {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ day, choice }),
  })
}

/** Speichert die Rückmeldung zum Tag oder nimmt sie zurück (null). */
export function saveReaction(day: string, reaction: Reaction | null): Promise<Today> {
  return requestJson<Today>('/api/today/reaction', {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ day, reaction }),
  })
}

/** Beendet die Pause oder korrigiert, seit welchem Tag es wieder ging. */
export function saveFit(day: string, since: string): Promise<Today> {
  return requestJson<Today>('/api/today/fit', {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ day, since }),
  })
}

/**
 * Sendet, ob die Empfehlung geholfen hat. Einmal pro Tag. Hat sich die Empfehlung inzwischen
 * geändert, gibt es 409.
 */
export function saveFeedback(
  day: string,
  key: string,
  rating: FeedbackRating,
  comment: string | null,
  textSource: TextSource,
): Promise<Feedback> {
  return requestJson<Feedback>('/api/today/feedback', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ day, key, rating, comment, text_source: textSource }),
  })
}

/**
 * chosen: Die KI hat gewählt. removed: Der Hinweis ist entfernt. error: keine Antwort der KI.
 * invalid: Die Antwort passte nicht. Bei error und invalid gilt die Empfehlung der Regeln.
 */
export type NoteOutcome = 'chosen' | 'removed' | 'error' | 'invalid'

export type NoteResult = { result: NoteOutcome; today: Today }

/** Übernimmt oder verwirft den lockeren Lauf, den die KI statt eines Wunsches vorschlägt. */
export function decideAlternative(day: string, accept: boolean): Promise<Today> {
  return requestJson<Today>('/api/today/note/alternative', {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ day, accept }),
  })
}

/** Die KI wählt nach dem Hinweis zum Tag. null oder leer entfernt ihn. */
export function saveNote(day: string, text: string | null): Promise<NoteResult> {
  return requestJson<NoteResult>('/api/today/note', {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ day, text }),
  })
}
