import { useState } from 'react'
import type { Activity } from '../api/activities'
import { formatDate, formatDistance, formatDuration, formatPace } from '../format'

const INITIAL_COUNT = 10

/** Alle Läufe, die neuesten zuerst. Zunächst sind nur die letzten sichtbar. */
function RunList({ runs }: { runs: Activity[] }) {
  const [showAll, setShowAll] = useState(false)
  const visible = showAll ? runs : runs.slice(0, INITIAL_COUNT)

  return (
    <>
      <div className="card-header">
        <h2>Läufe</h2>
        {runs.length > INITIAL_COUNT && (
          <button
            type="button"
            className="button secondary small"
            aria-expanded={showAll}
            onClick={() => setShowAll(!showAll)}
          >
            {showAll ? 'Weniger anzeigen' : `Alle ${runs.length} Läufe anzeigen`}
          </button>
        )}
      </div>
      <table className="data-table run-list">
        <thead>
          <tr>
            <th scope="col">Datum</th>
            <th scope="col">Distanz</th>
            <th scope="col">Dauer</th>
            <th scope="col">
              Ø-Pace<span className="unit"> /km</span>
            </th>
            <th scope="col">Ø-HF</th>
          </tr>
        </thead>
        <tbody>
          {visible.map((run) => (
            <tr key={run.id}>
              <td>{formatDate(run.start_time)}</td>
              <td>{formatDistance(run.distance_m)}</td>
              <td>{formatDuration(run.moving_time_s)}</td>
              <td>{formatPace(run.avg_pace_s_per_km, false)}</td>
              <td>{run.avg_hr ?? '–'}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </>
  )
}

export default RunList
