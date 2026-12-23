import type { Zones } from '../api/profile'
import type { ProgressRun, ProgressWeek } from '../api/progress'
import type { RunKind } from '../api/today'
import {
  formatDistance,
  formatDurationShort,
  formatHours,
  formatLongDay,
  formatNumber,
  formatPace,
  formatShortWeekday,
  formatWeekdayTime,
} from '../format'
import { useDirection } from '../motion'
import { addDays, rememberWeek, type Comparison } from '../progress'
import { activityHref } from '../routing'
import { RUN_KINDS } from '../sessions'
import { groupSessions, mainOf, nameByTimeOfDay } from '../weeks'
import ActivityItem from './ActivityItem'
import SessionItem from './SessionItem'
import { ZoneStrip } from './ZoneTime'

type Props = {
  week: ProgressWeek
  /** Stelle der Woche, damit sie aus der richtigen Richtung hereingleitet. */
  position: number
  title: string
  /** Zeitraum oder wie lange die Woche her ist. */
  note: string
  today: string
  comparison: Comparison | null
  /** null, wenn es in diese Richtung keine Woche mehr gibt. */
  onOlder: (() => void) | null
  onNewer: (() => void) | null
  /** Nur, wenn gerade nicht die laufende Woche zu sehen ist. */
  onLatest: (() => void) | null
  /** Die geltenden Pulszonen (US-22). */
  zones: Zones | null
}

const LEGEND: RunKind[] = ['easy', 'long', 'hard', 'unknown']

function weeksText(count: number): string {
  return count === 1 ? 'der Woche' : `der ${count} Wochen`
}

function Stat({ label, value, average }: { label: string; value: string; average: string | null }) {
  return (
    <div className="week-stat">
      <dt>{label}</dt>
      <dd className="value">{value}</dd>
      {average !== null && <dd className="average">Ø {average}</dd>}
    </div>
  )
}

