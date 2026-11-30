import { useEffect, useRef, useState } from 'react'
import {
  fetchProfile,
  saveProfile,
  type ExperienceLevel,
  type Goal,
  type Profile,
  type RunningDays,
} from '../api/profile'
import ChoiceGroup, { type Choice } from '../components/ChoiceGroup'
import { currentRoute, navigateTo } from '../routing'

const GOALS: Choice<Goal>[] = [
  { value: '10k', label: '10 km' },
  { value: 'half_marathon', label: 'Halbmarathon' },
  { value: 'marathon', label: 'Marathon' },
  { value: 'fitness', label: 'Allgemein fitter werden' },
]

const LEVELS: Choice<ExperienceLevel>[] = [
  {
    value: 'beginner',
    label: 'Einsteiger*in',
    description: 'Laufe seit weniger als einem Jahr regelmäßig',
  },
  {
    value: 'intermediate',
    label: 'Fortgeschritten',
    description: 'Laufe regelmäßig, erste Wettkämpfe absolviert',
  },
  {
    value: 'advanced',
    label: 'Erfahren',
    description: 'Mehrere Jahre strukturiertes Training',
  },
]

const RUNNING_DAYS: Choice<RunningDays>[] = ([2, 3, 4, 5, 6] as const).map((days) => ({
  value: days,
  label: String(days),
}))

const MISSING_MESSAGES: Record<keyof Profile, string> = {
  goal: 'Bitte wähle ein Trainingsziel.',
  experience_level: 'Bitte wähle dein Erfahrungsniveau.',
  running_days: 'Bitte wähle, an wie vielen Tagen du laufen kannst.',
}

// Reihenfolge wie im Formular, damit der Fokus auf das oberste fehlende Feld springt.
const FIELDS = ['goal', 'experience_level', 'running_days'] as const

function ProfilePage() {
  const [loadState, setLoadState] = useState<'loading' | 'ready' | 'error'>('loading')
  const [loadAttempt, setLoadAttempt] = useState(0)
  const [draft, setDraft] = useState<Partial<Profile>>({})
  const [hasSavedProfile, setHasSavedProfile] = useState(false)
  const [showMissing, setShowMissing] = useState(false)
  const [saveState, setSaveState] = useState<'idle' | 'saving' | 'saved' | 'error'>('idle')
  const firstInputs = useRef<Partial<Record<keyof Profile, HTMLInputElement | null>>>({})

  useEffect(() => {
    const controller = new AbortController()
    fetchProfile(controller.signal)
      .then((profile) => {
        setDraft(profile ?? {})
        setHasSavedProfile(profile !== null)
        setLoadState('ready')
      })
      .catch(() => {
        if (!controller.signal.aborted) setLoadState('error')
      })
    return () => controller.abort()
  }, [loadAttempt])

  function update(change: Partial<Profile>) {
    setDraft((current) => ({ ...current, ...change }))
    setSaveState('idle')
  }

  function missingMessage(field: keyof Profile): string | undefined {
    return showMissing && draft[field] === undefined ? MISSING_MESSAGES[field] : undefined
  }

  async function handleSave() {
    const { goal, experience_level, running_days } = draft
    if (goal === undefined || experience_level === undefined || running_days === undefined) {
      setShowMissing(true)
      const firstMissing = FIELDS.find((field) => draft[field] === undefined)
      if (firstMissing) firstInputs.current[firstMissing]?.focus()
      return
    }

    setSaveState('saving')
    try {
      await saveProfile({ goal, experience_level, running_days })
    } catch {
      setSaveState('error')
      return
    }
    setSaveState('saved')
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
        Drei Angaben, damit die Empfehlungen zu dir passen. Du kannst sie jederzeit ändern.
      </p>

      <div className="with-sidebar">
        <section className="card" aria-label="Profilangaben">
          {loadState === 'loading' && <p role="status">Profil wird geladen …</p>}

          {loadState === 'error' && (
            <div role="alert">
              <p className="error">
                Dein Profil konnte nicht geladen werden. Läuft das Backend?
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
                  value={draft.goal}
                  onChange={(goal) => update({ goal })}
                  error={missingMessage('goal')}
                  firstInputRef={(input) => {
                    firstInputs.current.goal = input
                  }}
                />
                <ChoiceGroup
                  name="experience_level"
                  legend="Erfahrungsniveau"
                  variant="cards"
                  choices={LEVELS}
                  value={draft.experience_level}
                  onChange={(experience_level) => update({ experience_level })}
                  error={missingMessage('experience_level')}
                  firstInputRef={(input) => {
                    firstInputs.current.experience_level = input
                  }}
                />
                <ChoiceGroup
                  name="running_days"
                  legend="Lauftage pro Woche"
                  hint="An wie vielen Tagen kannst du realistisch laufen?"
                  variant="squares"
                  choices={RUNNING_DAYS}
                  value={draft.running_days}
                  onChange={(running_days) => update({ running_days })}
                  error={missingMessage('running_days')}
                  firstInputRef={(input) => {
                    firstInputs.current.running_days = input
                  }}
                />
              </fieldset>

              <div className="form-actions">
                <button type="submit" className="button" disabled={saveState === 'saving'}>
                  {hasSavedProfile ? 'Änderungen speichern' : 'Speichern und weiter zum Import'}
                </button>
                <p role="status" className={saveState === 'error' ? 'error' : 'ok'}>
                  {saveState === 'saved' && 'Gespeichert.'}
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
          <p>Bestimmt z. B., ob ein wöchentlicher langer Lauf vorgeschlagen wird.</p>
          <h3>Niveau</h3>
          <p>Einsteiger*innen bekommen keine intensiven Einheiten vorgeschlagen.</p>
          <h3>Lauftage</h3>
          <p>Hilft einzuschätzen, ob du im Plan liegst oder Einheiten ausgefallen sind.</p>
        </aside>
      </div>
    </>
  )
}

export default ProfilePage
