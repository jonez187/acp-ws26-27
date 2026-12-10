import { useEffect, useId, useRef, useState } from 'react'
import type { Feedback, FeedbackRating } from '../api/today'
import SmoothHeight from './SmoothHeight'

type Props = {
  feedback: Feedback | null
  /** Wirft, wenn das Feedback nicht gesendet werden konnte. */
  onSend: (rating: FeedbackRating, comment: string | null) => Promise<void>
}

const RATINGS: { rating: FeedbackRating; label: string }[] = [
  { rating: 'helpful', label: 'Ja' },
  { rating: 'not_helpful', label: 'Nein' },
]

const MAX_LENGTH = 500

/** Daumen hoch. Für "Nein" gedreht. */
function Thumb() {
  return (
    <svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true">
      <path d="M7 10v10H4.5A1.5 1.5 0 0 1 3 18.5v-7A1.5 1.5 0 0 1 4.5 10Z" />
      <path d="M7 10l3.6-6.3a1.6 1.6 0 0 1 2.9 1.1L12.8 9h5.6a2 2 0 0 1 2 2.3l-1.2 7A2 2 0 0 1 17.2 20H7" />
    </svg>
  )
}

/**
 * Ob die Empfehlung geholfen hat, optional mit einem Text dazu (US-11). Einmal pro Tag,
 * danach steht nur noch der Dank da.
 */
function RecommendationFeedback({ feedback, onSend }: Props) {
  const [rating, setRating] = useState<FeedbackRating | null>(null)
  const [draft, setDraft] = useState('')
  const [sendState, setSendState] = useState<'idle' | 'sending' | 'error'>('idle')
  const thanks = useRef<HTMLParagraphElement>(null)
  // Nur direkt nach dem Senden: Fokus auf den Dank und eine kleine Animation.
  const [sentHere, setSentHere] = useState(false)
  const id = useId()
  const sending = sendState === 'sending'

  useEffect(() => {
    // Formular und Knöpfe verschwinden, per Tastatur ginge sonst der Fokus verloren.
    if (feedback && sentHere) thanks.current?.focus()
  }, [feedback, sentHere])

  if (feedback) {
    return (
      <SmoothHeight>
        <div className={`feedback done${sentHere ? ' just-sent' : ''}`}>
          <svg
            className="feedback-check"
            viewBox="0 0 24 24"
            width="28"
            height="28"
            aria-hidden="true"
          >
            <circle cx="12" cy="12" r="10" />
            <path d="m7.5 12.5 3 3 6-6.5" />
          </svg>
          <p ref={thanks} className="feedback-thanks" role="status" tabIndex={-1}>
            Danke für dein Feedback!
          </p>
        </div>
      </SmoothHeight>
    )
  }

  async function send() {
    // Nicht über disabled gesperrt: Ein gesperrter Knopf verliert den Fokus.
    if (sending || !rating) return
    setSendState('sending')
    setSentHere(true)
    try {
      await onSend(rating, draft.trim() || null)
    } catch {
      setSentHere(false)
      setSendState('error')
    }
  }

  return (
    <SmoothHeight>
      <form
        className="feedback"
        aria-labelledby={`${id}-question`}
        onSubmit={(event) => {
          event.preventDefault()
          void send()
        }}
      >
        <div className="feedback-row">
          <div>
            <p id={`${id}-question`} className="feedback-question">
              War die Empfehlung hilfreich?
            </p>
            <p className="feedback-sub">Für die Weiterentwicklung der App.</p>
          </div>
          <div className="feedback-buttons" role="group" aria-labelledby={`${id}-question`}>
            {RATINGS.map((item) => (
              <button
                key={item.rating}
                type="button"
                className={`feedback-button ${item.rating}`}
                aria-pressed={rating === item.rating}
                aria-disabled={sending}
                onClick={() => {
                  if (sending) return
                  // Nochmal antippen nimmt die Wahl zurück.
                  setRating(rating === item.rating ? null : item.rating)
                  setSendState('idle')
                }}
              >
                <Thumb />
                {item.label}
              </button>
            ))}
          </div>
        </div>

        {rating && (
          <div className="feedback-form">
            <label htmlFor={`${id}-text`}>
              {rating === 'helpful' ? 'Was hat gepasst?' : 'Was hat nicht gepasst?'}{' '}
              <span className="feedback-optional">optional</span>
            </label>
            <textarea
              id={`${id}-text`}
              rows={3}
              maxLength={MAX_LENGTH}
              value={draft}
              aria-describedby={`${id}-hint`}
              onChange={(event) => setDraft(event.target.value)}
            />
            <p id={`${id}-hint`} className="hint">
              Bitte nichts Persönliches, also keine Namen und keine Angaben zu deiner Gesundheit.
            </p>
            <button type="submit" className="button small" aria-disabled={sending}>
              {sending ? 'Wird gesendet …' : 'Feedback senden'}
            </button>
          </div>
        )}

        {sendState === 'error' && (
          <p className="error" role="alert">
            Das konnte nicht gesendet werden. Lade die Seite neu und versuche es noch einmal.
          </p>
        )}
      </form>
    </SmoothHeight>
  )
}

export default RecommendationFeedback
