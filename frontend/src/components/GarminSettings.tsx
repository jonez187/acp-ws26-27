import { useEffect, useId, useRef, useState } from 'react'
import {
  connectGarmin,
  daysUntilExpiry,
  disconnectGarmin,
  fetchGarmin,
  GarminKeyError,
  KEY_VALID_DAYS,
  NOT_CONNECTED,
  type GarminProblem,
  type GarminStatus,
  type KeyValidDays,
} from '../api/garmin'
import { formatLongDate } from '../format'
import ChoiceGroup from './ChoiceGroup'
import ConfirmDelete from './ConfirmDelete'
import Notice from './Notice'
import SmoothHeight from './SmoothHeight'

const PROBLEMS: Record<GarminProblem, string> = {
  invalid:
    'Das sieht nicht wie ein Schlüssel aus. Kopiere ihn bitte vollständig und ohne Leerzeichen.',
  rejected:
    'Garmin kennt diesen Schlüssel nicht. Prüfe, ob er vollständig kopiert ist und noch gilt.',
  unavailable: 'Garmin ist gerade nicht erreichbar. Versuch es gleich noch einmal.',
  failed: 'Das hat nicht geklappt. Versuch es gleich noch einmal.',
}

const VALIDITY = KEY_VALID_DAYS.map((days) => ({
  value: days,
  label: days === 365 ? '1 Jahr' : `${days} Tage`,
}))

/** Wann der Schlüssel abläuft, mit Warnung kurz davor. */
function Expiry({ status }: { status: GarminStatus }) {
  const days = daysUntilExpiry(status)
  if (days === null || !status.key_expires_at) return null
  const date = formatLongDate(status.key_expires_at)
  if (days < 0) {
    return (
      <p className="garmin-expiry expired" role="alert">
        Dein Schlüssel ist am {date} abgelaufen. Erstelle bei Garmin einen neuen und trag ihn hier
        ein.
      </p>
    )
  }
  if (days < 7) {
    return (
      <p className="garmin-expiry soon">
        Dein Schlüssel läuft {days === 0 ? 'heute' : days === 1 ? 'morgen' : `in ${days} Tagen`} ab
        ({date}). Erstelle bei Garmin rechtzeitig einen neuen.
      </p>
    )
  }
  return <p className="hint">Schlüssel gültig bis {date}.</p>
}

/**
 * Verbindung zu Garmin Connect im Profil (US-20). Der Schlüssel wird einmal eingetragen,
 * bei Garmin geprüft und danach nie wieder angezeigt.
 */
