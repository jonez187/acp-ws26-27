import { useEffect, useId, useRef, useState } from 'react'
import { fetchGarmin, GARMIN_CHANGED, GarminZonesError, takeGarminZones } from '../api/garmin'
import type { GarminZonesProblem } from '../api/garmin'
import { estimateZones, maxHrByAge, type Profile, type ProfileView } from '../api/profile'
import { formatLongDate } from '../format'
import { hrefFor } from '../routing'
import { ZONE_NAMES, zoneColor, zoneRanges } from '../zones'
import Notice from './Notice'
import SyncIcon from './SyncIcon'

const MIN_MAX_HR = 120
const MAX_MAX_HR = 230
const MIN_ZONE = 60
// Wie im Backend (app/routers/profile.py).
const MIN_AGE = 10
const MAX_AGE = 100

const GARMIN_PROBLEMS: Record<GarminZonesProblem, string> = {
  no_zones:
    'In deinen neuesten Läufen bei Garmin stehen keine Pulszonen. Trag sie hier selbst ein.',
  not_connected: 'Garmin ist nicht mehr verbunden.',
  rejected: 'Garmin kennt deinen Schlüssel nicht mehr. Trag unter Garmin einen neuen ein.',
  unavailable: 'Garmin ist gerade nicht erreichbar. Versuch es gleich noch einmal.',
  failed: 'Das hat nicht geklappt. Versuch es gleich noch einmal.',
}

/** Leer bedeutet "keine Angabe" (null), undefined ist eine ungültige Eingabe. */
function parseMaxHr(text: string): number | null | undefined {
  if (text.trim() === '') return null
  const value = /^\d{1,3}$/.test(text.trim()) ? Number(text) : NaN
  return value >= MIN_MAX_HR && value <= MAX_MAX_HR ? value : undefined
}

/** Leer bedeutet "keine Angabe" (null), undefined ist eine ungültige Eingabe. */
function parseBirthYear(text: string): number | null | undefined {
  if (text.trim() === '') return null
  const value = /^\d{4}$/.test(text.trim()) ? Number(text) : NaN
  const age = new Date().getFullYear() - value
  return age >= MIN_AGE && age <= MAX_AGE ? value : undefined
}

function parseZone(text: string): number | undefined {
  const value = /^\d{2,3}$/.test(text.trim()) ? Number(text) : NaN
  return value >= MIN_ZONE && value <= MAX_MAX_HR ? value : undefined
}

/** Fehler in den Zonen, sonst null. */
function zoneProblem(values: (number | undefined)[], maxHr: number | null): string | null {
  if (values.some((value) => value === undefined)) {
    return `Bitte gib für jede Zone eine Zahl von ${MIN_ZONE} bis ${MAX_MAX_HR} ein.`
  }
  const numbers = values as number[]
  if (numbers.some((value, index) => index > 0 && value <= numbers[index - 1])) {
    return 'Jede Zone muss höher enden als die davor.'
  }
  if (maxHr !== null && numbers[numbers.length - 1] >= maxHr) {
    return `Zone 4 muss unter deinem maximalen Puls (${maxHr}) enden.`
  }
  return null
}

/** Die erste Zone, deren Grenze nicht passt. */
function firstWrongZone(values: (number | undefined)[], maxHr: number | null): number {
  const index = values.findIndex((value, at) => {
    if (value === undefined) return true
    if (at > 0 && value <= (values[at - 1] ?? 0)) return true
    return maxHr !== null && value >= maxHr
  })
  return Math.max(index, 0)
}

function sameZones(a: readonly number[] | null, b: readonly number[]): boolean {
  return a !== null && a.length === b.length && a.every((value, index) => value === b[index])
}

type Props = {
  profile: ProfileView | null
  onSaved: (profile: ProfileView) => void
  onSave: (changes: Partial<Omit<Profile, 'goal'>>) => Promise<void>
}

/**
 * Maximaler Puls und Pulszonen im Profil (US-22). Die Zonen sind aus dem maximalen Puls
 * geschätzt, bis man sie selbst einträgt oder von Garmin übernimmt. Fehlt der maximale Puls,
 * schätzt ihn die App aus Geburtsjahr und Läufen (US-35).
 */
