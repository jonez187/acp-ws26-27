import { useState } from 'react'
import { deleteEverything } from '../api/data'
import { isMapAllowed, MAP_NOTE, setMapAllowed } from '../map'
import { hrefFor, navigateTo } from '../routing'
import ConfirmDelete from './ConfirmDelete'

/** Was gespeichert ist, was die App verlässt und das Löschen, im Profil (US-12, US-19). */
function DataSettings() {
  const [hasMap, setHasMap] = useState(isMapAllowed)

  return (
    <div className="with-sidebar">
      <section className="card" aria-labelledby="data-heading">
        <h2 id="data-heading">Deine Daten</h2>
        {/* Die ganze Zeile schaltet um. */}
        <label className="data-row switch">
          <span className="data-text">
            <span id="map-title" className="data-title">
              Karte in den Läufen
            </span>
            <span id="map-note">{MAP_NOTE}</span>
          </span>
          <input
            type="checkbox"
            role="switch"
            checked={hasMap}
            aria-labelledby="map-title"
            aria-describedby="map-note"
            onChange={(event) => {
              setMapAllowed(event.target.checked)
              setHasMap(event.target.checked)
            }}
          />
        </label>
        <div className="data-row">
          <div className="data-text">
            <h3 className="data-title">Alles löschen</h3>
            <p>
              Profil, Läufe, Hinweise an den Coach, Feedback, Einstellungen zur KI und die
              Verbindung zu Garmin.
            </p>
          </div>
          <ConfirmDelete
            label="Daten löschen"
            question="Wirklich alle Daten löschen?"
            confirmLabel="Alles endgültig löschen"
            onConfirm={async () => {
              await deleteEverything()
              setMapAllowed(false)
              navigateTo('heute')
            }}
          >
            <p>
              Das lässt sich nicht rückgängig machen. Deine Lauf-Dateien kannst du danach wieder
              importieren.
            </p>
          </ConfirmDelete>
        </div>
      </section>
      <aside className="card muted" aria-labelledby="data-where-heading">
        <h2 id="data-where-heading">Was wohin geht</h2>
        <h3>Auf diesem Rechner</h3>
        <p>
          Hier liegt alles: dein Profil, deine Läufe mit Puls und GPS und deine Hinweise an den
          Coach.
        </p>
        <h3>An die KI</h3>
        <p>
          Nur eine kurze Zusammenfassung und deine Hinweise, nie Dateien oder Orte.{' '}
          <a href={hrefFor('profil', 'ki')}>Mehr dazu</a>
        </p>
        <h3>An Garmin</h3>
        <p>
          Nur dein Schlüssel, um deine Läufe abzuholen.{' '}
          <a href={hrefFor('profil', 'garmin')}>Mehr dazu</a>
        </p>
      </aside>
    </div>
  )
}

export default DataSettings
