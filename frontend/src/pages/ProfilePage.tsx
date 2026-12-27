import { useEffect, useRef, useState } from 'react'
import { fetchAiSettings, type AiSettings as AiStatus } from '../api/ai'
import { fetchActivities } from '../api/activities'
import { fetchGarmin, type GarminStatus } from '../api/garmin'
import { fetchProfile, saveProfile, type Goal, type Profile, type ProfileView } from '../api/profile'
import AiSettings from '../components/AiSettings'
import ChoiceGroup, { type Choice } from '../components/ChoiceGroup'
import DataSettings from '../components/DataSettings'
import GarminSettings from '../components/GarminSettings'
import HeartRateSettings from '../components/HeartRateSettings'
import Notice from '../components/Notice'
import Skeleton from '../components/Skeleton'
import { formatLongDate } from '../format'
import { useDirection } from '../motion'
import { isMapAllowed } from '../map'
import { currentRoute, hrefFor, navigateTo, useSection } from '../routing'
import { groupSessions } from '../weeks'
import { zoneColor, zoneRanges } from '../zones'

/** Was das Ziel ändert, siehe GOALS_WITH_LONG_RUN und OFFER_GOALS in app/coach/rules.py. */
const GOALS: Choice<Goal>[] = [
  { value: '10k', label: '10 km', description: 'Der Coach bietet jede Woche Intervalle an.' },
  {
    value: 'half_marathon',
    label: 'Halbmarathon',
    description: 'Ein langer Lauf pro Woche, dazu Intervalle.',
  },
  { value: 'marathon', label: 'Marathon', description: 'Ein langer Lauf pro Woche, dazu Intervalle.' },
  {
    value: 'fitness',
    label: 'Allgemein fitter werden',
    description: 'Vor allem locker, Intervalle alle zwei Wochen.',
  },
]

const ZONE_SOURCES = {
  estimate: 'geschätzt',
  custom: 'selbst eingetragen',
  garmin: 'von Garmin',
} as const

/**
 * Überblick und Bereiche des Profils, jeder mit eigener Adresse, z. B. #/profil/puls. Die
 * Kacheln im Überblick führen hin, "Profil" oben links zurück.
 */
const SECTIONS = [
  { section: undefined, label: 'Profil' },
  { section: 'puls', label: 'Puls & Zonen' },
  { section: 'ki', label: 'KI im Coach' },
  { section: 'garmin', label: 'Garmin Connect' },
  { section: 'daten', label: 'Deine Daten' },
] as const

type Section = (typeof SECTIONS)[number]['section']

function toSection(value: string | undefined): Section {
  return SECTIONS.find((item) => item.section === value)?.section
}

