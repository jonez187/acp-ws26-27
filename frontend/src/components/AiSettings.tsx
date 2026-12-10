import { useEffect, useState } from 'react'
import {
  destination,
  fetchAiSettings,
  modelName,
  saveAiEnabled,
  saveNoteConsent,
  type AiSettings as Settings,
} from '../api/ai'

type State = 'loading' | 'ready' | 'saving' | 'load-error'

const SAVE_ERROR = 'Speichern fehlgeschlagen, versuche es bitte erneut.'

/**
 * Schalter, Einwilligung und Erklärung, was an die KI geht, im Profil (US-10, US-15). Der
 * Link "Was bekommt die KI?" auf der Karte führt hierher (#/profil/ki).
 */
function AiSettings({ onLoaded }: { onLoaded: () => void }) {
  const [settings, setSettings] = useState<Settings>()
  const [state, setState] = useState<State>('loading')
  // Was zuletzt nicht gespeichert werden konnte.
  const [failed, setFailed] = useState<'switch' | 'consent' | null>(null)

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

  async function change(what: 'switch' | 'consent', action: () => Promise<Settings>) {
    if (state === 'saving') return
    setState('saving')
    try {
      setSettings(await action())
      setFailed(null)
    } catch {
      setFailed(what)
    }
    setState('ready')
  }

  return (
    <section className="card ai-settings" aria-labelledby="ai-heading" id="ki">
      {/* tabIndex, damit der Link den Fokus hierher setzen kann. */}
      <h2 id="ai-heading" tabIndex={-1}>
        KI im Coach <span className="beta">Beta</span>
      </h2>
      <p className="ai-intro">
        Die KI-Funktionen sind noch in Arbeit und können danebenliegen. Klappst du bei einer Empfehlung „Warum gerade das?“ auf, erklärt eine KI sie in eigenen
        Worten. Sagst du dem Coach, was heute los ist, wählt sie aus dem, was die Regeln erlauben.
        Mehr als die Regeln zulassen, kann die KI nie empfehlen.
      </p>

      {state === 'loading' && <p role="status">Wird geladen …</p>}
      {state === 'load-error' && (
        <p className="error" role="alert">
          Die Einstellung konnte gerade nicht geladen werden. Lade die Seite gleich noch einmal.
        </p>
      )}

      {settings && (
        <>
          <label className="ai-switch">
            <input
              type="checkbox"
              role="switch"
              checked={settings.enabled}
              aria-describedby="ai-switch-status"
              onChange={(event) => {
                const enabled = event.target.checked
                void change('switch', () => saveAiEnabled(enabled))
              }}
            />
            KI nutzen
          </label>
          <p
            id="ai-switch-status"
            role="status"
            className={failed === 'switch' ? 'error' : 'hint'}
          >
            {failed === 'switch'
              ? SAVE_ERROR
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
                <li>deinen Hinweis an den Coach, wenn du einen sendest</li>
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
                wenn du die Begründung aufklappst oder einen Hinweis sendest. Die Erklärung wird
                pro Empfehlung nur einmal angefragt.
                {settings.host?.endsWith('groq.com') &&
                  ' Laut seinen Bedingungen nutzt Groq die Angaben nicht zum Training.'}
              </p>
            </div>
            <div>
              <h3>Hinweise an den Coach</h3>
              {settings.note_consent ? (
                <>
                  <p>
                    Du hast eingewilligt, dass deine Hinweise an die KI gehen. Gespeichert wird
                    ein Hinweis nur für seinen Tag. Widerrufst du, wird auch der Hinweis von heute
                    gelöscht.
                  </p>
                  <button
                    type="button"
                    className="button secondary small"
                    aria-disabled={state === 'saving'}
                    onClick={() => void change('consent', () => saveNoteConsent(false))}
                  >
                    Einwilligung widerrufen
                  </button>
                </>
              ) : (
                <p>
                  Du hast noch nicht eingewilligt. Gefragt wirst du, bevor dein erster Hinweis
                  rausgeht.
                </p>
              )}
              <p role="status" className="error">
                {failed === 'consent' ? SAVE_ERROR : ''}
              </p>
            </div>
          </div>
        </>
      )}
    </section>
  )
}

export default AiSettings
