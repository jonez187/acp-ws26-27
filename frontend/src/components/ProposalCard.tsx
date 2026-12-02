import { useEffect, useRef, useState } from 'react'
import type { Proposal, ProposalChoice } from '../api/today'
import { formatWeekdayOnly } from '../format'
import { hrefFor } from '../routing'
import { describeSession, formatMinutes } from '../sessions'

type Props = {
  proposal: Proposal
  /** Tag der Empfehlung, "heute" oder "morgen". */
  day: string
  /** Wirft, wenn die Entscheidung nicht gespeichert werden konnte. */
  onDecide: (choice: ProposalChoice | null) => Promise<void>
}

/** Vorschlag, eine ausgefallene Einheit nachzuholen. */
function ProposalCard({ proposal, day, onDecide }: Props) {
  const [saveState, setSaveState] = useState<'idle' | 'saving' | 'error'>('idle')
  const firstButton = useRef<HTMLButtonElement>(null)
  const decidedHere = useRef(false)
  const { choice, session } = proposal
  const weekday = formatWeekdayOnly(proposal.missed_day)
  const name = session.kind === 'hard' ? 'harte' : 'lange'

  useEffect(() => {
    // Die Knöpfe werden ausgetauscht, per Tastatur ginge sonst der Fokus verloren.
    if (decidedHere.current) firstButton.current?.focus()
    decidedHere.current = false
  }, [choice])

  async function decide(next: ProposalChoice | null) {
    setSaveState('saving')
    decidedHere.current = true
    try {
      await onDecide(next)
      setSaveState('idle')
    } catch {
      decidedHere.current = false
      setSaveState('error')
    }
  }

  return (
    <section className="card proposal" aria-label="Ausgefallene Einheit">
      <div className="proposal-text" aria-live="polite">
        {choice === null && (
          <>
            <p>
              <strong>
                Am {weekday} fehlt deine {name} Einheit. Möchtest du sie {day} nachholen?
              </strong>
            </p>
            <p>
              {describeSession(session).title}
              {session.minutes && `, ${formatMinutes(session.minutes)}`}. Doch gelaufen? Dann{' '}
              <a href={hrefFor('import')}>importiere den Lauf</a>.
            </p>
          </>
        )}
        {choice === 'make_up' && (
          <p>
            Du holst {day} die {name} Einheit vom {weekday} nach.
          </p>
        )}
        {choice === 'skip' && (
          <p>
            Die {name} Einheit vom {weekday} lässt du weg.
          </p>
        )}
        {saveState === 'error' && (
          <p className="error" role="alert">
            Das konnte nicht gespeichert werden. Lade die Seite neu und versuche es noch einmal.
          </p>
        )}
      </div>
      <div className="proposal-actions">
        {choice === null ? (
          <>
            <button
              ref={firstButton}
              type="button"
              className="button small"
              disabled={saveState === 'saving'}
              onClick={() => void decide('make_up')}
            >
              Nachholen
            </button>
            <button
              type="button"
              className="button secondary small"
              disabled={saveState === 'saving'}
              onClick={() => void decide('skip')}
            >
              Weglassen
            </button>
          </>
        ) : (
          <button
            ref={firstButton}
            type="button"
            className="button secondary small"
            disabled={saveState === 'saving'}
            onClick={() => void decide(null)}
          >
            Rückgängig
          </button>
        )}
      </div>
    </section>
  )
}

export default ProposalCard
