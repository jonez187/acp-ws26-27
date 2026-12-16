import type { CSSProperties } from 'react'
import type { ProgressWeek } from '../api/progress'
import { formatDistance, formatHours, formatNumber, formatWeekRange } from '../format'
import type { RunKind } from '../api/today'
import { axisTicks, chartWindow, firstRunWeek, monthStarting } from '../progress'
import { RUN_KINDS } from '../sessions'
import { groupSessions, mainOf } from '../weeks'

type Props = {
  weeks: ProgressWeek[]
  selected: number
  onSelect: (index: number) => void
}

const km = (week: ProgressWeek) => week.distance_m / 1000

const LEGEND: RunKind[] = ['easy', 'long', 'hard', 'unknown']

/**
 * Kilometer der letzten Wochen als Balken, ein Abschnitt pro Einheit (US-32). Ein Klick auf eine Woche zeigt sie oben im
 * Detail. Die gestrichelte Linie ist der Schnitt der abgeschlossenen Wochen seit dem ersten
 * Lauf.
 */
function WeekHistory({ weeks, selected, onSelect }: Props) {
  const [from, to] = chartWindow(weeks.length, selected)
  const first = firstRunWeek(weeks)
  const current = weeks.length - 1
  const shown = weeks.slice(from, to).map((week, offset) => ({ week, index: from + offset }))
  const completed = shown.filter(({ index }) => index >= first && index < current)
  const average =
    completed.length > 0
      ? completed.reduce((sum, { week }) => sum + km(week), 0) / completed.length
      : 0
  const ticks = axisTicks(Math.max(...shown.map(({ week }) => km(week)), average))
  const top = ticks.at(-1) ?? 1
  const height = (value: number): CSSProperties => ({ '--at': value / top }) as CSSProperties
  // Beschriftungen nahe der Ø-Linie fallen weg, sonst überlappen sie.
  const kinds = LEGEND.filter((kind) =>
    shown.some(({ week }) => week.runs.some((run) => run.session_kind === kind)),
  )
  const clear = (tick: number) => average === 0 || Math.abs(tick - average) / top > 0.1

  return (
    <section className="card week-history" aria-labelledby="week-history-title">
      <h2 id="week-history-title">Verlauf</h2>
      <div className="history-caption">
        <p className="hint">Kilometer pro Woche</p>
        <ul className="kind-legend" aria-hidden="true">
          {kinds.map((kind) => (
            <li key={kind}>
              <span className={`kind-swatch ${kind}`} />
              {RUN_KINDS[kind]}
            </li>
          ))}
        </ul>
      </div>

      <div className="history-chart">
        <div className="history-grid" aria-hidden="true">
          {ticks.map((tick, index) => (
            <span key={tick} style={height(tick)}>
              {clear(tick) && <span>{index === ticks.length - 1 ? `${tick} km` : tick}</span>}
            </span>
          ))}
        </div>
        <ol>
          {shown.map(({ week, index }) => {
            const amount = km(week)
            const isSelected = index === selected
            const range = formatWeekRange(week.start)
            const sessions = groupSessions(week.runs, (run) => run.activity)
            const runs = `${sessions.length} ${sessions.length === 1 ? 'Lauf' : 'Läufe'}`
            const month = monthStarting(week.start)
            return (
              <li key={week.start} className={index === current ? 'current' : undefined}>
                <button
                  type="button"
                  aria-pressed={isSelected}
                  aria-label={`Woche ${range}: ${formatDistance(week.distance_m)}`}
                  disabled={index < first}
                  onClick={() => onSelect(index)}
                >
                  <span className="history-plot" aria-hidden="true">
                    {isSelected && (
                      <span className="history-value">{formatNumber(amount)}</span>
                    )}
                    {amount > 0 && (
                      <span className="history-bar" style={{ height: `${(amount / top) * 100}%` }}>
                        {/* Ein Abschnitt pro Einheit, die erste unten. */}
                        {sessions.map((parts) => (
                          <span
                            key={parts[0].activity.id}
                            className={`history-segment ${mainOf(parts, (run) => run.activity).session_kind}`}
                            style={{
                              flexGrow: parts.reduce((sum, run) => sum + run.activity.distance_m, 0),
                            }}
                          />
                        ))}
                      </span>
                    )}
                  </span>
                  <span className="history-month" aria-hidden="true">
                    {month}
                  </span>
                </button>
                <span className="chart-tooltip" aria-hidden="true">
                  <strong>{range}</strong>
                  {week.runs.length === 0 ? (
                    <span>kein Lauf</span>
                  ) : (
                    <>
                      <span>
                        {formatDistance(week.distance_m)}, {formatHours(week.moving_time_s)}
                      </span>
                      <span>
                        {week.elevation_gain_m !== null &&
                          `${Math.round(week.elevation_gain_m)} Hm, `}
                        {runs}
                      </span>
                    </>
                  )}
                </span>
              </li>
            )
          })}
        </ol>
        {average > 0 && (
          <div className="history-average" style={height(average)} aria-hidden="true">
            <span>Ø</span>
          </div>
        )}
      </div>
    </section>
  )
}

export default WeekHistory