function GarminSettings() {
  const [status, setStatus] = useState<GarminStatus>()
  const [loadFailed, setLoadFailed] = useState(false)
  const [draft, setDraft] = useState('')
  const [validDays, setValidDays] = useState<KeyValidDays>(90)
  // Das Eingabefeld ist erst offen, wenn man verbinden oder den Schlüssel erneuern will.
  const [editing, setEditing] = useState(false)
  // Knopf, der das Feld öffnet. Nach Abbrechen oder Trennen geht der Fokus dorthin.
  const opener = useRef<HTMLButtonElement>(null)
  const focusOpener = useRef(false)
  const [checking, setChecking] = useState(false)
  const [problem, setProblem] = useState<GarminProblem | null>(null)
  // Nur direkt nach dem Verbinden: Bestätigung mit Fokus.
  const [justConnected, setJustConnected] = useState(false)
  const connectedNote = useRef<HTMLSpanElement>(null)
  const keyField = useRef<HTMLInputElement>(null)
  const focusField = useRef(false)
  const id = useId()

  useEffect(() => {
    const controller = new AbortController()
    fetchGarmin(controller.signal)
      .then(setStatus)
      .catch(() => {
        if (!controller.signal.aborted) setLoadFailed(true)
      })
    return () => controller.abort()
  }, [])

  useEffect(() => {
    if (justConnected) connectedNote.current?.focus()
  }, [justConnected])

  useEffect(() => {
    if (focusField.current && editing) keyField.current?.focus()
    if (focusOpener.current && !editing) opener.current?.focus()
    focusField.current = false
    focusOpener.current = false
  })

  async function connect() {
    if (checking) return
    const key = draft.trim()
    if (!key) {
      keyField.current?.focus()
      return
    }
    setChecking(true)
    setProblem(null)
    try {
      setStatus(await connectGarmin(key, validDays))
      setDraft('')
      setEditing(false)
      setJustConnected(true)
    } catch (error) {
      setProblem(error instanceof GarminKeyError ? error.problem : 'failed')
    }
    setChecking(false)
  }

  if (loadFailed) {
    return (
      <section className="card garmin-settings" aria-labelledby={`${id}-heading`}>
        <h2 id={`${id}-heading`}>Garmin Connect</h2>
        <p className="error" role="alert">
          Die Verbindung zu Garmin konnte gerade nicht geladen werden. Lade die Seite gleich noch
          einmal.
        </p>
      </section>
    )
  }
  if (!status) return null

  return (
    <section className="card garmin-settings" aria-labelledby={`${id}-heading`}>
      <h2 id={`${id}-heading`}>Garmin Connect</h2>
      <p>
        Mit deinem persönlichen Garmin-Schlüssel holt die App deine Läufe direkt aus Garmin
        Connect, mit einem Klick statt über exportierte Dateien. Abgerufen werden nur Läufe, keine
        Gesundheitsdaten wie Schlaf oder Ruhepuls. Der Schlüssel wird verschlüsselt auf diesem
        Rechner gespeichert und danach nie wieder angezeigt.
      </p>
      <SmoothHeight>
        {editing ? null : !status.connected ? (
          <div key="closed" className="garmin-closed reveal">
            <button
              ref={opener}
              type="button"
              className="button secondary"
              onClick={() => {
                setEditing(true)
                setProblem(null)
                focusField.current = true
              }}
            >
              Garmin verbinden
            </button>
          </div>
        ) : (
          <div key="connected" className="garmin-connected reveal">
            <p className="garmin-state" role="status">
              <Notice noticeRef={justConnected ? connectedNote : undefined}>Verbunden</Notice>
              {status.connected_at && (
                <span className="hint">seit {formatLongDate(status.connected_at)}</span>
              )}
            </p>
            <p className="hint">
              {status.last_fetch_at
                ? `Zuletzt abgerufen am ${formatLongDate(status.last_fetch_at)}.`
                : 'Noch keine Läufe abgerufen.'}
            </p>
            <Expiry status={status} />
            <div className="garmin-actions">
              <button
                ref={opener}
                type="button"
                className="button secondary"
                onClick={() => {
                  setEditing(true)
                  setProblem(null)
                  setJustConnected(false)
                  focusField.current = true
                }}
              >
                Neuen Schlüssel eintragen
              </button>
              <ConfirmDelete
                label="Garmin trennen"
                question="Garmin wirklich trennen?"
                confirmLabel="Trennen"
                busyLabel="Wird getrennt …"
                icon={null}
                onConfirm={async () => {
                  await disconnectGarmin()
                  focusOpener.current = true
                  setJustConnected(false)
                  setStatus(NOT_CONNECTED)
                }}
              >
                <p>
                  Der Schlüssel wird gelöscht, deine Läufe bleiben. Zum erneuten Verbinden brauchst
                  du einen Schlüssel. Garmin zeigt ihn nur einmal an, notfalls erstellst du dort
                  einen neuen.
                </p>
              </ConfirmDelete>
            </div>
          </div>
        )}
        {editing && (
          <form
            key="form"
            className="garmin-form reveal"
            onSubmit={(event) => {
              event.preventDefault()
              void connect()
            }}
          >
            <div className="text-field">
              <label htmlFor={`${id}-key`}>Persönlicher API-Schlüssel</label>
              <div className="garmin-key-row">
                <input
                  ref={keyField}
                  id={`${id}-key`}
                  type="password"
                  autoComplete="off"
                  spellCheck={false}
                  value={draft}
                  aria-describedby={problem ? `${id}-problem` : undefined}
                  aria-invalid={problem === 'invalid' || problem === 'rejected'}
                  onChange={(event) => setDraft(event.target.value)}
                />
                <button type="submit" className="button" aria-disabled={checking}>
                  {checking ? 'Wird geprüft …' : status.connected ? 'Speichern' : 'Verbinden'}
                </button>
                <button
                  type="button"
                  className="button secondary"
                  onClick={() => {
                    setEditing(false)
                    setDraft('')
                    setProblem(null)
                    focusOpener.current = true
                  }}
                >
                  Abbrechen
                </button>
              </div>
              <p id={`${id}-problem`} className="error" role="alert">
                {problem && PROBLEMS[problem]}
              </p>
            </div>
            <ChoiceGroup
              name={`${id}-days`}
              legend="Laufzeit des Schlüssels"
              hint="Wähle dieselbe wie bei Garmin. Die App erinnert dich, bevor er abläuft."
              variant="pills"
              choices={VALIDITY}
              value={validDays}
              onChange={setValidDays}
            />
            <details className="more-settings garmin-help">
              <summary>So bekommst du den Schlüssel</summary>
              <ol>
                <li>
                  Melde dich im Browser bei{' '}
                  <a href="https://connect.garmin.com" target="_blank" rel="noreferrer">
                    Garmin Connect
                  </a>{' '}
                  an.
                </li>
                <li>Öffne in den Einstellungen „Personal API Key“ und erstelle einen Schlüssel.</li>
                <li>
                  Wähle eine Laufzeit, z. B. 90 Tage, und wähle hier dieselbe. Danach trägst du
                  einen neuen Schlüssel ein.
                </li>
                <li>
                  Kopiere den Schlüssel sofort. Garmin zeigt ihn nur einmal an. Bewahre ihn wie ein
                  Passwort auf.
                </li>
              </ol>
            </details>
          </form>
        )}
      </SmoothHeight>
    </section>
  )
}

export default GarminSettings