function ProfilePage() {
  const section = toSection(useSection())
  const position = SECTIONS.findIndex((item) => item.section === section)
  const direction = useDirection(position, section ?? 'ueberblick')
  const backLink = useRef<HTMLAnchorElement>(null)
  const previous = useRef<Section | 'start'>('start')
  const [loadState, setLoadState] = useState<'loading' | 'ready' | 'error'>('loading')
  const [loadAttempt, setLoadAttempt] = useState(0)
  const [profile, setProfile] = useState<ProfileView | null>(null)

  useEffect(() => {
    const controller = new AbortController()
    fetchProfile(controller.signal)
      .then((loaded) => {
        setProfile(loaded)
        setLoadState('ready')
      })
      .catch(() => {
        if (!controller.signal.aborted) setLoadState('error')
      })
    return () => controller.abort()
  }, [loadAttempt])

  // Beim Wechsel oben beginnen. Der Fokus geht auf "Profil" oder zurück auf die Kachel,
  // über die man in den Bereich gekommen ist, damit er nicht verloren geht.
  useEffect(() => {
    const from = previous.current
    previous.current = section
    if (from === 'start' || from === section) return
    window.scrollTo(0, 0)
    if (section !== undefined) backLink.current?.focus()
    else document.querySelector<HTMLElement>(`[data-section="${from}"]`)?.focus()
  }, [section])

  /** Speichert das ganze Profil mit den Änderungen eines Bereichs. */
  async function save(changes: Partial<Profile>): Promise<ProfileView> {
    const base: Profile = {
      goal: profile?.goal ?? '10k',
      max_hr: profile?.max_hr ?? null,
      birth_year: profile?.birth_year ?? null,
      hr_zones: profile?.hr_zones ?? null,
      hr_zones_source: profile?.hr_zones_source ?? null,
    }
    const saved = await saveProfile({ ...base, ...changes })
    setProfile(saved)
    return saved
  }

  function retryLoading() {
    setLoadState('loading')
    setLoadAttempt((attempt) => attempt + 1)
  }

  return (
    <>
      {section === undefined ? (
        <>
          <h1>Dein Profil</h1>
          <p className="subtitle">
            Dein Ziel genügt. Wann, wie oft und wie hart du trainierst, erkennt der Coach an
            deinen Läufen.
          </p>
        </>
      ) : (
        <>
          <a ref={backLink} className="back-link" href={hrefFor('profil')}>
            <svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true">
              <path d="M10 3 5 8l5 5" />
            </svg>
            Profil
          </a>
          {/* Die Karte darunter zeigt den Namen schon als Überschrift. */}
          <h1 className="visually-hidden">{SECTIONS[position].label}</h1>
        </>
      )}

      {/* Jeder Bereich gleitet aus der Richtung herein, in die gewechselt wurde. */}
      <div key={section ?? 'ueberblick'} className={`profile-section page-enter ${direction}`}>
        {(section === undefined || section === 'puls') && (
          <>
            {loadState === 'loading' && (
              <section className="card" aria-label="Profil">
                <Skeleton variant="profile" label="Profil wird geladen …" />
              </section>
            )}
            {loadState === 'error' && (
              <section className="card" role="alert">
                <p className="error">
                  Dein Profil konnte gerade nicht geladen werden. Versuch es gleich noch einmal.
                </p>
                <button type="button" className="button secondary" onClick={retryLoading}>
                  Erneut versuchen
                </button>
              </section>
            )}
            {loadState === 'ready' && section === undefined && (
              <Overview profile={profile} onSave={save} />
            )}
            {loadState === 'ready' && section === 'puls' && (
              <div className="with-sidebar">
                <HeartRateSettings
                  profile={profile}
                  onSaved={setProfile}
                  onSave={async (changes) => {
                    await save(changes)
                  }}
                />
                <aside className="card muted" aria-labelledby="zones-why-heading">
                  <h2 id="zones-why-heading">Wofür die Zonen sind</h2>
                  <h3>Maximaler Puls</h3>
                  <p>
                    Damit erkennt der Coach harte Läufe genauer. Kennst du ihn nicht, reicht dein
                    Geburtsjahr für eine Schätzung. Die liegt oft 10 Schläge daneben.
                  </p>
                  <h3>Zonen</h3>
                  <p>
                    Bei jedem Lauf siehst du, wie lange du in welcher Zone warst, und unter
                    Fortschritt die Verteilung pro Woche. Der Coach erkennt daran harte Läufe:
                    Dafür zählt die Zeit ab der Mitte von Zone 4.
                  </p>
                </aside>
              </div>
            )}
          </>
        )}

        {section === 'ki' && <AiSettings />}

        {section === 'garmin' && <GarminSettings />}

        {section === 'daten' && <DataSettings />}
      </div>
    </>
  )
}

