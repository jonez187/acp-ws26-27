import { useEffect, useState } from 'react'
import type { PreviewDay, RunKind, RunSummary, Session, SessionKind, WeekDay } from '../api/today'
import {
  formatDistance,
  formatDurationShort,
  formatLongDay,
  formatShortWeekday,
  formatWeekdayOnly,
} from '../format'
import { activityHref } from '../routing'
import { RUN_KINDS, SESSION_LABELS, describeSession, formatMinutes } from '../sessions'

type Props = {
  week: WeekDay[]
  today: string
  /** Empfehlung und ihr Tag. Sie kann schon in der nächsten Woche liegen. */
  day: string
  session: SessionKind
  /** Voraussichtliche Einheiten nach dem Tag der Empfehlung (US-28). */
  preview: PreviewDay[]
}

// Bei mehreren Läufen an einem Tag zählt der anstrengendste.
const BY_EFFORT: RunKind[] = ['hard', 'long', 'unknown', 'easy']

/** z. B. ["VO2max-Intervalle 4 × 4 Minuten", "etwa 45–50 min"] */
function sessionLines(session: Session): string[] {
  const title = describeSession(session).title
  return session.minutes ? [title, `etwa ${formatMinutes(session.minutes)}`] : [title]
}

/** z. B. ["10,0 km in 56:12 min, locker"], ein Lauf je Zeile */
function runLines(runs: RunSummary[]): string[] {
  return runs.map(
    (run) =>
      `${formatDistance(run.distance_m)} in ${formatDurationShort(run.minutes * 60)}, ` +
      RUN_KINDS[run.kind],
  )
}

/**
 * Die laufende Woche von Montag bis Sonntag: gelaufen, empfohlen und voraussichtlich.
 * Gelaufene Tage führen zum Lauf, voraussichtliche öffnen beim Antippen ihre Details. Beide
 * zeigen beim Drüberfahren und mit der Tastatur, was an dem Tag war oder kommt.
 */
function WeekStrip({ week, today, day, session, preview }: Props) {
  const expected = new Map(preview.map((entry) => [entry.day, entry.session]))
  // Voraussichtlicher Tag, dessen Details nach dem Antippen offen bleiben.
  const [open, setOpen] = useState<string | null>(null)

  useEffect(() => {
    if (!open) return
    const close = (event: PointerEvent) => {
      if (!(event.target instanceof Element) || !event.target.closest('.day-details')) {
        setOpen(null)
      }
    }
    document.addEventListener('pointerdown', close)
    return () => document.removeEventListener('pointerdown', close)
  }, [open])

  return (
    <>
      <ol className="week-strip">
        {week.map((entry) => {
          const kind = BY_EFFORT.find((candidate) =>
            entry.runs.some((run) => run.kind === candidate),
          )
          const distance = entry.runs.reduce((sum, run) => sum + run.distance_m, 0)
          const planned = !kind && entry.day === day
          const later = kind || planned ? undefined : expected.get(entry.day)
          const lines = kind ? runLines(entry.runs) : later ? sessionLines(later) : []
          const text = later ? `voraussichtlich ${lines.join(', ')}` : lines.join(', ')
          const label = `${formatLongDay(entry.day)}: ${text}`
          const pill = kind
            ? `run ${kind}`
            : planned
              ? `planned ${session}`
              : later
                ? `expected ${later.kind}`
                : ''
          const details = lines.length > 0
          return (
            <li
              key={entry.day}
              aria-current={entry.day === today ? 'date' : undefined}
              className={details ? `has-details${open === entry.day ? ' open' : ''}` : undefined}
            >
              <span aria-hidden="true" className="week-day">
                {formatShortWeekday(entry.day)}
              </span>
              {!details && <span className="visually-hidden">{formatLongDay(entry.day)}: </span>}
              <span aria-hidden="true" className={`pill ${pill}`} />
              {kind ? (
                <span className="week-value" aria-hidden="true">
                  <span>{formatDistance(distance)}</span>
                  <span>{RUN_KINDS[kind]}</span>
                </span>
              ) : planned ? (
                <span className="week-value">
                  <span className="visually-hidden">empfohlen: </span>
                  {SESSION_LABELS[session]}
                </span>
              ) : later ? (
                <span className="week-value expected" aria-hidden="true">
                  {SESSION_LABELS[later.kind]}
                </span>
              ) : (
                <span className="visually-hidden">kein Lauf</span>
              )}
              {/* Liegt über dem ganzen Tag, damit er sich antippen lässt. */}
              {kind && (
                <a
                  className="day-details"
                  href={activityHref(
                    (entry.runs.find((run) => run.kind === kind) ?? entry.runs[0]).id,
                    'heute',
                  )}
                  aria-label={label}
                />
              )}
              {later && (
                <button
                  type="button"
                  className="day-details"
                  aria-label={label}
                  onClick={(event) => {
                    // Mit der Maus reicht das Drüberfahren. Offen bleibt nur, was angetippt
                    // oder per Tastatur geöffnet wurde.
                    if ((event.nativeEvent as PointerEvent).pointerType === 'mouse') return
                    setOpen(open === entry.day ? null : entry.day)
                  }}
                  onKeyDown={(event) => event.key === 'Escape' && setOpen(null)}
                />
              )}
              {details && (
                <span className="chart-tooltip" aria-hidden="true">
                  <strong>{formatWeekdayOnly(entry.day)}</strong>
                  {lines.map((line) => (
                    <span key={line}>{line}</span>
                  ))}
                </span>
              )}
            </li>
          )
        })}
      </ol>
      {preview.length > 0 && (
        <p className="hint week-expected" aria-hidden="true">
          <span className="pill expected" />
          voraussichtlich
        </p>
      )}
    </>
  )
}

export default WeekStrip
