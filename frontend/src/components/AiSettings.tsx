import { useEffect, useState } from 'react'
import { fetchAiSettings, modelName, saveAiEnabled, type AiSettings as Settings } from '../api/ai'

/** "api.groq.com" → "an Groq in den USA" */
function destination(host: string | null): string {
  if (!host) return 'an einen KI-Dienst'
  if (host.endsWith('groq.com')) return 'an Groq in den USA'
  if (/^(localhost|127\.0\.0\.1)(:|$)/.test(host)) return 'an ein Modell auf diesem Rechner'
  return `an ${host}`
}

/**
 * Schalter und Erklärung, was an die KI geht, im Profil (US-10). Der Link "Was bekommt die
 * KI?" auf der Karte führt hierher (#/profil/ki).
 */
function AiSettings({ onLoaded }: { onLoaded: () => void }) {
  const [settings, setSettings] = useState<Settings>()
  const [state, setState] = useState<'loading' | 'ready' | 'saving' | 'error' | 'load-error'>(
    'loading',
  )

  useEffect(() => {
    const controller = new AbortController()
    fetchAiSettings(controller.signal)
      .then((loaded) => {
        setSettings(loaded)
        setState('ready')
      })
      .catch(() => {
        if (!controller.signal.aborted) setState('load-error')
      })
    return () => controller.abort()
  }, [])

  // Erst jetzt hat der Bereich seine volle Höhe, siehe ProfilePage.
  useEffect(() => {
    if (state !== 'loading') onLoaded()
  }, [state, onLoaded])

  async function save(enabled: boolean) {
    if (state === 'saving') return
    setState('saving')
    try {
      setSettings(await saveAiEnabled(enabled))
      setState('ready')
    } catch {
      setState('error')
    }
  }

  return (
    <section className="card ai-settings" aria-labelledby="ai-heading" id="ki">
      {/* tabIndex, damit der Link den Fokus hierher setzen kann. */}
      <h2 id="ai-heading" tabIndex={-1}>
        Erklärung durch die KI
      </h2>
      <p className="ai-intro">
        Klappst du bei einer Empfehlung „Warum gerade das?“ auf, erklärt eine KI sie in eigenen
        Worten. Was du laufen sollst, entscheiden immer die Regeln, nicht die KI.
      </p>

      {state === 'loading' && <p role="status">Wird geladen …</p>}
      {state === 'load-error' && (
        <p className="error" role="alert">
          Die Einstellung konnte nicht geladen werden. Läuft das Backend?
        </p>
      )}

      {settings && (
        <>
          <label className="ai-switch">
            <input
              type="checkbox"
              checked={settings.enabled}
              aria-describedby="ai-switch-status"
              onChange={(event) => void save(event.target.checked)}
            />
            Empfehlungen von der KI erklären lassen
          </label>
          <p id="ai-switch-status" role="status" className={state === 'error' ? 'error' : 'hint'}>
            {state === 'error'
              ? 'Speichern fehlgeschlagen, versuche es bitte erneut.'
              : !settings.available
                ? 'Auf diesem Rechner ist keine KI eingerichtet. Bis dahin geht nichts an sie.'
                : settings.enabled
                  ? ''
                  : 'Ausgeschaltet. Es geht nichts an die KI.'}
          </p>

          <div className="ai-facts">
            <div>
              <h3>Was die KI bekommt</h3>
              <ul>
                <li>Tag, Ziel und die empfohlene Einheit</li>
                <li>die Begründung der Regeln, z. B. deine üblichen Lauftage</li>
                <li>Zahl und Dauer deiner Läufe in dieser Woche</li>
              </ul>
              <p>
                Keine Dateien, Namen, Orte oder Messpunkte. Wenn du dich nicht gut fühlst, geht
                nichts an die KI.
              </p>
            </div>
            <div>
              <h3>Wohin es geht</h3>
              <p>
                Die Angaben gehen {destination(settings.host)}
                {settings.model && `, Modell ${modelName(settings.model)}`}. Das passiert erst,
                wenn du die Begründung aufklappst, und pro Empfehlung nur einmal.
                {settings.host?.endsWith('groq.com') &&
                  ' Laut seinen Bedingungen nutzt Groq die Angaben nicht zum Training.'}
              </p>
            </div>
          </div>
        </>
      )}
    </section>
  )
}

export default AiSettings