/** Eine Kalenderwoche: Summen, Tage von Montag bis Sonntag und ihre Läufe (US-14). */
function WeekView(props: Props) {
  const { week, position, title, note, today, comparison, onOlder, onNewer, onLatest, zones } = props
  const direction = useDirection(position, week.start)
  // Ein- und Auslaufen gehören mit zur Einheit, sie zählt als ein Lauf (US-32).
  const sessions = groupSessions(week.runs, (run) => run.activity)
  const days = Array.from({ length: 7 }, (_, index) => {
    const day = addDays(week.start, index)
    const runs = sessions.filter((parts) => parts[0].day === day)
    return { day, runs, distance: runs.reduce((sum, parts) => sum + sessionDistance(parts), 0) }
  })
  const longest = Math.max(...days.map((entry) => entry.distance))
  const kinds = LEGEND.filter((kind) => week.runs.some((run) => run.session_kind === kind))
  const runCount = sessions.length
  const isRunning = addDays(week.start, 6) >= today
  const open = () => rememberWeek(week.start)

  return (
    <section className="card week-view" aria-labelledby="week-view-title">
      <header className="week-view-header">
        <button
          type="button"
          className="week-nav"
          aria-label="Vorherige Woche"
          aria-disabled={!onOlder}
          onClick={onOlder ?? undefined}
        >
          <Chevron direction="left" />
        </button>
        <div className="week-view-title" aria-live="polite">
          <h2 id="week-view-title">{title}</h2>
          <p>{note}</p>
        </div>
        <button
          type="button"
          className="week-nav"
          aria-label="Nächste Woche"
          aria-disabled={!onNewer}
          onClick={onNewer ?? undefined}
        >
          <Chevron direction="right" />
        </button>
      </header>
      {onLatest && (
        <button type="button" className="link-button week-latest" onClick={onLatest}>
          Zur laufenden Woche
        </button>
      )}

      {/* Kopf und Knöpfe bleiben stehen, damit der Fokus nicht verloren geht. */}
      <div key={week.start} className={`week-body page-enter ${direction}`}>
        <dl className="week-stats">
          <Stat
            label="Distanz"
            value={formatDistance(week.distance_m)}
            average={comparison && formatDistance(comparison.distance_m)}
          />
          <Stat
            label="Zeit"
            value={formatHours(week.moving_time_s)}
            average={comparison && formatHours(comparison.moving_time_s)}
          />
          <Stat
            label="Höhenmeter"
            value={
              week.elevation_gain_m === null ? '–' : `${Math.round(week.elevation_gain_m)} m`
            }
            average={
              comparison?.elevation_gain_m != null
                ? `${Math.round(comparison.elevation_gain_m)} m`
                : null
            }
          />
          <Stat
            label="Läufe"
            value={String(runCount)}
            average={comparison && formatNumber(comparison.run_count)}
          />
        </dl>
        <p className="hint">
          {comparison
            ? `Ø: Schnitt ${weeksText(comparison.week_count)} davor. Zeit ohne Pausen.`
            : 'Zeit ohne Pausen. Ein Vergleich kommt, sobald es eine Woche davor mit Läufen gibt.'}
        </p>

        <ol className="week-days">
          {days.map(({ day, runs, distance }) => (
            <li
              key={day}
              aria-current={day === today ? 'date' : undefined}
              className={day > today ? 'future' : undefined}
            >
              <span className="visually-hidden">
                {formatLongDay(day)}
                {runs.length === 0 && ': kein Lauf'}
              </span>
              <span className="day-track">
                {runs.length === 0 && <span className="day-none" aria-hidden="true" />}
                {runs.map((parts) => {
                  const { activity, session_kind: kind } = mainOf(parts, (run) => run.activity)
                  const name = activity.title ?? nameByTimeOfDay(activity.start_time)
                  const sum = sessionDistance(parts)
                  const time = parts.reduce((total, run) => total + run.activity.moving_time_s, 0)
                  const share = longest > 0 ? sum / longest : 0
                  const recordings = parts.length > 1 ? `, ${parts.length} Aufzeichnungen` : ''
                  const label = `${formatDistance(sum)}, ${RUN_KINDS[kind]}${recordings}`
                  return (
                    <a
                      key={activity.id}
                      className={`day-bar ${kind}`}
                      href={activityHref(activity.id, 'fortschritt')}
                      onClick={open}
                      style={{ height: `${Math.max(share, 0.08) * 100}%` }}
                      aria-label={`${name}, ${label}`}
                    >
                      <span className="chart-tooltip" aria-hidden="true">
                        <strong>{name}</strong>
                        <span>{formatWeekdayTime(parts[0].activity.start_time)}</span>
                        <span>
                          {formatDistance(sum)}, {formatDurationShort(time)},{' '}
                          {parts.length > 1
                            ? `${parts.length} Aufzeichnungen`
                            : formatPace(activity.avg_pace_s_per_km)}
                        </span>
                        <span className="tooltip-kind">
                          <span className={`kind-swatch ${kind}`} />
                          {RUN_KINDS[kind]}
                        </span>
                      </span>
                    </a>
                  )
                })}
              </span>
              <span className="week-day" aria-hidden="true">
                {formatShortWeekday(day)}
              </span>
              <span className="day-distance" aria-hidden="true">
                {runs.length > 0 ? formatNumber(distance / 1000) : ''}
              </span>
            </li>
          ))}
        </ol>
        {kinds.length > 0 && (
          <ul className="kind-legend" aria-hidden="true">
            {kinds.map((kind) => (
              <li key={kind}>
                <span className={`kind-swatch ${kind}`} />
                {RUN_KINDS[kind]}
              </li>
            ))}
          </ul>
        )}

        {week.zone_seconds && zones && (
          <section className="week-zones" aria-labelledby="week-zones-heading">
            <h3 id="week-zones-heading">Zeit in den Pulszonen</h3>
            <ZoneStrip seconds={week.zone_seconds} />
          </section>
        )}

        {runCount > 0 ? (
          <ul className="week-runs">
            {sessions.map((parts) =>
              parts.length === 1 ? (
                <ActivityItem
                  key={parts[0].activity.id}
                  run={parts[0].activity}
                  from="fortschritt"
                  onOpen={open}
                />
              ) : (
                <SessionItem
                  key={parts[0].activity.id}
                  parts={parts.map((run) => run.activity)}
                  from="fortschritt"
                  onOpen={open}
                />
              ),
            )}
          </ul>
        ) : (
          <p className="week-empty">
            {isRunning
              ? 'Diese Woche bist du noch nicht gelaufen.'
              : 'In dieser Woche bist du nicht gelaufen.'}
          </p>
        )}
      </div>
    </section>
  )
}

function sessionDistance(parts: ProgressRun[]): number {
  return parts.reduce((sum, run) => sum + run.activity.distance_m, 0)
}

function Chevron({ direction }: { direction: 'left' | 'right' }) {
  return (
    <svg viewBox="0 0 24 24" aria-hidden="true" className="chevron">
      <path d={direction === 'left' ? 'M15 5l-7 7 7 7' : 'M9 5l7 7-7 7'} />
    </svg>
  )
}

export default WeekView
