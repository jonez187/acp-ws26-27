import { useEffect, useRef, useState } from 'react'
import { fetchExplanation, type Explanation, type ExplanationReason } from '../api/today'
import AiPanel from './AiPanel'

type Props = {
  /** Was zu sehen ist, sobald es geladen ist: Text der KI oder nur die Regeln. */
  onShown?: (source: 'ai' | 'rules') => void
}

type LoadState =
  | { kind: 'loading' }
  | { kind: 'failed' }
  | { kind: 'ready'; explanation: Explanation }

const RULES_BELOW = 'Darunter steht, warum die Regeln das empfehlen.'

const FALLBACK_TEXTS: Record<ExplanationReason, string> = {
  no_key: 'Die Erklärung durch die KI ist nicht eingerichtet.',
  off: 'Die Erklärung durch die KI ist im Profil ausgeschaltet.',
  error: 'Die KI ist gerade nicht erreichbar.',
  invalid: 'Die Antwort der KI passte nicht zu den Angaben und wird deshalb nicht gezeigt.',
  unwell: 'Wenn du dich nicht gut fühlst, geht nichts an die KI.',
}

/**
 * Die KI erklärt die Empfehlung in eigenen Worten (US-10). Wird erst geladen, wenn die
 * Begründung aufgeklappt wird. Ohne KI gilt die Begründung der Regeln.
 */
function AiExplanation({ onShown }: Props) {
  const [state, setState] = useState<LoadState>({ kind: 'loading' })
  // Geladen wird nur einmal pro Empfehlung, auch wenn sich onShown ändert.
  const shown = useRef(onShown)

  useEffect(() => {
    shown.current = onShown
  })

  useEffect(() => {
    const controller = new AbortController()
    fetchExplanation(controller.signal)
      .then((explanation) => {
        setState({ kind: 'ready', explanation })
        shown.current?.(explanation.source === 'ai' && explanation.text ? 'ai' : 'rules')
      })
      .catch(() => {
        if (controller.signal.aborted) return
        setState({ kind: 'failed' })
        shown.current?.('rules')
      })
    return () => controller.abort()
  }, [])

  const explanation = state.kind === 'ready' ? state.explanation : null
  let content
  if (state.kind === 'loading') {
    content = <p className="ai-note">Die KI formuliert eine Erklärung …</p>
  } else if (!explanation) {
    content = (
      <p className="ai-note">
        Die Erklärung durch die KI konnte nicht geladen werden. {RULES_BELOW}
      </p>
    )
  } else if (explanation.source === 'ai' && explanation.text) {
    content = <p className="ai-text">{explanation.text}</p>
  } else {
    content = (
      <p className="ai-note">
        {FALLBACK_TEXTS[explanation.reason ?? 'error']} {RULES_BELOW}
      </p>
    )
  }

  return (
    <AiPanel
      title="Was die KI dazu sagt"
      model={explanation?.source === 'ai' ? explanation.model : null}
    >
      {/* Bleibt bestehen, damit Screenreader den nachgeladenen Text ansagen. */}
      <div role="status">{content}</div>
    </AiPanel>
  )
}

export default AiExplanation
