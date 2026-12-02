import type { RunKind, SessionKind, WeekDay } from '../api/today'
import { formatDistance, formatLongDay, formatShortWeekday } from '../format'
import { RUN_KINDS, SESSION_LABELS } from '../sessions'

type Props = {
  week: WeekDay[]
  today: string
  /** Empfehlung und ihr Tag. Sie kann schon in der nächsten Woche liegen. */
  day: string
  session: SessionKind
}

// Bei mehreren Läufen an einem Tag zählt der anstrengendste.
const BY_EFFORT: RunKind[] = ['hard', 'long', 'unknown', 'easy']

/** Die laufende Woche von Montag bis Sonntag. */
function WeekStrip({ week, today, day, session }: Props) {
  return (
    <ol className="week-strip">
      {week.map((entry) => {
        const kind = BY_EFFORT.find((candidate) =>
          entry.runs.some((run) => run.kind === candidate),
        )
        const distance = entry.runs.reduce((sum, run) => sum + run.distance_m, 0)
        const planned = entry.day === day
        return (
          <li key={entry.day} aria-current={entry.day === today ? 'date' : undefined}>
            <span aria-hidden="true" className="week-day">
              {formatShortWeekday(entry.day)}
            </span>
            <span className="visually-hidden">{formatLongDay(entry.day)}: </span>
            <span
              aria-hidden="true"
              className={`pill ${kind ? `run ${kind}` : planned ? `planned ${session}` : ''}`}
            />
            {kind ? (
              <span className="week-value">
                <span>{formatDistance(distance)}</span>
                <span>
                  {entry.runs.length > 1 && (
                    <span className="visually-hidden">{entry.runs.length} Läufe, </span>
                  )}
                  {RUN_KINDS[kind]}
                </span>
              </span>
            ) : planned ? (
              <span className="week-value">
                <span className="visually-hidden">empfohlen: </span>
                {SESSION_LABELS[session]}
              </span>
            ) : (
              <span className="visually-hidden">kein Lauf</span>
            )}
          </li>
        )
      })}
    </ol>
  )
}

export default WeekStrip
