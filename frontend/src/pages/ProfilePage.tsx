import { useEffect, useRef, useState } from 'react'
import { flushSync } from 'react-dom'
import { deleteEverything } from '../api/data'
import { fetchProfile, saveProfile, type Goal } from '../api/profile'
import AiSettings from '../components/AiSettings'
import ChoiceGroup, { type Choice } from '../components/ChoiceGroup'
import ConfirmDelete from '../components/ConfirmDelete'
import GarminSettings from '../components/GarminSettings'
import { currentRoute, currentSection, navigateTo } from '../routing'
import Skeleton from '../components/Skeleton'
import Notice from '../components/Notice'

const GOALS: Choice<Goal>[] = [
  { value: '10k', label: '10 km' },
  { value: 'half_marathon', label: 'Halbmarathon' },
  { value: 'marathon', label: 'Marathon' },
  { value: 'fitness', label: 'Allgemein fitter werden' },
]

const MIN_MAX_HR = 120
const MAX_MAX_HR = 230

/** Leer bedeutet "keine Angabe" (null), undefined ist eine ungültige Eingabe. */
function parseMaxHr(text: string): number | null | undefined {
  if (text.trim() === '') return null
  const value = /^\d{1,3}$/.test(text.trim()) ? Number(text) : NaN
  return value >= MIN_MAX_HR && value <= MAX_MAX_HR ? value : undefined
}