function Overview({
  profile,
  onSave,
}: {
  profile: ProfileView | null
  onSave: (changes: Partial<Profile>) => Promise<ProfileView>
}) {
  const [goal, setGoal] = useState<Goal | undefined>(profile?.goal)
  const [showError, setShowError] = useState(false)
  const [saveState, setSaveState] = useState<'idle' | 'saving' | 'saved' | 'error'>('idle')
  // Jedes Speichern zeigt die Bestätigung neu.
  const [saveCount, setSaveCount] = useState(0)
  const [ai, setAi] = useState<AiStatus>()
  const [garmin, setGarmin] = useState<GarminStatus>()
  const [runCount, setRunCount] = useState<number>()
  const goalInput = useRef<HTMLInputElement>(null)
  const isFirst = profile === null

  useEffect(() => {
    const controller = new AbortController()
    fetchAiSettings(controller.signal).then(setAi, () => {})
    fetchGarmin(controller.signal).then(setGarmin, () => {})
    fetchActivities(controller.signal).then(
      (runs) => setRunCount(groupSessions(runs, (run) => run).length),
      () => {},
    )
    return () => controller.abort()
  }, [])

  async function saveGoal(value: Goal) {
    setSaveState('saving')
    try {
      await onSave({ goal: value })
    } catch {
      setSaveState('error')
      return
    }
    setSaveState('saved')
    setSaveCount((count) => count + 1)
  }

  async function saveFirst() {
    if (goal === undefined) {
      setShowError(true)
      goalInput.current?.focus()
      return
    }
    await saveGoal(goal)
    // Wer während des Speicherns die Seite gewechselt hat, wird nicht umgeleitet.
    if (currentRoute() === 'profil') navigateTo('import')
  }

  return (
    <>
      <section className="card goal-card" aria-label="Trainingsziel">
        <form
          noValidate
          onSubmit={(event) => {
            event.preventDefault()
            void saveFirst()
          }}
        >
          {/* Während des Speicherns gesperrt, damit Anzeige und Gespeichertes übereinstimmen. */}
          <fieldset className="plain" disabled={saveState === 'saving'}>
            <ChoiceGroup
              name="goal"
              legend="Dein Ziel"
              variant="cards"
              choices={GOALS}
              value={goal}
              onChange={(value) => {
                setGoal(value)
                setSaveState('idle')
                // Ein vorhandenes Profil speichert die Wahl sofort.
                if (!isFirst) void saveGoal(value)
              }}
              error={showError && goal === undefined ? 'Bitte wähle ein Trainingsziel.' : undefined}
              firstInputRef={goalInput}
            />
          </fieldset>
          <div className="form-actions">
            {isFirst && (
              <button type="submit" className="button" disabled={saveState === 'saving'}>
                Speichern und weiter zum Import
              </button>
            )}
            <p role="status" className={saveState === 'error' ? 'error' : undefined}>
              {saveState === 'saved' && <Notice key={saveCount}>Ziel gespeichert</Notice>}
              {saveState === 'error' &&
                'Speichern fehlgeschlagen. Deine Auswahl ist noch da, versuche es bitte erneut.'}
            </p>
          </div>
        </form>
      </section>

      <ul className="profile-tiles">
        <li>
          <a className="profile-tile" href={hrefFor('profil', 'puls')} data-section="puls">
            <span className="tile-title">Puls & Zonen</span>
            {profile?.zones ? (
              <>
                <span className="tile-value">
                  {profile.zones.max_hr}
                  <span className="tile-unit"> max. Puls</span>
                </span>
                <ZoneBand upper={profile.zones.upper} maxHr={profile.zones.max_hr} />
                <span className="tile-note">5 Zonen, {ZONE_SOURCES[profile.zones.source]}</span>
              </>
            ) : (
              <>
                <span className="tile-value">–</span>
                <span className="tile-note">Noch keine Zonen. Trag deinen maximalen Puls ein.</span>
              </>
            )}
          </a>
        </li>
        <li>
          <a className="profile-tile" href={hrefFor('profil', 'ki')} data-section="ki">
            <span className="tile-title">KI im Coach</span>
            <span className="tile-value">
              <StatusDot on={!!ai?.enabled && ai.available} />
              {!ai ? '…' : !ai.available ? 'Nicht eingerichtet' : ai.enabled ? 'An' : 'Aus'}
            </span>
            <span className="tile-note">
              {ai?.enabled && ai.available
                ? 'Erklärt Empfehlungen und liest Hinweise an den Coach.'
                : 'Empfehlungen gibt es auch ohne KI, nur ohne eigene Worte.'}
            </span>
          </a>
        </li>
        <li>
          <a className="profile-tile" href={hrefFor('profil', 'garmin')} data-section="garmin">
            <span className="tile-title">Garmin Connect</span>
            <span className="tile-value">
              <StatusDot on={!!garmin?.connected} />
              {!garmin ? '…' : garmin.connected ? 'Verbunden' : 'Nicht verbunden'}
            </span>
            <span className="tile-note">
              {garmin?.connected
                ? garmin.last_fetch_at
                  ? `Zuletzt abgerufen am ${formatLongDate(garmin.last_fetch_at)}.`
                  : 'Noch nicht abgerufen.'
                : 'Holt deine Läufe direkt von der Uhr, ohne Dateien.'}
            </span>
          </a>
        </li>
        <li>
          <a className="profile-tile" href={hrefFor('profil', 'daten')} data-section="daten">
            <span className="tile-title">Deine Daten</span>
            <span className="tile-value">
              {runCount ?? '…'}
              <span className="tile-unit"> {runCount === 1 ? 'Lauf' : 'Läufe'}</span>
            </span>
            <span className="tile-note">
              Karte in den Läufen {isMapAllowed() ? 'an' : 'aus'}. Hier kannst du auch alles
              löschen.
            </span>
          </a>
        </li>
      </ul>
    </>
  )
}

function StatusDot({ on }: { on: boolean }) {
  return <span className={`status-dot${on ? ' on' : ''}`} aria-hidden="true" />
}

/** Die Zonen als schmales Band, jede so breit wie ihr Bereich. */
function ZoneBand({ upper, maxHr }: { upper: number[]; maxHr: number }) {
  const ranges = zoneRanges(upper, maxHr)
  const start = Math.round(maxHr * 0.5)
  return (
    <span className="tile-zones" aria-hidden="true">
      {ranges.map((range, index) => (
        <span
          key={index}
          style={{
            flexGrow: Math.max(range.high - Math.max(range.low, start), 1),
            background: zoneColor(index),
          }}
        />
      ))}
    </span>
  )
}

export default ProfilePage
