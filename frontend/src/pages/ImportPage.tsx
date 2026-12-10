import { useEffect, useState } from 'react'
import { fetchActivities, type Activity } from '../api/activities'
import DropZone from '../components/DropZone'
import ImportResults from '../components/ImportResults'
import StoredRuns from '../components/StoredRuns'
import { formatDateTime, formatLongDate } from '../format'
import { addFiles, dismissResults, useImport } from '../importStore'
import { currentRoute, hrefFor } from '../routing'

function ImportPage() {
  const { running, items, finishedAt } = useImport()
  const [runs, setRuns] = useState<Activity[]>([])
  const [loadFailed, setLoadFailed] = useState(false)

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

  const done = items.filter((item) => item.state === 'done').length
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

      <p role="status" className="import-progress">
        {running && `${done} von ${items.length} Dateien fertig`}
        {running && <progress value={done} max={items.length} aria-hidden="true" />}
      </p>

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

      {items.length > 0 && (
        <section className="card">
          <div className="card-header">
            <h2>{running ? 'Import läuft' : 'Ergebnis des letzten Imports'}</h2>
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
