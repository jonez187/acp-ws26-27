import { useEffect, useState } from 'react'
import { modelName } from '../api/ai'
import { fetchExplanation, type Explanation, type ExplanationReason } from '../api/today'
import { hrefFor } from '../routing'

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
function AiExplanation() {
  const [state, setState] = useState<LoadState>({ kind: 'loading' })

  useEffect(() => {
    const controller = new AbortController()
    fetchExplanation(controller.signal)
      .then((explanation) => setState({ kind: 'ready', explanation }))
      .catch(() => {
        if (!controller.signal.aborted) setState({ kind: 'failed' })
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
    <div className="ai-explanation">
      <p className="ai-label">
        <span>
          {explanation?.source === 'ai' && explanation.model
            ? `KI-generiert mit ${modelName(explanation.model)}`
            : 'Erklärung durch die KI'}
        </span>
        <a href={hrefFor('profil', 'ki')}>Was bekommt die KI?</a>
      </p>
      {/* Bleibt bestehen, damit Screenreader den nachgeladenen Text ansagen. */}
      <div role="status">{content}</div>
    </div>
  )
}

export default AiExplanation