function ProfilePage() {
  const [loadState, setLoadState] = useState<'loading' | 'ready' | 'error'>('loading')
  const [loadAttempt, setLoadAttempt] = useState(0)
  const [goal, setGoal] = useState<Goal>()
  const [maxHrText, setMaxHrText] = useState('')
  const [showMore, setShowMore] = useState(false)
  const [hasSavedProfile, setHasSavedProfile] = useState(false)
  const [showErrors, setShowErrors] = useState(false)
  const [saveState, setSaveState] = useState<'idle' | 'saving' | 'saved' | 'error'>('idle')
  // Jedes Speichern zeigt die Bestätigung neu.
  const [saveCount, setSaveCount] = useState(0)
  const [isAiLoaded, setIsAiLoaded] = useState(false)
  const goalInput = useRef<HTMLInputElement>(null)
  const maxHrInput = useRef<HTMLInputElement>(null)

  useEffect(() => {
    const controller = new AbortController()
    fetchProfile(controller.signal)
      .then((profile) => {
        setGoal(profile?.goal)
        setMaxHrText(profile?.max_hr?.toString() ?? '')
        // Eine vorhandene Angabe soll nicht versteckt sein.
        setShowMore(profile?.max_hr != null)
        setHasSavedProfile(profile !== null)
        setLoadState('ready')
      })
      .catch(() => {
        if (!controller.signal.aborted) setLoadState('error')
      })
    return () => controller.abort()
  }, [loadAttempt])

  // "Was bekommt die KI?" führt zu #/profil/ki. Erst wenn Formular und KI-Bereich geladen
  // sind, steht fest, wo der Bereich liegt und wie weit die Seite scrollen kann.
  useEffect(() => {
    if (loadState === 'loading' || !isAiLoaded || currentSection() !== 'ki') return
    const heading = document.getElementById('ai-heading')
    heading?.scrollIntoView({ block: 'start' })
    heading?.focus({ preventScroll: true })
  }, [loadState, isAiLoaded])

  const maxHr = parseMaxHr(maxHrText)
  const maxHrInvalid = showErrors && maxHr === undefined

  async function handleSave() {
    if (goal === undefined || maxHr === undefined) {
      // Sofort anzeigen, erst nach dem Aufklappen lässt sich das Feld fokussieren.
      flushSync(() => {
        setShowErrors(true)
        if (maxHr === undefined) setShowMore(true)
      })
      if (goal === undefined) goalInput.current?.focus()
      else maxHrInput.current?.focus()
      return
    }

    setSaveState('saving')
    try {
      await saveProfile({ goal, max_hr: maxHr })
    } catch {
      setSaveState('error')
      return
    }
    setSaveState('saved')
    setSaveCount((count) => count + 1)
    setHasSavedProfile(true)
    // Beim ersten Anlegen geht es direkt weiter, beim Ändern bleibt man hier.
    // Wer während des Speicherns die Seite gewechselt hat, wird nicht umgeleitet.
    if (!hasSavedProfile && currentRoute() === 'profil') navigateTo('import')
  }

  function retryLoading() {
    setLoadState('loading')
    setLoadAttempt((attempt) => attempt + 1)
  }

  return (
    <>
      <h1>Dein Profil</h1>
      <p className="subtitle">
        Dein Ziel genügt. Wann, wie oft und wie hart du trainierst, erkennt der Coach an deinen
        Läufen.
      </p>

      <div className="with-sidebar">
        <section className="card" aria-label="Profilangaben">
          {loadState === 'loading' && <Skeleton variant="profile" label="Profil wird geladen …" />}

          {loadState === 'error' && (
            <div role="alert">
              <p className="error">
                Dein Profil konnte gerade nicht geladen werden. Versuch es gleich noch einmal.
              </p>
              <button type="button" className="button secondary" onClick={retryLoading}>
                Erneut versuchen
              </button>
            </div>
          )}

          {loadState === 'ready' && (
            <form
              noValidate
              onSubmit={(event) => {
                event.preventDefault()
                void handleSave()
              }}
            >
              {/* Während des Speicherns gesperrt, damit Anzeige und Gespeichertes übereinstimmen. */}
              <fieldset className="plain" disabled={saveState === 'saving'}>
                <ChoiceGroup
                  name="goal"
                  legend="Trainingsziel"
                  variant="pills"
                  choices={GOALS}
                  value={goal}
                  onChange={(value) => {
                    setGoal(value)
                    setSaveState('idle')
                  }}
                  error={
                    showErrors && goal === undefined ? 'Bitte wähle ein Trainingsziel.' : undefined
                  }
                  firstInputRef={goalInput}
                />
                <details
                  className="more-settings"
                  open={showMore}
                  onToggle={(event) => setShowMore(event.currentTarget.open)}
                >
                  <summary>Genauer einstellen (freiwillig)</summary>
                  <div className="text-field">
                    <label htmlFor="max_hr">Maximale Herzfrequenz</label>
                    <p className="hint" id="max_hr-hint">
                      Wenn du sie nicht kennst, lass das Feld leer.
                    </p>
                    <div className="text-field-input">
                      <input
                        ref={maxHrInput}
                        id="max_hr"
                        type="text"
                        inputMode="numeric"
                        autoComplete="off"
                        maxLength={3}
                        value={maxHrText}
                        aria-describedby={`max_hr-hint${maxHrInvalid ? ' max_hr-error' : ''}`}
                        aria-invalid={maxHrInvalid}
                        onChange={(event) => {
                          setMaxHrText(event.target.value)
                          setSaveState('idle')
                        }}
                      />
                      <span>Schläge pro Minute</span>
                    </div>
                    {maxHrInvalid && (
                      <p className="error" id="max_hr-error">
                        Bitte gib eine Zahl von {MIN_MAX_HR} bis {MAX_MAX_HR} ein oder lass das
                        Feld leer.
                      </p>
                    )}
                  </div>
                </details>
              </fieldset>

              <div className="form-actions">
                <button type="submit" className="button" disabled={saveState === 'saving'}>
                  {hasSavedProfile ? 'Änderungen speichern' : 'Speichern und weiter zum Import'}
                </button>
                <p role="status" className={saveState === 'error' ? 'error' : undefined}>
                  {saveState === 'saved' && <Notice key={saveCount}>Gespeichert</Notice>}
                  {saveState === 'error' &&
                    'Speichern fehlgeschlagen. Deine Auswahl ist noch da, versuche es bitte erneut.'}
                </p>
              </div>
            </form>
          )}
        </section>

        <aside className="card muted" aria-labelledby="why-heading">
          <h2 id="why-heading">Wofür wir das brauchen</h2>
          <h3>Ziel</h3>
          <p>
            Für einen Halbmarathon oder Marathon ergänzt der Coach einen langen Lauf pro Woche, wenn
            du noch keinen machst.
          </p>
          <h3>Maximale Herzfrequenz</h3>
          <p>
            Damit erkennt der Coach harte Läufe genauer. Ohne Angabe nimmt er den höchsten Wert aus
            deinen Läufen.
          </p>
        </aside>
      </div>

      <AiSettings onLoaded={() => setIsAiLoaded(true)} />

      <GarminSettings />

      <section className="card your-data" aria-labelledby="data-heading">
        <h2 id="data-heading">Deine Daten</h2>
        <p>
          Hier löschst du alles, was die App über dich gespeichert hat: dein Profil, deine Läufe
          mit Strecken und Messpunkten, deine Anpassungen und Hinweise an den Coach, dein
          Feedback, deine Einstellungen zur KI und die Verbindung zu Garmin. Danach startest du
          wie beim ersten Öffnen.
        </p>
        <ConfirmDelete
          label="Alle Daten löschen"
          question="Wirklich alle Daten löschen?"
          confirmLabel="Alles endgültig löschen"
          onConfirm={async () => {
            await deleteEverything()
            navigateTo('heute')
          }}
        >
          <p>
            Das lässt sich nicht rückgängig machen. Deine Lauf-Dateien kannst du danach wieder
            importieren.
          </p>
        </ConfirmDelete>
      </section>
    </>
  )
}

export default ProfilePage