function HeartRateSettings({ profile, onSaved, onSave }: Props) {
  const [maxHrText, setMaxHrText] = useState(profile?.max_hr?.toString() ?? '')
  const [birthYearText, setBirthYearText] = useState(profile?.birth_year?.toString() ?? '')
  const [zoneTexts, setZoneTexts] = useState<string[]>(() => initialZones(profile))
  // Selbst eingetragen oder übernommen. Sonst folgen die Zonen dem maximalen Puls.
  const [isOwn, setIsOwn] = useState(profile?.hr_zones != null)
  const [showErrors, setShowErrors] = useState(false)
  const [saveState, setSaveState] = useState<'idle' | 'saving' | 'saved' | 'reset' | 'error'>(
    'idle',
  )
  const [saveCount, setSaveCount] = useState(0)
  const [garminConnected, setGarminConnected] = useState(false)
  const [taking, setTaking] = useState(false)
  const [garminProblem, setGarminProblem] = useState<GarminZonesProblem | null>(null)
  // Wie oft schon von Garmin übernommen. Jedes Mal spielt Haken und Aufleuchten neu ab.
  const [taken, setTaken] = useState(0)
  const maxHrInput = useRef<HTMLInputElement>(null)
  const birthYearInput = useRef<HTMLInputElement>(null)
  const zoneInputs = useRef<(HTMLInputElement | null)[]>([])
  const id = useId()

  useEffect(() => {
    const controller = new AbortController()
    const check = () =>
      fetchGarmin(controller.signal)
        .then((status) => setGarminConnected(status.connected))
        .catch(() => setGarminConnected(false))
    void check()
    window.addEventListener(GARMIN_CHANGED, check)
    return () => {
      controller.abort()
      window.removeEventListener(GARMIN_CHANGED, check)
    }
  }, [])

  const maxHr = parseMaxHr(maxHrText)
  const birthYear = parseBirthYear(birthYearText)
  const highest = profile?.highest_hr ?? 0
  const byAge = birthYear ? maxHrByAge(birthYear) : null
  // Mit Geburtsjahr der höhere Wert aus Formel und Läufen, wie im Backend.
  const estimatedMax =
    byAge === null ? (profile?.measured_max_hr ?? null) : Math.max(byAge, highest)
  const fromAge = byAge !== null && byAge >= highest
  const effectiveMax = maxHr === undefined ? null : (maxHr ?? estimatedMax)
  const estimate = effectiveMax === null ? null : estimateZones(effectiveMax)
  const shownTexts = isOwn ? zoneTexts : (estimate?.map(String) ?? ['', '', '', ''])
  const zoneValues = shownTexts.map(parseZone)
  // Nur ein eingetragener Wert begrenzt eigene Zonen, eine Schätzung kann zu niedrig sein.
  const problem = isOwn ? zoneProblem(zoneValues, maxHr ?? null) : null
  const maxHrInvalid = showErrors && maxHr === undefined
  const birthYearInvalid = showErrors && birthYear === undefined
  const zonesInvalid = showErrors && problem !== null
  // Eigene Zonen können über der Schätzung enden, dann reicht Zone 5 wie im Backend knapp darüber.
  const top = effectiveMax === null ? null : Math.max(effectiveMax, (zoneValues[3] ?? 0) + 1)
  const ranges =
    top !== null && !problem && zoneValues.every((value) => value !== undefined)
      ? zoneRanges(zoneValues as number[], top)
      : null
  const storedSource = profile?.hr_zones_source ?? null
  // Ohne Geburtsjahr und Läufe mit Puls gäbe es danach nichts zu schätzen.
  const canReset =
    estimatedMax !== null &&
    (isOwn || maxHrText.trim() !== '' || profile?.max_hr != null || profile?.hr_zones != null)

  function changeZone(index: number, text: string) {
    setZoneTexts(shownTexts.map((value, other) => (other === index ? text : value)))
    setIsOwn(true)
    setSaveState('idle')
  }

  /** Zurück auf die Schätzung, ohne eigenen Max-Puls. Das Geburtsjahr bleibt. */
  async function resetToEstimate() {
    setMaxHrText('')
    setIsOwn(false)
    setShowErrors(false)
    setTaken(0)
    setSaveState('saving')
    try {
      await onSave({ max_hr: null, hr_zones: null, hr_zones_source: null })
    } catch {
      setSaveState('error')
      return
    }
    setSaveState('reset')
    setSaveCount((count) => count + 1)
    maxHrInput.current?.focus()
  }

  async function save() {
    if (maxHr === undefined || birthYear === undefined || problem !== null) {
      setShowErrors(true)
      if (maxHr === undefined) maxHrInput.current?.focus()
      else if (birthYear === undefined) birthYearInput.current?.focus()
      else zoneInputs.current[firstWrongZone(zoneValues, maxHr)]?.focus()
      return
    }
    const zones = isOwn ? (zoneValues as number[]) : null
    // Unverändert übernommene Zonen bleiben "von Garmin".
    const source =
      zones === null
        ? null
        : storedSource === 'garmin' && sameZones(profile?.hr_zones ?? null, zones)
          ? 'garmin'
          : 'custom'
    setSaveState('saving')
    try {
      await onSave({
        max_hr: maxHr,
        birth_year: birthYear,
        hr_zones: zones,
        hr_zones_source: source,
      })
    } catch {
      setSaveState('error')
      return
    }
    setSaveState('saved')
    setSaveCount((count) => count + 1)
  }

  async function takeFromGarmin() {
    setTaking(true)
    setGarminProblem(null)
    try {
      const saved = await takeGarminZones()
      setMaxHrText(saved.max_hr?.toString() ?? '')
      setZoneTexts(initialZones(saved))
      setIsOwn(saved.hr_zones != null)
      setShowErrors(false)
      setSaveState('idle')
      onSaved(saved)
      setTaken((count) => count + 1)
    } catch (error) {
      setGarminProblem(error instanceof GarminZonesError ? error.problem : 'failed')
    }
    setTaking(false)
  }

  const syncedAt = profile?.hr_zones_synced_at
  const fromGarmin =
    storedSource === 'garmin' && sameZones(profile?.hr_zones ?? null, zoneValues as number[])
  let sourceText = 'Selbst eingetragen.'
  if (!isOwn && !estimate) {
    sourceText =
      'Gib deinen maximalen Puls oder dein Geburtsjahr an, dann schätzt die App deine Zonen. ' +
      'Oder trag sie selbst ein.'
  } else if (!isOwn) {
    const from = maxHr
      ? 'deinem maximalen Puls'
      : fromAge
        ? 'deinem Alter'
        : 'dem höchsten Puls deiner Läufe'
    sourceText = `Geschätzt aus ${from}. Du kannst jede Grenze anpassen.`
  } else if (fromGarmin) {
    sourceText = `Von Garmin übernommen${syncedAt ? ` am ${formatLongDate(syncedAt)}` : ''}.`
  }

  return (
    <section className="card heart-settings" aria-labelledby={`${id}-heading`}>
      <h2 id={`${id}-heading`}>Puls & Zonen</h2>
      {!profile && (
        <p className="hint">
          Wähle zuerst <a href={hrefFor('profil')}>dein Ziel</a>, danach kannst du hier speichern.
        </p>
      )}
      <form
        noValidate
        onSubmit={(event) => {
          event.preventDefault()
          void save()
        }}
      >
        <fieldset className="plain" disabled={saveState === 'saving' || taking}>
          <div className="text-field">
            <label htmlFor={`${id}-max`}>Maximaler Puls</label>
            <p className="hint" id={`${id}-max-hint`}>
              Wenn du ihn nicht kennst, lass das Feld leer. Dann wird er geschätzt.
            </p>
            <div className="text-field-input">
              <input
                ref={maxHrInput}
                id={`${id}-max`}
                type="text"
                inputMode="numeric"
                autoComplete="off"
                maxLength={3}
                placeholder={estimatedMax?.toString()}
                value={maxHrText}
                aria-describedby={`${id}-max-hint${maxHrInvalid ? ` ${id}-max-error` : ''}`}
                aria-invalid={maxHrInvalid}
                onChange={(event) => {
                  setMaxHrText(event.target.value)
                  setSaveState('idle')
                }}
              />
              <span>Schläge pro Minute</span>
            </div>
            {maxHrInvalid && (
              <p className="error" id={`${id}-max-error`}>
                Bitte gib eine Zahl von {MIN_MAX_HR} bis {MAX_MAX_HR} ein oder lass das Feld leer.
              </p>
            )}
          </div>

          <div className="text-field">
            <label htmlFor={`${id}-birth`}>Geburtsjahr</label>
            <p className="hint" id={`${id}-birth-hint`}>
              Freiwillig, nur für die Schätzung. Die KI bekommt es nicht.
            </p>
            <div className="text-field-input">
              <input
                ref={birthYearInput}
                id={`${id}-birth`}
                type="text"
                inputMode="numeric"
                autoComplete="bday-year"
                maxLength={4}
                value={birthYearText}
                aria-describedby={`${id}-birth-hint${birthYearInvalid ? ` ${id}-birth-error` : ''}`}
                aria-invalid={birthYearInvalid}
                onChange={(event) => {
                  setBirthYearText(event.target.value)
                  setSaveState('idle')
                }}
              />
            </div>
            {birthYearInvalid && (
              <p className="error" id={`${id}-birth-error`}>
                Bitte gib ein Jahr wie 1998 ein oder lass das Feld leer.
              </p>
            )}
          </div>

          <fieldset
            // Nach der Übernahme von Garmin leuchten die neuen Werte kurz auf.
            key={taken}
            className={`zone-editor${taken ? ' just-taken' : ''}`}
            aria-describedby={`${id}-source`}
          >
            <legend>Pulszonen</legend>
            <p className="hint" id={`${id}-source`}>
              {sourceText}
            </p>
            <ZoneScale ranges={ranges} />
            <ol className="zone-rows">
              {ZONE_NAMES.map((name, index) => {
                const low = index === 0 ? null : zoneValues[index - 1]
                return (
                  <li key={name}>
                    <span
                      className="zone-swatch"
                      style={{ background: zoneColor(index) }}
                      aria-hidden="true"
                    />
                    <span className="zone-name">
                      Zone {index + 1} <span>{name}</span>
                    </span>
                    <span className="zone-range">
                      {low !== null && <span>{low !== undefined ? low + 1 : '–'} bis</span>}
                      {low === null && <span>bis</span>}
                      {index < 4 ? (
                        <input
                          ref={(input) => {
                            zoneInputs.current[index] = input
                          }}
                          type="text"
                          inputMode="numeric"
                          autoComplete="off"
                          maxLength={3}
                          value={shownTexts[index]}
                          aria-label={`Zone ${index + 1} endet bei`}
                          aria-invalid={zonesInvalid && zoneValues[index] === undefined}
                          aria-describedby={zonesInvalid ? `${id}-zones-error` : undefined}
                          onChange={(event) => changeZone(index, event.target.value)}
                        />
                      ) : (
                        <span className="zone-top">{top ?? '–'}</span>
                      )}
                    </span>
                  </li>
                )
              })}
            </ol>
            {zonesInvalid && (
              <p className="error" id={`${id}-zones-error`}>
                {problem}
              </p>
            )}
          </fieldset>
        </fieldset>

        <div className="form-actions">
          <button
            type="submit"
            className="button"
            disabled={!profile || saveState === 'saving' || taking}
          >
            Änderungen speichern
          </button>
          {canReset && (
            <button
              type="button"
              className="button secondary"
              onClick={() => void resetToEstimate()}
              disabled={taking || saveState === 'saving'}
            >
              Zurücksetzen
            </button>
          )}
          <p role="status" className={saveState === 'error' ? 'error' : undefined}>
            {saveState === 'saved' && <Notice key={saveCount}>Gespeichert</Notice>}
            {saveState === 'reset' && <Notice key={saveCount}>Zurückgesetzt</Notice>}
            {saveState === 'error' &&
              'Speichern fehlgeschlagen. Deine Angaben sind noch da, versuche es bitte erneut.'}
          </p>
        </div>
      </form>

      {garminConnected && profile && (
        <div className="zone-garmin">
          <h3>Zonen von deiner Uhr</h3>
          <p className="hint">
            Übernimmt die Pulszonen und den maximalen Puls, die auf deiner Uhr eingestellt sind.
            Danach bleiben sie, bis du sie änderst oder wieder übernimmst.
          </p>
          <div className="zone-garmin-action">
            <button
              type="button"
              className={`button secondary${taking ? ' fetching' : ''}`}
              aria-disabled={taking || saveState === 'saving'}
              onClick={() => {
                if (!taking && saveState !== 'saving') void takeFromGarmin()
              }}
            >
              <SyncIcon />
              {taking ? 'Wird von Garmin geholt …' : 'Von Garmin übernehmen'}
            </button>
            {/* Nur ein Haken neben dem Knopf, für Screenreader mit Text. */}
            <span role="status">
              {taken > 0 && !taking && (
                <Notice key={taken}>
                  <span className="visually-hidden">Von Garmin übernommen</span>
                </Notice>
              )}
            </span>
          </div>
          <p role="alert" className="error">
            {garminProblem && GARMIN_PROBLEMS[garminProblem]}
          </p>
        </div>
      )}
    </section>
  )
}

function initialZones(profile: ProfileView | null): string[] {
  const zones = profile?.hr_zones ?? profile?.zones?.upper
  return zones ? zones.map(String) : ['', '', '', '']
}

/** Die fünf Zonen als Band, jede so breit wie ihr Bereich. Von 50 % des Maximums an. */
function ZoneScale({ ranges }: { ranges: { low: number; high: number }[] | null }) {
  if (!ranges) return <div className="zone-scale empty" aria-hidden="true" />
  const top = ranges[4].high
  const start = Math.min(Math.round(top * 0.5), ranges[0].high - 10)
  return (
    <div className="zone-scale" aria-hidden="true">
      {ranges.map((range, index) => (
        <span
          key={index}
          style={{
            flexGrow: Math.max(range.high - Math.max(range.low, start), 1),
            background: zoneColor(index),
          }}
        />
      ))}
    </div>
  )
}

export default HeartRateSettings
