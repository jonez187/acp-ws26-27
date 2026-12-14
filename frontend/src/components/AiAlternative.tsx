import { useEffect, useRef, useState } from 'react'
import type { Note } from '../api/today'
import { describeSession, formatMinutes } from '../sessions'
import SmoothHeight from './SmoothHeight'

type Props = {
  note: Note
  /** true übernimmt den Vorschlag, false verwirft ihn. Wirft, wenn das nicht ging. */
  onDecide: (accept: boolean) => Promise<void>
}

/**
 * Was die KI nach einem Wunsch vorschlägt: einen lockeren Lauf statt eines nicht möglichen
 * (US-26) oder den Wunsch selbst, wenn er geht, aber nicht ideal ist (US-27). Hängt unten an
 * ihrer Begründung und lässt sich übernehmen oder verwerfen.
 */
function AiAlternative({ note, onDecide }: Props) {
  const [state, setState] = useState<'idle' | 'saving' | 'failed'>('idle')
  const [decidedHere, setDecidedHere] = useState(false)
  const dismissed = useRef<HTMLParagraphElement>(null)
  const { alternative, accepted } = note

  useEffect(() => {
    // Mit dem Vorschlag verschwindet der Knopf, per Tastatur ginge sonst der Fokus verloren.
    if (accepted === false && decidedHere) dismissed.current?.focus()
  }, [accepted, decidedHere])

  async function decide(accept: boolean) {
    // Nicht über disabled gesperrt: Ein gesperrter Knopf verliert den Fokus.
    if (state === 'saving') return
    setState('saving')
    setDecidedHere(true)
    try {
      await onDecide(accept)
      setState('idle')
    } catch {
      setState('failed')
    }
  }

  if (!alternative) return null

  if (accepted === false) {
    return (
      <SmoothHeight>
        {decidedHere && (
          <p ref={dismissed} className="visually-hidden" role="status" tabIndex={-1}>
            Vorschlag verworfen.
          </p>
        )}
      </SmoothHeight>
    )
  }

  if (accepted) {
    return (
      <SmoothHeight>
        <div className={`suggestion-taken${decidedHere ? ' just-taken' : ''}`}>
          <svg
            className="feedback-check"
            viewBox="0 0 24 24"
            width="24"
            height="24"
            aria-hidden="true"
          >
            <circle cx="12" cy="12" r="10" />
            <path d="m7.5 12.5 3 3 6-6.5" />
          </svg>
          <p role="status">
            <strong>Übernommen</strong> statt „{describeSession(note.options[note.chosen]).title}“
          </p>
        </div>
      </SmoothHeight>
    )
  }

  return (
    <SmoothHeight>
      <div className="suggestion reveal">
        {/* Derselbe gestrichelte Kreis wie für geplante Tage in "Diese Woche". */}
        <span className={`pill planned ${alternative.kind}`} aria-hidden="true" />
        <p className="suggestion-text">
          <span className="suggestion-label">
            {alternative.kind === 'hard' || alternative.kind === 'long'
              ? 'Geht, aber nicht ideal'
              : 'Stattdessen möglich'}
          </span>{' '}
          <span className="suggestion-session">
            <strong>{describeSession(alternative).title}</strong>
            {alternative.minutes && <> {formatMinutes(alternative.minutes)}</>}
          </span>
        </p>
        <button
          type="button"
          className="suggestion-take"
          aria-disabled={state === 'saving'}
          onClick={() => void decide(true)}
        >
          Übernehmen
        </button>
        <button
          type="button"
          className="suggestion-dismiss"
          aria-label="Vorschlag verwerfen"
          title="Verwerfen"
          aria-disabled={state === 'saving'}
          onClick={() => void decide(false)}
        >
          <svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true">
            <path d="m7 7 10 10M17 7 7 17" />
          </svg>
        </button>
        {state === 'failed' && (
          <p className="suggestion-problem" role="alert">
            Das konnte nicht gespeichert werden. Lade die Seite neu und versuche es noch einmal.
          </p>
        )}
      </div>
    </SmoothHeight>
  )
}

export default AiAlternative
