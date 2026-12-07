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

type Texts = {
  label: string
  question: string
  details: string
  accept: string
  decline: string
  accepted: string
  declined: string
}

function texts({ kind, session, missed_day: missedDay }: Proposal, day: string): Texts {
  const title = describeSession(session).title
  const duration = session.minutes ? `, ${formatMinutes(session.minutes)}` : ''
  if (kind === 'offer') {
    return {
      label: 'Angebot: harte Einheit',
      question: `${day === 'heute' ? 'Heute' : 'Morgen'} statt locker: ${title}?`,
      details: `${duration.slice(2)}. Ein harter Reiz pro Woche hilft dir, schneller zu werden.`,
      accept: 'Annehmen',
      decline: 'Locker bleiben',
      accepted: `Du läufst ${day} ${title} statt locker.`,
      declined: 'Es bleibt beim lockeren Lauf. Das nächste Angebot kommt frühestens in einer Woche.',
    }
  }
  const weekday = missedDay ? formatWeekdayOnly(missedDay) : ''
  const name = session.kind === 'hard' ? 'harte' : 'lange'
  return {
    label: 'Ausgefallene Einheit',
    question: `Am ${weekday} fehlt deine ${name} Einheit. Möchtest du sie ${day} nachholen?`,
    details: `${title}${duration}.`,
    accept: 'Nachholen',
    decline: 'Weglassen',
    accepted: `Du holst ${day} die ${name} Einheit vom ${weekday} nach.`,
    declined: `Die ${name} Einheit vom ${weekday} lässt du weg.`,
  }
}

/** Vorschlag zum Annehmen oder Ablehnen: nachholen oder hart statt locker. */
function ProposalCard({ proposal, day, onDecide }: Props) {
  const [saveState, setSaveState] = useState<'idle' | 'saving' | 'error'>('idle')
  const firstButton = useRef<HTMLButtonElement>(null)
  const decidedHere = useRef(false)
  const { choice } = proposal
  const text = texts(proposal, day)
  const saving = saveState === 'saving'

  useEffect(() => {
    // Die Knöpfe werden ausgetauscht, per Tastatur ginge sonst der Fokus verloren.
    if (decidedHere.current) firstButton.current?.focus()
    decidedHere.current = false
  }, [choice])

  async function decide(next: ProposalChoice | null) {
    // Nicht über disabled gesperrt: Ein gesperrter Knopf verliert den Fokus.
    if (saving) return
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
    <section className={`card proposal ${proposal.kind}`} aria-label={text.label}>
      <div className="proposal-text" aria-live="polite">
        {choice === null && (
          <>
            <p>
              <strong>{text.question}</strong>
            </p>
            <p>
              {text.details}
              {proposal.kind === 'make_up' && (
                <>
                  {' '}
                  Doch gelaufen? Dann <a href={hrefFor('import')}>importiere den Lauf</a>.
                </>
              )}
            </p>
          </>
        )}
        {choice === 'accept' && <p>{text.accepted}</p>}
        {choice === 'decline' && <p>{text.declined}</p>}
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
              aria-disabled={saving}
              onClick={() => void decide('accept')}
            >
              {text.accept}
            </button>
            <button
              type="button"
              className="button secondary small"
              aria-disabled={saving}
              onClick={() => void decide('decline')}
            >
              {text.decline}
            </button>
          </>
        ) : (
          <button
            ref={firstButton}
            type="button"
            className="button secondary small"
            aria-disabled={saving}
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
