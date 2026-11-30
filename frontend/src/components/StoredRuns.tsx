import type { Activity } from '../api/activities'
import { formatDate, formatDistance, formatDuration } from '../format'

/** Ausklappbare Liste gespeicherter Läufe, eine Zeile pro Lauf. */
function StoredRuns({ title, runs }: { title: string; runs: Activity[] }) {
  return (
    <details className="card stored-runs">
      <summary>
        {title} ({runs.length})
      </summary>
      <table className="data-table">
        <thead>
          <tr>
            <th scope="col">Name</th>
            <th scope="col" className="col-date">
              Datum
            </th>
            <th scope="col" className="col-distance">
              Distanz
            </th>
            <th scope="col" className="col-duration">
              Dauer
            </th>
          </tr>
        </thead>
        <tbody>
          {runs.map((run) => (
            <tr key={run.id}>
              <td className="name" title={run.source_filename ?? undefined}>
                {run.source_filename ?? '–'}
              </td>
              <td>{formatDate(run.start_time)}</td>
              <td>{formatDistance(run.distance_m)}</td>
              <td>{formatDuration(run.moving_time_s)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </details>
  )
}

export default StoredRuns
