import { useEffect, useState } from 'react'
import { fetchActivities, type Activity } from '../api/activities'
import {
  daysUntilExpiry,
  fetchGarmin,
  GARMIN_CHANGED,
  type GarminFetchProblem,
  type GarminStatus,
} from '../api/garmin'
import DropZone from '../components/DropZone'
import ImportResults from '../components/ImportResults'
import StoredRuns from '../components/StoredRuns'
import { formatDateTime, formatLongDate } from '../format'
import {
  addFiles,
  dismissResults,
  fetchGarminRuns,
  useImport,
  type GarminOutcome,
} from '../importStore'
import { currentRoute, hrefFor } from '../routing'

const FETCH_PROBLEMS: Record<GarminFetchProblem, string> = {
  rejected:
    'Garmin nimmt deinen Schlüssel nicht mehr an. Vielleicht ist er abgelaufen. Trag im Profil einen neuen ein.',
  not_connected: 'Garmin ist nicht mehr verbunden. Verbinde es im Profil neu.',
  unavailable: 'Garmin ist gerade nicht erreichbar. Versuch es gleich noch einmal.',
  failed: 'Das Abrufen hat nicht geklappt. Versuch es gleich noch einmal.',
}

/** Zwei Pfeile im Kreis. */
function SyncIcon() {
  return (
    <svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true">
      <path d="M4 12a8 8 0 0 1 13.7-5.6L20 8.7M20 4v4.7h-4.7M20 12a8 8 0 0 1-13.7 5.6L4 15.3M4 20v-4.7h4.7" />
    </svg>
  )
}

/** Abruf aus Garmin Connect, falls verbunden, sonst ein Hinweis aufs Profil (US-20). */
function GarminFetch({ status, running, fetching }: {
  status: GarminStatus
  running: boolean
  fetching: boolean
}) {
  if (!status.connected) {
    return (
      <p className="garmin-fetch-hint hint">
        Du nutzt Garmin? <a href={hrefFor('profil')}>Verbinde Garmin Connect im Profil</a>, dann
        holst du neue Läufe hier mit einem Klick.
      </p>
    )
  }
  const days = daysUntilExpiry(status)
  const expired = days !== null && days < 0
  return (
    <div className="garmin-fetch">
      <span className="garmin-fetch-icon" aria-hidden="true">
        <SyncIcon />
      </span>
      <div className="garmin-fetch-text">
        <p className="garmin-fetch-title">Garmin Connect</p>
        <p className="hint">
          {expired
            ? 'Dein Schlüssel ist abgelaufen.'
            : status.last_fetch_at
              ? `Zuletzt abgerufen am ${formatLongDate(status.last_fetch_at)}`
              : 'Beim ersten Abruf kommen deine Läufe der letzten 90 Tage.'}
        </p>
      </div>
      {expired ? (
        <a className="button secondary" href={hrefFor('profil')}>
          Neuen Schlüssel eintragen
        </a>
      ) : (
        <button
          type="button"
          className={`button secondary${fetching ? ' fetching' : ''}`}
          aria-disabled={running}
          onClick={() => {
            if (!running) void fetchGarminRuns()
          }}
        >
          <SyncIcon />
          {fetching ? 'Wird abgerufen …' : 'Neue Läufe abrufen'}
        </button>
      )}
    </div>
  )
}

/** Was nach einem Abruf aus Garmin noch zu sagen ist. */
function GarminMessage({ outcome, nothingNew }: { outcome: GarminOutcome; nothingNew: boolean }) {
  if (!outcome.ok) {
    const needsProfile = outcome.problem === 'rejected' || outcome.problem === 'not_connected'
    return (
      <p className="error reveal" role="alert">
        {FETCH_PROBLEMS[outcome.problem]}{' '}
        {outcome.fetched > 0 &&
          'Die Läufe, die schon da sind, bleiben gespeichert. Der Rest kommt beim nächsten Abruf. '}
        {needsProfile && <a href={hrefFor('profil')}>Zum Profil</a>}
      </p>
    )
  }
  if (nothingNew) {
    return (
      <div className="import-done reveal" role="status">
        <svg
          className="feedback-check"
          viewBox="0 0 24 24"
          width="32"
          height="32"
          aria-hidden="true"
        >
          <circle cx="12" cy="12" r="10" />
          <path d="m7.5 12.5 3 3 6-6.5" />
        </svg>
        <div className="import-done-text">
          <p className="import-done-title">Alles aktuell</p>
          <p className="hint">Keine neuen Läufe seit dem letzten Abruf.</p>
        </div>
      </div>
    )
  }
  return null
}

