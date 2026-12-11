import { Fragment } from 'react'
import type { ImportResult, ImportStatus } from '../api/activities'
import { formatDate, formatDistance, formatDuration } from '../format'
import type { ImportItem } from '../importStore'

type RowStatus = ImportStatus | 'searching' | 'waiting' | 'uploading'

const STATUS_INFO: Record<RowStatus, { label: string; icon: string }> = {
  searching: { label: 'Sucht neue Läufe …', icon: '' },
  waiting: { label: 'Wartet', icon: 'M9 5v4l2.5 2' },
  uploading: { label: 'Wird importiert …', icon: '' },
  imported: { label: 'Importiert', icon: 'M5 9.2 8 12l5-6' },
  imported_with_note: { label: 'Importiert mit Hinweis', icon: 'M9 4.5v5.5M9 12.8v.4' },
  skipped: { label: 'Übersprungen', icon: 'M5 9h8' },
  error: { label: 'Fehler', icon: 'm6 6 6 6m0-6-6 6' },
}

const BADGES: { status: ImportStatus; label: string }[] = [
  { status: 'imported', label: 'importiert' },
  { status: 'imported_with_note', label: 'mit Hinweis' },
  { status: 'skipped', label: 'übersprungen' },
  { status: 'error', label: 'Fehler' },
]

type Row = {
  key: string
  filename: string
  status: RowStatus
  result: ImportResult | null
  /** Bei Läufen aus Garmin schon bekannt, bevor sie geholt sind. */
  startTime: string | null
}

/** Eine Zeile pro Datei, bei fertigen Archiven eine pro enthaltener Datei. */
function toRows(items: ImportItem[]): Row[] {
  return items.flatMap((item): Row[] => {
    if (item.state !== 'done') {
      const startTime = item.garmin?.startTime ?? null
      return [
        { key: `${item.id}`, filename: item.name, status: item.state, result: null, startTime },
      ]
    }
    return item.results.map((result, index) => ({
      key: `${item.id}-${index}`,
      filename: result.filename,
      status: result.status,
      result,
      startTime: result.start_time,
    }))
  })
}

function StatusCell({ status, message }: { status: RowStatus; message: string | null }) {
  const { label, icon } = STATUS_INFO[status]
  return (
    <div className={`status ${status}`}>
      {status === 'uploading' || status === 'searching' ? (
        <span className="spinner" aria-hidden="true" />
      ) : (
        <svg viewBox="0 0 18 18" width="18" height="18" aria-hidden="true">
          <circle cx="9" cy="9" r="9" />
          <path d={icon} />
        </svg>
      )}
      <div className="status-text">
        <strong>{label}</strong>
        {message && <p>{message}</p>}
      </div>
    </div>
  )
}

function ImportResults({ items }: { items: ImportItem[] }) {
  const rows = toRows(items)
  const pending = items.filter(
    (item) => item.state === 'waiting' || item.state === 'uploading',
  ).length

  return (
    <>
      <ul className="badges" aria-label="Zusammenfassung">
        {BADGES.map(({ status, label }) => {
          const count = rows.filter((row) => row.status === status).length
          return (
            count > 0 && (
              <li key={status} className={`badge ${status}`}>
                {count} {label}
              </li>
            )
          )
        })}
        {pending > 0 && <li className="badge waiting">{pending} ausstehend</li>}
      </ul>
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
            <th scope="col" className="col-status">
              <span className="status-text">Status</span>
            </th>
          </tr>
        </thead>
        <tbody>
          {rows.map(({ key, filename, status, result, startTime }) => {
            // Bei "Importiert" sagt der Status schon alles.
            const message = result && status !== 'imported' ? result.message : null
            return (
              <Fragment key={key}>
                <tr className={message ? 'has-message' : undefined}>
                  <td className="name" title={filename}>
                    {filename}
                  </td>
                  <td>{startTime != null ? formatDate(startTime) : '–'}</td>
                  <td>{result?.distance_m != null ? formatDistance(result.distance_m) : '–'}</td>
                  <td>
                    {result?.moving_time_s != null ? formatDuration(result.moving_time_s) : '–'}
                  </td>
                  <td>
                    <StatusCell status={status} message={message} />
                  </td>
                </tr>
                {/* Auf schmalen Bildschirmen passt der Grund nicht in die Statusspalte. */}
                {message && (
                  <tr className={`message-row ${status}`}>
                    <td colSpan={5}>{message}</td>
                  </tr>
                )}
              </Fragment>
            )
          })}
        </tbody>
      </table>
    </>
  )
}

export default ImportResults
