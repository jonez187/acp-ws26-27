import { useEffect, useRef, useState } from 'react'
import type { Reaction } from '../api/today'

type Props = {
  reaction: Reaction | null
  /** Tag der Empfehlung, "heute" oder "morgen". */
  day: string
  /** Ob "weniger Zeit" etwas ändern würde. An Ruhetagen nicht. */
  canShorten: boolean
  /** Wirft, wenn die Rückmeldung nicht gespeichert werden konnte. */
  onReact: (reaction: Reaction | null) => Promise<void>
  /** Ob statt der Pause der kurze Lauf gewählt ist (US-30). null: steht nicht zur Wahl. */
  shortRun: boolean | null
  /** Wirft wie onReact. */
  onShortRun: (chosen: boolean) => Promise<void>
}

const ADJUSTMENTS: { reaction: 'less_time' | 'unwell'; label: string }[] = [
  { reaction: 'less_time', label: 'Weniger Zeit' },
  { reaction: 'unwell', label: 'Fühl mich nicht gut' },
]

/**
 * Rückmeldung zur Empfehlung: passt so, weniger Zeit oder nicht gut. Nach einem harten oder
 * langen Tag geht statt der Pause auch ein kurzer Lauf.
 */
function DayReaction(props: Props) {
  const { reaction, day, canShorten, onReact, shortRun, onShortRun } = props
  const [saveState, setSaveState] = useState<'idle' | 'saving' | 'error'>('idle')
  const changeButton = useRef<HTMLButtonElement>(null)
  const fitsButton = useRef<HTMLButtonElement>(null)
  const changedHere = useRef(false)
  const saving = saveState === 'saving'

  useEffect(() => {
    // Die Knöpfe werden ausgetauscht, per Tastatur ginge sonst der Fokus verloren.
    if (!changedHere.current) return
    changedHere.current = false
    if (reaction === 'fits') changeButton.current?.focus()
    else if (reaction === null) fitsButton.current?.focus()
  }, [reaction])

  async function save(change: () => Promise<void>) {
    // Nicht über disabled gesperrt: Ein gesperrter Knopf verliert den Fokus.
    if (saving) return
    setSaveState('saving')
    try {
      await change()
      setSaveState('idle')
    } catch {
      changedHere.current = false
      setSaveState('error')
    }
  }

  function react(next: Reaction | null) {
    return save(() => {
      changedHere.current = true
      return onReact(next)
    })
  }

  return (
    <div className="day-reaction">
      {reaction === 'fits' ? (
        <div className="reaction-row">
          <p role="status">Für {day} vorgemerkt.</p>
          <button
            ref={changeButton}
            type="button"
            className="link-button"
            aria-disabled={saving}
            onClick={() => void react(null)}
          >
            Doch ändern
          </button>
        </div>
      ) : (
        <div className="reaction-row" role="group" aria-label="Passt die Empfehlung?">
          {reaction === null && (
            <button
              ref={fitsButton}
              type="button"
              className="reaction-button primary"
              aria-disabled={saving}
              onClick={() => void react('fits')}
            >
              Passt
            </button>
          )}
          {shortRun !== null && (
            <button
              type="button"
              className="reaction-button"
              aria-disabled={saving}
              onClick={() => void save(() => onShortRun(!shortRun))}
            >
              {shortRun ? 'Doch Pause' : 'Lieber kurz laufen'}
            </button>
          )}
          {ADJUSTMENTS.filter((item) => item.reaction !== 'less_time' || canShorten).map(
            (item) => (
              <button
                key={item.reaction}
                type="button"
                className="reaction-button"
                aria-pressed={reaction === item.reaction}
                aria-disabled={saving}
                onClick={() => void react(reaction === item.reaction ? null : item.reaction)}
              >
                {item.label}
              </button>
            ),
          )}
        </div>
      )}
      {saveState === 'error' && (
        <p className="reaction-error" role="alert">
          Das konnte nicht gespeichert werden. Lade die Seite neu und versuche es noch einmal.
        </p>
      )}
    </div>
  )
}

export default DayReaction
