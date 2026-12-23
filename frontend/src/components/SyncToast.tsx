import { useEffect, useRef, useState } from 'react'
import type { GarminFetchProblem } from '../api/garmin'
import { countImported, useImport } from '../importStore'
import { hrefFor, type Route } from '../routing'

const PROBLEMS: Record<GarminFetchProblem, string> = {
  rejected: 'Garmin nimmt deinen Schlüssel nicht mehr an.',
  not_connected: 'Garmin ist nicht mehr verbunden.',
  unavailable: 'Garmin ist gerade nicht erreichbar.',
  failed: 'Das Abrufen hat nicht geklappt.',
}

/** So lange bleibt eine Erfolgsmeldung stehen. Fehler bleiben, bis man sie schließt. */
const SUCCESS_MS = 6000

/**
 * Fortschritt eines Abrufs aus Garmin, unten am Rand, auf jeder Seite außer „Import“.
 * Dort zeigt die Seite selbst alles (US-20).
 */
function SyncToast({ route }: { route: Route }) {
  const { running, items, finishedAt, garmin } = useImport()
  const fromGarmin = items.some((item) => item.file === null) || garmin !== null
  // Ein Ergebnis wird nur gemeldet, wenn man den Abruf hier hat laufen sehen.
  const [watched, setWatched] = useState<Date | null>(null)
  const [closedAt, setClosedAt] = useState<Date | null>(null)
  const sawRunning = useRef(false)
  // Die Seite beim Ende des Abrufs, ohne bei jedem Seitenwechsel neu zu rechnen.
  const routeRef = useRef(route)
  useEffect(() => {
    routeRef.current = route
  }, [route])

  useEffect(() => {
    if (running && fromGarmin) sawRunning.current = true
  }, [running, fromGarmin])

  useEffect(() => {
    if (!finishedAt || !sawRunning.current) return
    sawRunning.current = false
    // Auf der Import-Seite steht das Ergebnis schon.
    if (routeRef.current === 'import') return
    setWatched(finishedAt)
    // Nur Erfolg verschwindet von selbst.
    if (garmin?.ok === false) return
    const timer = window.setTimeout(() => setClosedAt(finishedAt), SUCCESS_MS)
    return () => window.clearTimeout(timer)
  }, [finishedAt, garmin])

  if (route === 'import' || !fromGarmin) return null
  const finished = !running && watched !== null && watched === finishedAt && closedAt !== finishedAt
  if (!running && !finished) return null

  const searching = items.some((item) => item.state === 'searching')
  const total = items.filter((item) => item.garmin).length
  const done = items.filter((item) => item.garmin && item.state === 'done').length
  const imported = countImported(items)

  let icon: 'spin' | 'check' | 'error' = 'spin'
  let title: string
  let detail: string | null = null
  let link: { href: string; label: string } | null = null
  if (running) {
    title = searching ? 'Suche neue Läufe bei Garmin …' : 'Läufe werden geholt'
    if (!searching) detail = `${done} von ${total}`
  } else if (garmin && !garmin.ok) {
    icon = 'error'
    title = PROBLEMS[garmin.problem]
    detail = imported > 0 ? `${imported} ${imported === 1 ? 'Lauf' : 'Läufe'} vorher geholt.` : null
    link =
      garmin.problem === 'rejected' || garmin.problem === 'not_connected'
        ? { href: hrefFor('profil', 'garmin'), label: 'Zu Garmin im Profil' }
        : { href: hrefFor('import'), label: 'Details' }
  } else if (imported > 0) {
    icon = 'check'
    title = `${imported} ${imported === 1 ? 'Lauf' : 'Läufe'} importiert`
    link = { href: hrefFor('import'), label: 'Ansehen' }
  } else {
    icon = 'check'
    title = 'Alles aktuell'
    detail = 'Keine neuen Läufe seit dem letzten Abruf.'
  }

  return (
    <div className={`sync-toast ${icon}`} role={icon === 'error' ? 'alert' : 'status'}>
      <span className="sync-toast-icon" aria-hidden="true">
        {icon === 'spin' ? (
          <span className="spinner" />
        ) : (
          <svg viewBox="0 0 24 24" width="24" height="24">
            <circle cx="12" cy="12" r="10" />
            <path d={icon === 'check' ? 'm7.5 12.5 3 3 6-6.5' : 'M12 7v6M12 16.5v.5'} />
          </svg>
        )}
      </span>
      <div className="sync-toast-text">
        <p className="sync-toast-title">{title}</p>
        {detail && <p className="sync-toast-detail">{detail}</p>}
        {running && !searching && total > 0 && (
          <progress value={done} max={total} aria-hidden="true" />
        )}
      </div>
      {link && (
        <a className="sync-toast-link" href={link.href} onClick={() => setClosedAt(finishedAt)}>
          {link.label}
        </a>
      )}
      {!running && (
        <button
          type="button"
          className="sync-toast-close"
          aria-label="Meldung schließen"
          onClick={() => setClosedAt(finishedAt)}
        >
          <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true">
            <path d="m7 7 10 10M17 7 7 17" />
          </svg>
        </button>
      )}
    </div>
  )
}

export default SyncToast
