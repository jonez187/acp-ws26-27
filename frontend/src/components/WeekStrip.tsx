import type { Ref } from 'react'
import type { PreviewDay, RunKind, RunSummary, Session, SessionKind, WeekDay } from '../api/today'
import {
  formatDistance,
  formatDurationShort,
  formatLongDay,
  formatShortWeekday,
  formatWeekdayOnly,
} from '../format'
import { activityHref, planHref } from '../routing'
import { RUN_KINDS, SESSION_LABELS, describeSession, formatMinutes } from '../sessions'

type Props = {
  week: WeekDay[]
  today: string
  /** Empfehlung und ihr Tag. Sie kann schon in der nächsten Woche liegen. */
  day: string
  session: SessionKind
  /** Voraussichtliche Einheiten nach dem Tag der Empfehlung (US-28). */
  preview: PreviewDay[]
  /** Ob sich die Tage ab der Empfehlung planen lassen (US-33). */
  canPlan: boolean
  /** Ob nach Sonntag schon etwas selbst geplant ist. */
  hasLaterPlan: boolean
  planLink: Ref<HTMLAnchorElement>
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
 * Die laufende Woche von Montag bis Sonntag: gelaufen, empfohlen, voraussichtlich und selbst
 * geplant. Gelaufene Tage führen zum Lauf, kommende zur Planung. Beide zeigen beim Drüberfahren
 * und mit der Tastatur, was an dem Tag war oder kommt.
 */
function WeekStrip(props: Props) {
  const { week, today, day, session, preview, canPlan, hasLaterPlan, planLink } = props
  const coming = new Map(preview.map((entry) => [entry.day, entry]))
  const hasOwn = preview.some((entry) => entry.is_own)
  const ownText = hasOwn
    ? `von dir geplant${hasLaterPlan ? ', auch nächste Woche' : ''}`
    : 'nächste Woche von dir geplant'

  return (
    <>
      <ol className="week-strip">
        {week.map((entry) => {
          const kind = BY_EFFORT.find((candidate) =>
            entry.runs.some((run) => run.kind === candidate),
          )
          const distance = entry.runs.reduce((sum, run) => sum + run.distance_m, 0)
          const planned = !kind && entry.day === day
          const later = kind || planned ? undefined : coming.get(entry.day)
          const lines = kind ? runLines(entry.runs) : later ? sessionLines(later.session) : []
          const state = later ? (later.is_own ? 'von dir geplant: ' : 'voraussichtlich ') : ''
          const label = `${formatLongDay(entry.day)}: ${state}${lines.join(', ')}`
          const pill = kind
            ? `run ${kind}`
            : planned
              ? `planned ${session}`
              : later
                ? `${later.is_own ? 'own' : 'expected'} ${later.session.kind}`
                : ''
          const details = lines.length > 0
          return (
            <li
              key={entry.day}
              aria-current={entry.day === today ? 'date' : undefined}
              className={details || (planned && canPlan) ? 'has-details' : undefined}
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
                <span
                  className={`week-value${later.is_own ? '' : ' expected'}`}
                  aria-hidden="true"
                >
                  {SESSION_LABELS[later.session.kind]}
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
              {canPlan && (later || planned) && (
                <a
                  className="day-details"
                  href={planHref(entry.day)}
                  aria-label={later ? `${label}, planen` : `${formatLongDay(entry.day)} planen`}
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
      {(canPlan || preview.length > 0) && (
        <div className="week-footer">
          <p className="hint week-legend">
            {preview.some((entry) => !entry.is_own) && (
              <span aria-hidden="true">
                <span className="pill expected" />
                voraussichtlich
              </span>
            )}
            {(hasOwn || hasLaterPlan) && (
              <span aria-hidden={!hasLaterPlan}>
                <span className="pill own" aria-hidden="true" />
                {ownText}
              </span>
            )}
          </p>
          {canPlan && (
            <a ref={planLink} className="button secondary plan-link" href={planHref()}>
              <svg viewBox="0 0 20 18" width="20" height="18" aria-hidden="true">
                <path className="easy" d="M3.5 16v-6" />
                <path className="hard" d="M10 16V7" />
                <path className="long" d="M16.5 16V3" />
              </svg>
              Nächste 7 Tage planen
            </a>
          )}
        </div>
      )}
    </>
  )
}

export default WeekStrip
