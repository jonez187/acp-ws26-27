import { useId, type ReactNode } from 'react'
import { modelName } from '../api/ai'
import { hrefFor } from '../routing'

type Props = {
  title: string
  /** Nur wenn der Text von der KI stammt. */
  model: string | null
  children: ReactNode
}

/** Abgesetztes Feld für alles, was die KI unter "Warum gerade das?" sagt (US-10, US-15). */
function AiPanel({ title, model, children }: Props) {
  const id = useId()
  return (
    <section className="ai-explanation" aria-labelledby={id}>
      <div className="ai-panel-head">
        <h3 id={id}>{title}</h3>
        <span className="beta">Beta</span>
      </div>
      {children}
      <p className="ai-panel-foot">
        {model && <span>KI-generiert mit {modelName(model)}</span>}
        <a href={hrefFor('profil', 'ki')}>Was bekommt die KI?</a>
      </p>
    </section>
  )
}

export default AiPanel