function ImportPage() {
  const { running, items, finishedAt, garmin } = useImport()
  const [runs, setRuns] = useState<Activity[]>([])
  const [loadFailed, setLoadFailed] = useState(false)
  const [garminStatus, setGarminStatus] = useState<GarminStatus>()

  // Immer der Stand vom Backend: beim Öffnen, nach jedem Abruf (neues Datum) und wenn
  // Garmin verbunden oder getrennt wurde.
  useEffect(() => {
    const controller = new AbortController()
    // Ohne Verbindungsstatus fehlt nur der Abruf, der Datei-Import geht weiter.
    const check = () =>
      fetchGarmin(controller.signal)
        .then(setGarminStatus)
        .catch(() => {})
    void check()
    window.addEventListener(GARMIN_CHANGED, check)
    return () => {
      controller.abort()
      window.removeEventListener(GARMIN_CHANGED, check)
    }
  }, [garmin])

  const shownGarmin = garminStatus
  const fetching = running && items.some((item) => item.file === null && item.state !== 'done')
  const garminResults = garmin?.ok ? items.flatMap((item) => item.results) : []

  useEffect(() => {
    if (running) return
    const controller = new AbortController()
    fetchActivities(controller.signal)
      .then((activities) => {
        setRuns(activities)
        setLoadFailed(false)
      })
      .catch(() => {
        if (!controller.signal.aborted) setLoadFailed(true)
      })
    return () => controller.abort()
  }, [running])

  // Ein fertiges, gesehenes Ergebnis verschwindet beim Verlassen der Seite. Endet der
  // Import erst danach, wartet das Ergebnis, bis man zurückkommt.
  useEffect(
    () => () => {
      if (currentRoute() !== 'import') dismissResults()
    },
    [],
  )

  // Beim Abruf aus Garmin zeigt die Tabelle Zeile für Zeile, wie weit es ist.
  const queued = items.filter((item) => item.state !== 'searching')
  const progress =
    queued.length > 0 && !queued.every((item) => item.garmin)
      ? { done: queued.filter((item) => item.state === 'done').length, total: queued.length }
      : null
  // Läufe, die schon im Ergebnis darüber stehen, werden nicht doppelt aufgeführt.
  const shownIds = new Set(
    items.flatMap((item) => item.results.flatMap((result) => result.activity_ids)),
  )
  const otherRuns = runs.filter((run) => !shownIds.has(run.id))
  const oldestRun = runs.at(-1)
  // Nach dem Import: Bestätigung mit dem Weg zur Empfehlung.
  const imported = items
    .flatMap((item) => item.results)
    .filter(
      (result) => result.status === 'imported' || result.status === 'imported_with_note',
    ).length
  const showDone = !running && finishedAt !== null && imported > 0

  return (
    <>
      <h1>Läufe importieren</h1>
      <p className="subtitle">
        Exportiere deine Aktivitäten aus deiner Uhr oder App und lade sie hier hoch. Kennzahlen,
        Puls und Strecke werden nur auf diesem Gerät gespeichert, die Dateien selbst nicht.
      </p>

      <DropZone onFiles={addFiles} />

      {shownGarmin && (
        <GarminFetch status={shownGarmin} running={running} fetching={fetching} />
      )}

      <p role="status" className="import-progress">
        {running && progress && `${progress.done} von ${progress.total} Dateien fertig`}
        {running && progress && (
          <progress value={progress.done} max={progress.total} aria-hidden="true" />
        )}
      </p>

      {!running && garmin && (
        <GarminMessage outcome={garmin} nothingNew={garminResults.length === 0} />
      )}

      {showDone && (
        <div className="import-done reveal" role="status">
          <svg
            className="feedback-check"
            viewBox="0 0 24 24"
            width="32"
            height="32"
            aria-hidden="true"
          >
            <circle cx="12" cy="12" r="10" />
            <path d="m7.5 12.5 3 3 6-6.5" />
          </svg>
          <div className="import-done-text">
            <p className="import-done-title">
              {imported} {imported === 1 ? 'Lauf' : 'Läufe'} importiert
            </p>
            <p className="hint">
              Deine Empfehlung berücksichtigt {imported === 1 ? 'ihn' : 'sie'} ab jetzt.
            </p>
          </div>
          <a className="button" href={hrefFor('heute')}>
            Zur Empfehlung
          </a>
        </div>
      )}

      {items.length > 0 && !(garmin?.ok && garminResults.length === 0 && !running) && (
        <section className="card">
          <div className="card-header">
            <h2>
              {running
                ? fetching
                  ? 'Abruf läuft'
                  : 'Import läuft'
                : garmin
                  ? 'Ergebnis des letzten Abrufs'
                  : 'Ergebnis des letzten Imports'}
            </h2>
            {finishedAt && (
              <div className="card-actions">
                <p className="hint">{formatDateTime(finishedAt)}</p>
                <button type="button" className="button secondary small" onClick={dismissResults}>
                  Ausblenden
                </button>
              </div>
            )}
          </div>
          <ImportResults items={items} />
        </section>
      )}

      {loadFailed && (
        <p className="error" role="alert">
          Die gespeicherten Läufe konnten gerade nicht geladen werden. Lade die Seite gleich noch einmal.
        </p>
      )}

      {!loadFailed && otherRuns.length > 0 && (
        <StoredRuns
          title={items.length > 0 ? 'Weitere importierte Läufe' : 'Importierte Läufe'}
          runs={otherRuns}
        />
      )}

      {!loadFailed && oldestRun && (
        <div className="import-footer">
          <p className="hint">
            Insgesamt gespeichert: {runs.length} {runs.length === 1 ? 'Lauf' : 'Läufe'} seit{' '}
            {formatLongDate(oldestRun.start_time)}
          </p>
          {/* Nach einem Import steht der Knopf schon oben. */}
          {!showDone && (
            <a className="button" href={hrefFor('heute')}>
              Zur Empfehlung
            </a>
          )}
        </div>
      )}
    </>
  )
}

export default ImportPage
